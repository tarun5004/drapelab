import hashlib
import hmac
import json
import os
from secrets import token_urlsafe
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Cookie, Header, HTTPException, Request, Response
from pydantic import BaseModel

from backend.app.features.billing.razorpay import CheckoutError, create_link, request_link
from backend.app.features.billing.store import database, settle_paid_link

router = APIRouter(prefix="/api/billing")
AMOUNT_PAISE = 9900
CREDITS = 10
COOKIE = "drapelab_billing_session"
Owner = Annotated[str | None, Cookie(alias=COOKIE)]
StudioHeader = Annotated[str | None, Header(alias="X-DrapeLab")]


class Pack(BaseModel):
    pack_id: Literal["test-10"]


def require_studio(header: str | None):
    if header != "studio":
        raise HTTPException(403, "Open checkout from DrapeLab Studio.")


@router.get("/pack")
def get_pack():
    return {"id": "test-10", "amount": AMOUNT_PAISE, "currency": "INR", "credits": CREDITS}


@router.post("/orders", status_code=201)
def create_order(pack: Pack, request: Request, response: Response, owner: Owner = None, studio: StudioHeader = None):
    require_studio(studio)
    owner = owner or token_urlsafe(32)
    order_id = uuid4().hex
    with database() as db:
        db.execute("INSERT INTO orders (id, owner, amount, credits) VALUES (?, ?, ?, ?)", (order_id, owner, AMOUNT_PAISE, CREDITS))
    try:
        link_id, url = create_link(order_id, AMOUNT_PAISE, CREDITS)
    except CheckoutError as exc:
        raise HTTPException(502, str(exc)) from None
    with database() as db:
        db.execute("UPDATE orders SET link_id = ? WHERE id = ?", (link_id, order_id))
    response.set_cookie(COOKIE, owner, httponly=True, samesite="strict", secure=request.url.scheme == "https")
    return {"order_id": order_id, "checkout_url": url}


@router.get("/orders/{order_id}")
def get_order(order_id: UUID, owner: Owner = None):
    with database() as db:
        order = db.execute("SELECT * FROM orders WHERE id = ? AND owner = ?", (order_id.hex, owner)).fetchone()
    if order is None:
        raise HTTPException(404, "Order not found in this browser session.")
    if order["link_id"] and order["status"] == "pending":
        try:
            link = request_link("GET", "/" + order["link_id"])
        except CheckoutError as exc:
            raise HTTPException(502, str(exc)) from None
        if link.get("id") == order["link_id"] and link.get("status") == "paid":
            settle_paid_link(link)
    with database() as db:
        status = db.execute("SELECT status FROM orders WHERE id = ?", (order_id.hex,)).fetchone()["status"]
        balance = db.execute("SELECT COALESCE(SUM(credits), 0) FROM orders WHERE owner = ? AND status = 'paid'", (owner,)).fetchone()[0]
    return {"status": status, "balance": balance}


@router.post("/webhook")
async def webhook(request: Request):
    secret = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")
    if not secret:
        raise HTTPException(503, "Webhook secret is not configured.")
    body = await request.body()
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    signature = request.headers.get("X-Razorpay-Signature", "")
    if not hmac.compare_digest(expected.encode(), signature.encode()):
        raise HTTPException(401, "Invalid webhook signature.")
    try:
        event = json.loads(body)
        if event["event"] != "payment_link.paid":
            return {"status": "ignored"}
        link = event["payload"]["payment_link"]["entity"]
        if not isinstance(link, dict):
            raise ValueError("Invalid link")
    except (ValueError, TypeError, KeyError):
        raise HTTPException(422, "Invalid Razorpay event.") from None
    result = settle_paid_link(link)
    if result in {"missing", "mismatch"}:
        raise HTTPException(409, "Payment did not match a saved DrapeLab order.")
    return {"status": result}
