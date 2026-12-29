"""Google Play in-app purchases for token packs (Android).

The app buys a consumable product with Play Billing and sends us `product_id` + `purchase_token`. We NEVER trust the
app's word: the token is verified server-side with the Google Play Developer API, credited exactly once (the ledger
key is derived from the purchase token), then consumed so the same product can be bought again.
"""
import hashlib
import json
import logging
import time

import httpx
import jwt
from fastapi import HTTPException

from app.core.config import get_settings

API = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications"
SCOPE = "https://www.googleapis.com/auth/androidpublisher"


class PlayError(Exception):
    def __init__(self, msg: str, definite: bool):
        super().__init__(msg)
        self.definite = definite  # True: Google rejected it (bad token). False: could not reach Google / 5xx.


class PlayVerifier:
    def __init__(self, package_name: str, service_account: dict, client: httpx.Client | None = None):
        self.package, self.sa = package_name, service_account
        self.client = client or httpx.Client(timeout=httpx.Timeout(20, connect=5))
        self._tok, self._exp = "", 0.0

    def _access_token(self) -> str:
        if self._tok and time.time() < self._exp - 60:
            return self._tok
        now = int(time.time())
        assertion = jwt.encode({"iss": self.sa["client_email"], "scope": SCOPE, "aud": self.sa["token_uri"],
                                "iat": now, "exp": now + 3600}, self.sa["private_key"], algorithm="RS256")
        try:
            r = self.client.post(self.sa["token_uri"], data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                                             "assertion": assertion})
        except httpx.HTTPError as e:
            raise PlayError(f"Google unreachable: {e}", definite=False)
        if r.status_code != 200:
            raise PlayError(f"Google rejected the service account ({r.status_code}): {r.text[:200]}", definite=False)
        self._tok, self._exp = r.json()["access_token"], time.time() + int(r.json().get("expires_in", 3600))
        return self._tok

    def _call(self, method: str, path: str, json_body: dict | None = None):
        try:
            r = self.client.request(method, f"{API}/{self.package}/purchases/products/{path}", json=json_body,
                                    headers={"Authorization": f"Bearer {self._access_token()}"})
        except httpx.HTTPError as e:
            raise PlayError(f"Google unreachable: {e}", definite=False)
        if r.status_code >= 500:
            raise PlayError(f"Google error {r.status_code}", definite=False)
        if r.status_code >= 400:
            raise PlayError(f"Google rejected the purchase ({r.status_code}): {r.text[:300]}", definite=True)
        return r.json() if r.content else {}

    def get(self, product_id: str, purchase_token: str) -> dict:
        """-> {purchaseState: 0 purchased | 1 cancelled | 2 pending, consumptionState, orderId, ...}"""
        return self._call("GET", f"{product_id}/tokens/{purchase_token}")

    def consume(self, product_id: str, purchase_token: str) -> None:
        self._call("POST", f"{product_id}/tokens/{purchase_token}:consume", {})


    def get_subscription(self, purchase_token: str) -> dict:
        """Play Developer API subscriptionsv2 -> {subscriptionState, latestOrderId, startTime, lineItems[{productId, expiryTime,
        autoRenewingPlan}], acknowledgementState}"""
        try:
            r = self.client.get(f"{API}/{self.package}/purchases/subscriptionsv2/tokens/{purchase_token}",
                                headers={"Authorization": f"Bearer {self._access_token()}"})
        except httpx.HTTPError as e:
            raise PlayError(f"Google unreachable: {e}", definite=False)
        if r.status_code >= 500:
            raise PlayError(f"Google error {r.status_code}", definite=False)
        if r.status_code >= 400:
            raise PlayError(f"Google rejected the subscription ({r.status_code}): {r.text[:300]}", definite=True)
        return r.json()

    def acknowledge_subscription(self, product_id: str, purchase_token: str) -> None:
        try:
            r = self.client.post(
                f"{API}/{self.package}/purchases/subscriptions/{product_id}/tokens/{purchase_token}:acknowledge",
                json={}, headers={"Authorization": f"Bearer {self._access_token()}"})
        except httpx.HTTPError as e:
            raise PlayError(f"Google unreachable: {e}", definite=False)
        if r.status_code >= 400:  # 400 usually means "already acknowledged"; anything else needs attention
            logging.getLogger("play").warning("Play acknowledge %s returned %s: %s", product_id, r.status_code, r.text[:200])


def subscription_plans() -> dict[str, dict]:
    """product_id -> {first, renewal, days}. Server-side so the app cannot pick its own amounts."""
    try:
        return {str(k): {"first": int(v["first"]), "renewal": int(v["renewal"]), "days": int(v["days"])}
                for k, v in json.loads(get_settings().play_subscriptions or "{}").items()}
    except (ValueError, TypeError, KeyError, AttributeError):
        return {}


def token_packs() -> dict[str, int]:
    """product_id -> tokens. Configured server-side so the app can never choose its own amount."""
    try:
        return {str(k): int(v) for k, v in json.loads(get_settings().play_token_packs or "{}").items()}
    except (ValueError, TypeError, AttributeError):
        return {}


class TrustingVerifier:
    """TESTING ONLY: believes whatever the app says. Anyone can call the API and mint tokens. Never use in production."""
    def get(self, product_id: str, purchase_token: str) -> dict:
        return {"purchaseState": 0, "consumptionState": 0, "orderId": "UNVERIFIED"}

    def __init__(self, real: "PlayVerifier | None" = None):
        self.real = real  # when Google credentials exist, still acknowledge/consume for real so Play keeps the purchase

    def consume(self, product_id: str, purchase_token: str) -> None:
        if self.real:
            self.real.consume(product_id, purchase_token)

    def get_subscription(self, purchase_token: str) -> dict:
        return {"subscriptionState": "SUBSCRIPTION_STATE_ACTIVE", "latestOrderId": None, "lineItems": [{}], "trusted": True,
                "acknowledgementState": "ACKNOWLEDGEMENT_STATE_PENDING"}  # unknown in trust mode: always try

    def acknowledge_subscription(self, product_id: str, purchase_token: str) -> None:
        if self.real:
            self.real.acknowledge_subscription(product_id, purchase_token)


def get_play_verifier():
    s = get_settings()
    if s.play_verify_mode == "trust":
        logging.getLogger("play").warning("PLAY_VERIFY_MODE=trust: purchases are NOT verified with Google")
        real = None
        raw = s.google_play_service_account_json.strip()
        if s.google_play_package_name and raw:
            try:
                sa = json.loads(raw) if raw.startswith("{") else json.load(open(raw, encoding="utf-8"))
                real = PlayVerifier(s.google_play_package_name, sa)
            except (OSError, ValueError, KeyError):
                real = None
        if real is None:
            logging.getLogger("play").warning("No Google service account: the server CANNOT acknowledge purchases; "
                                              "the app must call acknowledgePurchase itself or Play refunds after 3 days")
        return TrustingVerifier(real)
    raw = s.google_play_service_account_json.strip()
    if not (s.google_play_package_name and raw):
        raise HTTPException(503, "Google Play purchases are not configured")
    try:
        sa = json.loads(raw) if raw.startswith("{") else json.load(open(raw, encoding="utf-8"))
    except (OSError, ValueError):
        raise HTTPException(503, "Google Play service account is unreadable")
    return PlayVerifier(s.google_play_package_name, sa)


def ledger_key(purchase_token: str) -> str:
    return "play:" + hashlib.sha256(purchase_token.encode()).hexdigest()
