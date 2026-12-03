import os
from urllib.parse import urlparse

import httpx


class CheckoutError(Exception):
    pass


def request_link(method: str, path: str = "", payload: dict | None = None) -> dict:
    key = os.getenv("RAZORPAY_KEY_ID", "")
    secret = os.getenv("RAZORPAY_KEY_SECRET", "")
    if not key.startswith("rzp_test_") or not secret:
        raise CheckoutError("Configure Razorpay Test Mode credentials on the backend.")
    try:
        response = httpx.request(
            method, "https://api.razorpay.com/v1/payment_links" + path,
            auth=(key, secret), json=payload, timeout=15,
        )
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict):
            raise ValueError("Unexpected provider response")
        return result
    except (httpx.HTTPError, ValueError):
        raise CheckoutError("Razorpay could not confirm the request. Check the Test Mode dashboard before creating another link.") from None


def create_link(order_id: str, amount: int, credits: int) -> tuple[str, str]:
    result = request_link("POST", payload={
        "amount": amount, "currency": "INR", "accept_partial": False,
        "reference_id": order_id, "description": f"DrapeLab test pack: {credits} image credits",
        "notify": {"sms": False, "email": False},
    })
    link_id, checkout_url = result.get("id"), result.get("short_url")
    if not isinstance(link_id, str) or not link_id.startswith("plink_") or not isinstance(checkout_url, str):
        raise CheckoutError("Razorpay did not return a usable payment link.")
    url = urlparse(checkout_url)
    if url.scheme != "https" or url.netloc != "rzp.io":
        raise CheckoutError("Razorpay returned an unexpected checkout domain.")
    return link_id, checkout_url
