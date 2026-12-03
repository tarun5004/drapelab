from contextlib import contextmanager
import sqlite3

from backend.app.settings import DATA_DIR


@contextmanager
def database():
    DATA_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    connection = sqlite3.connect(DATA_DIR / "billing.sqlite3")
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS orders (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL,
                    amount INTEGER NOT NULL, credits INTEGER NOT NULL,
                    link_id TEXT UNIQUE, status TEXT NOT NULL DEFAULT 'pending'
                )
            """)
            yield connection
    finally:
        connection.close()


def settle_paid_link(link: dict) -> str:
    link_id = link.get("id")
    if not isinstance(link_id, str):
        return "mismatch"
    with database() as db:
        order = db.execute("SELECT * FROM orders WHERE link_id = ?", (link_id,)).fetchone()
        if order is None:
            return "missing"
        if (
            link.get("status") != "paid"
            or link.get("reference_id") != order["id"]
            or link.get("currency") != "INR"
            or link.get("amount") != order["amount"]
            or link.get("amount_paid") != order["amount"]
        ):
            return "mismatch"
        # A paid order doubles as one credit ledger entry. The conditional write
        # makes concurrent notifications and repeated status checks harmless.
        updated = db.execute(
            "UPDATE orders SET status = 'paid' WHERE id = ? AND status = 'pending'", (order["id"],)
        )
        return "credited" if updated.rowcount else "already_paid"
