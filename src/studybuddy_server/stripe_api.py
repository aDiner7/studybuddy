"""The three things StudyBuddy asks of Stripe (decision 2026-09-30, slice 3).

Until now StudyBuddy only listened to Stripe's webhooks. With a restricted key
(STUDYBUDDY_STRIPE_API_KEY, allowed the three requests below and nothing more)
it can also credit a customer's balance, so a referral's free month is not
charged; list a customer's subscriptions that are not cancelled; and cancel
one, at once and with no refund or proration, when an account is ended or
deleted. Nothing else, and never from a student's request alone except their
own account's deletion.

The requests are Stripe's documented ones (docs.stripe.com/api, read
2026-09-30): POST /v1/customers/{id}/balance_transactions with a negative
amount and an Idempotency-Key; GET /v1/subscriptions?customer=, which leaves
cancelled ones out by default; DELETE /v1/subscriptions/{id}. An idempotency
key is kept for a day or so, so the caller writes the transaction's id down
and does not lean on the key after that.

Which boxes the restricted key needs is Stripe's naming, and its page on
restricted keys does not list them per request: a GET needs read, a POST or
DELETE needs write, on the resource the path names. A key that lacks one is
refused with a message saying which to add, and that message reaches the admin.
"""
from __future__ import annotations

import re
from typing import Any

import httpx

API = "https://api.stripe.com/v1"
TIMEOUT = 15
_CUSTOMER = re.compile(r"cus_[A-Za-z0-9]{1,64}")
_SUBSCRIPTION = re.compile(r"sub_[A-Za-z0-9]{1,64}")
_INTENT = re.compile(r"pi_[A-Za-z0-9]{1,64}")
# The version the invoice lookup is written against: invoice payments arrived in it, and an invoice has no
# charge or payment_intent of its own since (decision 2026-11-10). Sent on that request only.
INVOICE_VERSION = "2025-03-31.basil"


class StripeError(Exception):
    """Stripe refused, or could not be reached. The message is safe to show the admin: it never carries the key."""


class Stripe:
    def __init__(self, key: str, http: Any = httpx) -> None:
        self._auth = {"Authorization": f"Bearer {key}"}
        self._http = http

    def _ok(self, call, *args, **kwargs) -> dict:
        try:
            resp = call(*args, timeout=TIMEOUT, **kwargs)
        except httpx.HTTPError as exc:
            raise StripeError(f"could not reach Stripe ({type(exc).__name__})") from None
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if resp.status_code >= 400:
            said = (body.get("error") or {}).get("message") if isinstance(body, dict) else None
            raise StripeError(f"Stripe refused ({resp.status_code}): {said or 'no reason given'}")
        return body if isinstance(body, dict) else {}

    def credit(self, customer: str, cents: int, idempotency_key: str, note: str = "") -> str:
        """Credit the customer's invoice balance by `cents`; the transaction's id."""
        if not _CUSTOMER.fullmatch(customer) or cents <= 0:
            raise StripeError("not a Stripe customer, or not an amount")
        body = self._ok(self._http.post, f"{API}/customers/{customer}/balance_transactions",
                        data={"amount": -cents, "currency": "usd", "description": note or "StudyBuddy credit"},
                        headers={**self._auth, "Idempotency-Key": idempotency_key})
        if not body.get("id"):
            raise StripeError("Stripe answered without a transaction id")
        return str(body["id"])

    def live_subscriptions(self, customer: str) -> list[str]:
        """The customer's subscriptions Stripe has not cancelled (its default listing)."""
        if not _CUSTOMER.fullmatch(customer):
            raise StripeError("not a Stripe customer")
        body = self._ok(self._http.get, f"{API}/subscriptions", params={"customer": customer, "limit": 100},
                        headers=self._auth)
        return [str(s["id"]) for s in body.get("data") or [] if _SUBSCRIPTION.fullmatch(str(s.get("id", "")))]

    def cancel(self, subscription: str) -> None:
        """Cancel now: no further charge, no refund, no proration (Stripe's defaults)."""
        if not _SUBSCRIPTION.fullmatch(subscription):
            raise StripeError("not a Stripe subscription")
        self._ok(self._http.delete, f"{API}/subscriptions/{subscription}", headers=self._auth)

    def invoice_for(self, intent: str) -> str | None:
        """The invoice a PaymentIntent paid, else None (a payment no invoice asked for). GET /v1/invoice_payments
        filtered by the payment, at INVOICE_VERSION; the key needs read on invoices."""
        if not _INTENT.fullmatch(intent):
            raise StripeError("not a Stripe payment intent")
        body = self._ok(self._http.get, f"{API}/invoice_payments",
                        params={"payment[type]": "payment_intent", "payment[payment_intent]": intent, "limit": 1},
                        headers={**self._auth, "Stripe-Version": INVOICE_VERSION})
        found = [str(p["invoice"]) for p in body.get("data") or [] if p.get("invoice")]
        return found[0] if found else None
