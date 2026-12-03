import hashlib
import hmac
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.main import app


class BillingTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.enterContext(patch("backend.app.features.billing.store.DATA_DIR", Path(directory.name)))
        self.enterContext(patch.dict("os.environ", {"RAZORPAY_WEBHOOK_SECRET": "test-webhook"}))
        self.client = self.enterContext(TestClient(app, base_url="http://localhost"))
        create = self.enterContext(patch("backend.app.features.billing.routes.create_link", return_value=("plink_test", "https://rzp.io/test")))
        response = self.client.post("/api/billing/orders", json={"pack_id": "test-10"}, headers={"X-DrapeLab": "studio"})
        self.assertEqual(response.status_code, 201, response.text)
        self.order_id = response.json()["order_id"]
        create.assert_called_once_with(self.order_id, 9900, 10)
        self.link = {"id": "plink_test", "reference_id": self.order_id, "amount": 9900, "amount_paid": 9900, "currency": "INR", "status": "paid"}
        self.path = "/api/billing/orders/" + self.order_id

    def send_webhook(self, signature=None, **changes):
        body = json.dumps({"event": "payment_link.paid", "payload": {"payment_link": {"entity": self.link | changes}}}).encode()
        signature = signature or hmac.new(b"test-webhook", body, hashlib.sha256).hexdigest()
        return self.client.post("/api/billing/webhook", content=body, headers={"X-Razorpay-Signature": signature})

    def test_payment_adds_exactly_ten_credits_even_if_replayed(self):
        self.assertEqual(self.send_webhook().json(), {"status": "credited"})
        self.assertEqual(self.send_webhook().json(), {"status": "already_paid"})
        self.assertEqual(self.client.get(self.path).json(), {"status": "paid", "balance": 10})
        with TestClient(app, base_url="http://localhost") as other:
            self.assertEqual(other.get(self.path).status_code, 404)

    def test_invalid_payment_keeps_order_pending(self):
        self.assertEqual(self.send_webhook(signature="invalid").status_code, 401)
        self.assertEqual(self.send_webhook(amount_paid=100).status_code, 409)
        with patch("backend.app.features.billing.routes.request_link", return_value=self.link | {"status": "created"}):
            self.assertEqual(self.client.get(self.path).json(), {"status": "pending", "balance": 0})

    def test_local_poll_confirms_payment_without_webhook(self):
        with patch("backend.app.features.billing.routes.request_link", return_value=self.link):
            self.assertEqual(self.client.get(self.path).json(), {"status": "paid", "balance": 10})
        self.assertEqual(self.send_webhook().json(), {"status": "already_paid"})
