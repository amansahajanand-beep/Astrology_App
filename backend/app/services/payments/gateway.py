"""Razorpay REST client + signature helpers."""
import hashlib
import hmac
from typing import Protocol

import httpx
from fastapi import HTTPException

from app.core.config import get_settings

API = "https://api.razorpay.com/v1"


class GatewayError(Exception):
    """`definite=True`: Razorpay rejected the request (nothing happened). False: outcome unknown (timeout/5xx)."""
    def __init__(self, msg: str, definite: bool):
        super().__init__(msg)
        self.definite = definite


class Gateway(Protocol):
    key_id: str

    def create_order(self, amount_paise: int, receipt: str, notes: dict) -> dict: ...
    def fetch_payment(self, payment_id: str) -> dict: ...
    def order_payments(self, order_id: str) -> list[dict]: ...
    def refund(self, payment_id: str, amount_paise: int, receipt: str, notes: dict) -> dict: ...
    def payment_refunds(self, payment_id: str) -> list[dict]: ...


def _hmac(secret: str, msg: bytes) -> str:
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


def verify_checkout_signature(order_id: str, payment_id: str, signature: str, key_secret: str) -> bool:
    """order_id MUST be the one stored server-side, never one supplied by the client."""
    return hmac.compare_digest(_hmac(key_secret, f"{order_id}|{payment_id}".encode()), signature or "")


def verify_webhook_signature(raw_body: bytes, signature: str | None, webhook_secret: str) -> bool:
    if not webhook_secret or not signature:
        return False
    return hmac.compare_digest(_hmac(webhook_secret, raw_body), signature)


class RazorpayGateway:
    def __init__(self, key_id: str, key_secret: str, client: httpx.Client | None = None):
        self.key_id, self.key_secret = key_id, key_secret
        self.client = client or httpx.Client(timeout=httpx.Timeout(20, connect=5))

    def _call(self, method: str, path: str, json: dict | None = None) -> dict:
        try:
            r = self.client.request(method, f"{API}{path}", json=json, auth=(self.key_id, self.key_secret))
        except httpx.HTTPError as e:
            raise GatewayError(f"Razorpay unreachable: {e}", definite=False)
        if r.status_code >= 500:
            raise GatewayError(f"Razorpay error {r.status_code}", definite=False)
        if r.status_code >= 400:
            try:
                msg = r.json().get("error", {}).get("description", "")
            except ValueError:
                msg = ""
            raise GatewayError(f"Razorpay rejected the request ({r.status_code}): {msg}", definite=True)
        return r.json()

    def create_order(self, amount_paise, receipt, notes):
        return self._call("POST", "/orders", {"amount": amount_paise, "currency": "INR", "receipt": receipt, "notes": notes})

    def fetch_payment(self, payment_id):
        return self._call("GET", f"/payments/{payment_id}")

    def order_payments(self, order_id):
        return self._call("GET", f"/orders/{order_id}/payments").get("items", [])

    def refund(self, payment_id, amount_paise, receipt, notes):
        return self._call("POST", f"/payments/{payment_id}/refund",
                          {"amount": amount_paise, "speed": "normal", "receipt": receipt, "notes": notes})

    def payment_refunds(self, payment_id):
        return self._call("GET", f"/payments/{payment_id}/refunds").get("items", [])


def get_gateway() -> RazorpayGateway:
    s = get_settings()
    if not (s.razorpay_key_id and s.razorpay_key_secret):
        raise HTTPException(503, "Payments are not configured")
    return RazorpayGateway(s.razorpay_key_id, s.razorpay_key_secret)
