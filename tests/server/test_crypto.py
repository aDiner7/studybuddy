"""Envelope encryption: round trip, tamper, wrong key, rotation, and the
PRD §9 check that a database dump carries no plaintext token."""
import base64
import os

import pytest
from sqlalchemy import Engine, text

from studybuddy_server import crypto
from studybuddy_server.db import student_scope

CTX = "canvas_token:student-a"


def _keys(*kids: str) -> crypto.MasterKeys:
    raw = ",".join(f"{k}:{base64.b64encode(os.urandom(32)).decode()}" for k in kids)
    return crypto.MasterKeys.from_env(raw)


def test_round_trip_and_distinct_blobs() -> None:
    keys = _keys("k1")
    a, b = crypto.encrypt(b"token-1", keys, CTX), crypto.encrypt(b"token-1", keys, CTX)
    assert crypto.decrypt(a, keys, CTX) == b"token-1"
    assert a != b, "same plaintext must not give the same blob"


def test_tamper_and_wrong_key_fail() -> None:
    keys = _keys("k1")
    blob = bytearray(crypto.encrypt(b"secret", keys, CTX))
    blob[-1] ^= 1
    with pytest.raises(crypto.CryptoError):
        crypto.decrypt(bytes(blob), keys, CTX)
    with pytest.raises(crypto.CryptoError):
        crypto.decrypt(crypto.encrypt(b"secret", keys, CTX), _keys("k1"), CTX)


def test_a_tampered_key_id_length_is_a_crypto_error() -> None:
    keys = _keys("k1")
    blob = bytearray(crypto.encrypt(b"secret", keys, CTX))
    blob[1] = 200
    with pytest.raises(crypto.CryptoError):
        crypto.decrypt(bytes(blob), keys, CTX)


def test_a_blob_copied_to_another_student_or_purpose_does_not_decrypt() -> None:
    keys = _keys("k1")
    blob = crypto.encrypt(b"secret", keys, crypto.token_context("student-a"))
    with pytest.raises(crypto.CryptoError, match="context"):
        crypto.decrypt(blob, keys, crypto.token_context("student-b"))
    with pytest.raises(crypto.CryptoError, match="context"):
        crypto.decrypt(blob, keys, "google_refresh:student-a")


def test_rotation_rewraps_under_the_new_key_only() -> None:
    old = _keys("k1")
    blob = crypto.encrypt(b"secret", old, CTX)
    both = crypto.MasterKeys((_keys("k2").current, old.current))
    rotated = crypto.rewrap(blob, both)
    assert crypto.key_id(rotated) == "k2"
    assert crypto.decrypt(rotated, both, CTX) == b"secret"
    new_only = crypto.MasterKeys((both.current,))
    assert crypto.decrypt(rotated, new_only, CTX) == b"secret"
    with pytest.raises(crypto.CryptoError):
        crypto.decrypt(blob, new_only, CTX)


def test_bad_env_values_are_refused() -> None:
    with pytest.raises(crypto.CryptoError):
        crypto.MasterKeys.from_env("")
    with pytest.raises(crypto.CryptoError):
        crypto.MasterKeys.from_env("k1:" + base64.b64encode(b"short").decode())
    with pytest.raises(crypto.CryptoError):
        crypto.MasterKeys.from_env("k1:not-base64!")
    good = base64.b64encode(os.urandom(32)).decode()
    with pytest.raises(crypto.CryptoError, match="twice"):
        crypto.MasterKeys.from_env(f"k1:{good},k1:{good}")
    with pytest.raises(crypto.CryptoError, match="255"):
        crypto.MasterKeys.from_env(f"{'k' * 300}:{good}")


def test_stored_token_never_appears_in_plaintext(app_engine: Engine, owner_engine: Engine,
                                                 two_students) -> None:
    keys = _keys("k1")
    a, _ = two_students
    token = b"1234~verySecretCanvasTokenValue"
    with student_scope(app_engine, a) as c:
        c.execute(text(
            "INSERT INTO student_secrets (student_id, canvas_token) VALUES (:s, :t)"
        ), {"s": a, "t": crypto.encrypt(token, keys, crypto.token_context(a))})
    with owner_engine.connect() as c:  # the owner bypasses RLS: a dump's view
        raw = c.execute(text(
            "SELECT canvas_token FROM student_secrets WHERE student_id = :s"), {"s": a}
        ).scalar_one()
    assert token not in raw and b"verySecret" not in raw
    assert crypto.decrypt(raw, keys, crypto.token_context(a)) == token
