"""Offline verification of Ed25519 licences bound to one Canvas account.

A line is `email|canvas_id|expiry|signature`. The signature covers the
first three fields, so the Canvas ID cannot be edited to another
account; `canvas_client.CanvasClient` checks it against `/users/self`.
"""
from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

# Placeholder until tools/sign_licence.py keygen supplies the real public key.
PUBLIC_KEY_B64: str = "0aILmM3Fwr2ZBX2jIoc5MzINncza3ugCci0nfhYguEE"
PURCHASE_URL = "https://claude.ai/code/artifact/821b7c5c-cc09-434d-96e0-81d404ac40fd"


class LicenceError(RuntimeError):
    """Raised for invalid or expired licences."""


@dataclass(frozen=True)
class Licence:
    email: str
    canvas_id: str
    expires: date


def _decode(value: str) -> bytes:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError("Invalid base64url")
    decoded = base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
    if base64.urlsafe_b64encode(decoded).decode().rstrip("=") != value:
        raise ValueError("Noncanonical base64url")
    return decoded


def verify(
    line: str, *, today: date | None = None, public_key_b64: str = PUBLIC_KEY_B64
) -> Licence:
    try:
        email, canvas_id, expiry, signature = line.strip().split("|")
        if (
            not email.strip()
            or not re.fullmatch(r"[0-9]+", canvas_id)
            or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", expiry)
        ):
            raise ValueError("Malformed licence")
        expires = date.fromisoformat(expiry)
        public_key = Ed25519PublicKey.from_public_bytes(_decode(public_key_b64))
        public_key.verify(
            _decode(signature), f"{email}|{canvas_id}|{expiry}".encode("utf-8")
        )
    except (ValueError, InvalidSignature) as error:
        raise LicenceError(
            "The licence line is not valid. Paste the whole STUDYBUDDY_LICENCE line from "
            "your purchase into .env exactly as it was sent; if it still fails, reply "
            f"to the purchase email. No licence yet? Buy at {PURCHASE_URL}"
        ) from error
    if today is None:
        try:
            today = datetime.now(ZoneInfo("America/New_York")).date()
        except ZoneInfoNotFoundError as error:
            raise LicenceError(
                "Cannot tell today's date in New York: this Python has no timezone "
                "data. Run `.venv/bin/pip install tzdata` and try again."
            ) from error
    if today > expires:
        raise LicenceError(
            f"The semester this licence covered has ended. Buy again at {PURCHASE_URL}"
        )
    return Licence(email=email, canvas_id=canvas_id, expires=expires)


def sign(email: str, canvas_id: str, expires: date, private_key: Ed25519PrivateKey) -> str:
    if not email.strip() or email != email.strip() or any(char in email for char in "|\r\n"):
        raise ValueError("Email must be nonblank and contain no separators or newlines")
    if not re.fullmatch(r"[0-9]+", canvas_id):
        raise ValueError("Canvas ID must be digits only")
    payload = f"{email}|{canvas_id}|{expires.isoformat()}"
    signature = base64.urlsafe_b64encode(private_key.sign(payload.encode("utf-8")))
    return f"{payload}|{signature.decode().rstrip('=')}"
