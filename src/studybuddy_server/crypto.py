"""Envelope encryption for stored secrets (hosted-behavior §2, PRD §9).

Each value gets its own random data key (DEK), AES-256-GCM. The DEK is
wrapped with the master key, also AES-256-GCM. The data is authenticated
against a `context` string (purpose and student id) so a blob copied
into another student's row, or from one column to another, refuses to
decrypt. The master key comes from
the environment (Fly's secret store in production) and is never written
to the database. Rotation re-wraps the DEK; the ciphertext stays.

Blob layout, all bytes:
    1   version
    1   key id length, then the key id
    12  wrap nonce, 48 wrapped DEK (32 + 16 tag)
    12  data nonce, then ciphertext + 16 tag
"""
from __future__ import annotations

import base64
import os
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

VERSION = 1
MASTER_KEY_ENV = "STUDYBUDDY_MASTER_KEYS"


class CryptoError(RuntimeError):
    """Wrong key, tampered blob, or an unusable master key."""


@dataclass(frozen=True)
class MasterKeys:
    """Named 32-byte keys; the first is used to encrypt, all can decrypt."""

    keys: tuple[tuple[str, bytes], ...]

    @classmethod
    def from_env(cls, raw: str | None = None) -> "MasterKeys":
        """`STUDYBUDDY_MASTER_KEYS=k2:<base64>,k1:<base64>`; newest first."""
        raw = raw if raw is not None else os.environ.get(MASTER_KEY_ENV, "")
        pairs: list[tuple[str, bytes]] = []
        for item in filter(None, (p.strip() for p in raw.split(","))):
            kid, _, b64 = item.partition(":")
            try:
                key = base64.b64decode(b64, validate=True)
            except ValueError as exc:
                raise CryptoError(f"master key {kid!r} is not base64") from exc
            if not kid or len(key) != 32:
                raise CryptoError(f"master key {kid!r} must be 32 bytes")
            if len(kid.encode()) > 255:
                raise CryptoError(f"master key id {kid[:20]!r}... is longer than 255 bytes")
            if any(k == kid for k, _ in pairs):
                raise CryptoError(f"master key id {kid!r} appears twice; rotation needs distinct ids")
            pairs.append((kid, key))
        if not pairs:
            raise CryptoError(f"{MASTER_KEY_ENV} is not set")
        return cls(tuple(pairs))

    @property
    def current(self) -> tuple[str, bytes]:
        return self.keys[0]

    def get(self, kid: str) -> bytes:
        for k, v in self.keys:
            if k == kid:
                return v
        raise CryptoError(f"no master key {kid!r}")


def encrypt(plaintext: bytes, keys: MasterKeys, context: str) -> bytes:
    kid, master = keys.current
    kid_b = kid.encode()
    dek = AESGCM.generate_key(bit_length=256)
    wrap_nonce, data_nonce = os.urandom(12), os.urandom(12)
    wrapped = AESGCM(master).encrypt(wrap_nonce, dek, kid_b)
    body = AESGCM(dek).encrypt(data_nonce, plaintext, context.encode())
    return bytes([VERSION, len(kid_b)]) + kid_b + wrap_nonce + wrapped + data_nonce + body


def _split(blob: bytes) -> tuple[str, bytes, bytes, bytes, bytes]:
    if len(blob) < 2 or blob[0] != VERSION:
        raise CryptoError("unknown blob version")
    n = blob[1]
    try:
        kid = blob[2 : 2 + n].decode()
    except UnicodeDecodeError as exc:
        raise CryptoError("key id does not decode") from exc
    p = 2 + n
    wrap_nonce, wrapped = blob[p : p + 12], blob[p + 12 : p + 60]
    data_nonce, body = blob[p + 60 : p + 72], blob[p + 72 :]
    if len(wrapped) != 48 or len(data_nonce) != 12:
        raise CryptoError("truncated blob")
    return kid, wrap_nonce, wrapped, data_nonce, body


def _unwrap(blob: bytes, keys: MasterKeys) -> tuple[bytes, bytes, bytes]:
    kid, wrap_nonce, wrapped, data_nonce, body = _split(blob)
    try:
        dek = AESGCM(keys.get(kid)).decrypt(wrap_nonce, wrapped, kid.encode())
    except InvalidTag as exc:
        raise CryptoError("wrapped key does not verify") from exc
    return dek, data_nonce, body


def decrypt(blob: bytes, keys: MasterKeys, context: str) -> bytes:
    dek, data_nonce, body = _unwrap(blob, keys)
    try:
        return AESGCM(dek).decrypt(data_nonce, body, context.encode())
    except InvalidTag as exc:
        raise CryptoError("ciphertext does not verify for this context") from exc


def rewrap(blob: bytes, keys: MasterKeys) -> bytes:
    """Re-wrap the DEK under the current master key. Ciphertext untouched."""
    dek, data_nonce, body = _unwrap(blob, keys)
    kid, master = keys.current
    kid_b = kid.encode()
    wrap_nonce = os.urandom(12)
    wrapped = AESGCM(master).encrypt(wrap_nonce, dek, kid_b)
    return bytes([VERSION, len(kid_b)]) + kid_b + wrap_nonce + wrapped + data_nonce + body


def token_context(student_id: object) -> str:
    """The context for a Canvas token: one purpose, one student."""
    return f"canvas_token:{student_id}"


def key_id(blob: bytes) -> str:
    return _split(blob)[0]
