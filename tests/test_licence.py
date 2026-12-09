import base64
import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from studybuddy import licence
from studybuddy.config import ConfigError, Settings
from studybuddy.canvas_client import (
    CanvasAuthError,
    CanvasClient,
    CanvasError,
    CanvasPermissionError,
    self_user_id,
)


@pytest.fixture
def keypair():
    private_key = Ed25519PrivateKey.generate()
    public_key = base64.urlsafe_b64encode(
        private_key.public_key().public_bytes_raw()
    ).decode().rstrip("=")
    return private_key, public_key


def test_valid_licence(keypair):
    private_key, public_key = keypair
    expires = date(2027, 1, 31)
    line = licence.sign("student@example.com", "48213", expires, private_key)
    result = licence.verify(f"  {line}\n", today=date(2026, 9, 6), public_key_b64=public_key)
    assert result.email == "student@example.com"
    assert result.canvas_id == "48213"
    assert result.expires == expires


def test_expired_licence(keypair):
    private_key, public_key = keypair
    expires = date(2027, 1, 31)
    line = licence.sign("student@example.com", "48213", expires, private_key)
    with pytest.raises(licence.LicenceError, match="ended") as error:
        licence.verify(line, today=expires + timedelta(days=1), public_key_b64=public_key)
    assert licence.PURCHASE_URL in str(error.value)


def test_expiry_day_is_inclusive(keypair):
    private_key, public_key = keypair
    expires = date(2027, 1, 31)
    line = licence.sign("student@example.com", "48213", expires, private_key)
    assert licence.verify(line, today=expires, public_key_b64=public_key).expires == expires


@pytest.mark.parametrize("old,new", [
    ("student@example.com", "other@example.com"),
    ("2027-01-31", "2027-02-01"),
    ("48213", "48214"),
])
def test_tampering(keypair, old, new):
    private_key, public_key = keypair
    line = licence.sign("student@example.com", "48213", date(2027, 1, 31), private_key)
    with pytest.raises(licence.LicenceError, match="not valid"):
        licence.verify(line.replace(old, new), public_key_b64=public_key)


def test_wrong_public_key(keypair):
    private_key, public_key = keypair
    line = licence.sign("student@example.com", "48213", date(2027, 1, 31), Ed25519PrivateKey.generate())
    with pytest.raises(licence.LicenceError, match="not valid"):
        licence.verify(line, public_key_b64=public_key)


@pytest.mark.parametrize("line", [
    "", " \n ", "student@example.com|2027-01-31",
    "student@example.com|2027-01-31|sig|extra",
    "student@example.com|48213|2027-01-31|sig|extra",
    "student@example.com|48213|2027-01-31|%%%",
    "student@example.com|48213|not-a-date|AAAA",
    "student@example.com|48213|2027-02-30|AAAA",
    "student@example.com||2027-01-31|AAAA",
    "student@example.com|48 213|2027-01-31|AAAA",
    "student@example.com|4821x|2027-01-31|AAAA",
])
def test_invalid_lines(keypair, line):
    with pytest.raises(licence.LicenceError, match="not valid") as error:
        licence.verify(line, public_key_b64=keypair[1])
    assert licence.PURCHASE_URL in str(error.value)


@pytest.fixture
def settings_env(monkeypatch, tmp_path):
    monkeypatch.setenv("CANVAS_BASE_URL", "https://yu.instructure.com")
    monkeypatch.setenv("CANVAS_TOKEN", "dummy")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "canvas.db"))
    monkeypatch.delenv("STUDYBUDDY_LICENCE", raising=False)


class _Clock:
    """datetime stand-in: now(tz) is one fixed UTC instant, shown in tz."""

    def __init__(self, utc_iso: str) -> None:
        self._utc = datetime.fromisoformat(utc_iso).replace(tzinfo=ZoneInfo("UTC"))

    def now(self, tz=None):
        return self._utc.astimezone(tz)


@pytest.mark.parametrize(
    "expires, utc_now, ok",
    [
        # Winter: New York is UTC-5, so the day ends at 05:00 UTC.
        (date(2027, 1, 31), "2027-02-01T04:59:59", True),
        (date(2027, 1, 31), "2027-02-01T05:00:00", False),
        # Summer: UTC-4, so the day ends at 04:00 UTC.
        (date(2026, 9, 30), "2026-10-01T03:59:59", True),
        (date(2026, 9, 30), "2026-10-01T04:00:00", False),
    ],
)
def test_expiry_is_the_new_york_midnight(keypair, monkeypatch, expires, utc_now, ok):
    private_key, public_key = keypair
    line = licence.sign("student@example.com", "48213", expires, private_key)
    monkeypatch.setattr(licence, "datetime", _Clock(utc_now))
    if ok:
        assert licence.verify(line, public_key_b64=public_key).expires == expires
    else:
        with pytest.raises(licence.LicenceError, match="ended"):
            licence.verify(line, public_key_b64=public_key)


@pytest.mark.parametrize("day", ["2027-1-31", "20270131", "2027-W04-7", "2027-01-31T00:00"])
def test_a_validly_signed_odd_date_is_refused(keypair, day):
    """A real signature over a non-canonical date must not parse."""
    private_key, public_key = keypair
    payload = f"student@example.com|48213|{day}"
    sig = base64.urlsafe_b64encode(private_key.sign(payload.encode())).decode().rstrip("=")
    with pytest.raises(licence.LicenceError, match="not valid"):
        licence.verify(f"{payload}|{sig}", public_key_b64=public_key)


def test_a_padded_signature_is_refused(keypair):
    private_key, public_key = keypair
    line = licence.sign("student@example.com", "48213", date(2099, 1, 1), private_key)
    with pytest.raises(licence.LicenceError, match="not valid"):
        licence.verify(line + "=", public_key_b64=public_key)


def test_missing_timezone_data_is_a_licence_error(keypair, monkeypatch):
    private_key, public_key = keypair
    line = licence.sign("student@example.com", "48213", date(2099, 1, 1), private_key)

    def no_zone(_key):
        raise ZoneInfoNotFoundError("gone")

    monkeypatch.setattr(licence, "ZoneInfo", no_zone)
    with pytest.raises(licence.LicenceError, match="timezone data"):
        licence.verify(line, public_key_b64=public_key)


def test_settings_requires_licence(settings_env):
    with pytest.raises(ConfigError, match="STUDYBUDDY_LICENCE is not set") as error:
        Settings.load()
    assert licence.PURCHASE_URL in str(error.value)


def test_settings_accepts_licence(settings_env, monkeypatch, keypair):
    private_key, public_key = keypair
    expires = datetime.now(ZoneInfo("America/New_York")).date() + timedelta(days=1)
    monkeypatch.setattr(licence, "PUBLIC_KEY_B64", public_key)
    monkeypatch.setenv("STUDYBUDDY_LICENCE", licence.sign("student@example.com", "48213", expires, private_key))
    settings = Settings.load()
    assert settings.canvas_token == "dummy"
    assert settings.licence_canvas_id == "48213"


def test_settings_rejects_invalid_before_canvas(settings_env, monkeypatch):
    monkeypatch.setenv("STUDYBUDDY_LICENCE", "invalid")
    monkeypatch.delenv("CANVAS_BASE_URL")
    with pytest.raises(ConfigError, match="not valid"):
        Settings.load()


def test_expiry_is_judged_on_the_new_york_day_not_utc(keypair, monkeypatch):
    """22:00 on the last covered day in New York is already the next day in
    UTC. A host-local or UTC clock would refuse a licence still in force."""
    private_key, public_key = keypair
    expires = date(2027, 1, 31)
    line = licence.sign("student@example.com", "48213", expires, private_key)
    instant = datetime(2027, 2, 1, 3, 0, tzinfo=ZoneInfo("UTC"))   # 22:00 NY, Jan 31

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

    monkeypatch.setattr(licence, "datetime", Frozen)
    assert licence.verify(line, public_key_b64=public_key).expires == expires
    monkeypatch.setattr(licence, "datetime", Frozen)
    later = datetime(2027, 2, 1, 5, 30, tzinfo=ZoneInfo("UTC"))     # 00:30 NY, Feb 1
    Frozen.now = classmethod(lambda cls, tz=None: later.astimezone(tz))
    with pytest.raises(licence.LicenceError, match="ended"):
        licence.verify(line, public_key_b64=public_key)


def test_a_noncanonical_signature_encoding_is_refused(keypair):
    """64 signature bytes leave four unused bits in the last base64url
    character. Setting them decodes to the same bytes and would verify;
    the canonical round-trip is what refuses it."""
    private_key, public_key = keypair
    line = licence.sign("student@example.com", "48213", date(2027, 1, 31), private_key)
    email, canvas_id, expiry, signature = line.split("|")
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    last = alphabet.index(signature[-1])
    bent = alphabet[(last & 0b110000) | 0b0001]
    assert bent != signature[-1]
    bent_line = f"{email}|{canvas_id}|{expiry}|{signature[:-1]}{bent}"
    assert base64.urlsafe_b64decode(signature[:-1] + bent + "==") == \
        base64.urlsafe_b64decode(signature + "=="), "the bent character must decode to the same bytes"
    with pytest.raises(licence.LicenceError, match="not valid"):
        licence.verify(bent_line, today=date(2026, 9, 6), public_key_b64=public_key)


def test_a_three_field_line_signed_by_the_real_key_is_refused(keypair):
    """The pre-binding format, correctly signed, is exactly the shareable
    line the binding closes; it is not grandfathered."""
    private_key, public_key = keypair
    payload = "student@example.com|2027-01-31"
    sig = base64.urlsafe_b64encode(private_key.sign(payload.encode())).decode().rstrip("=")
    with pytest.raises(licence.LicenceError, match="not valid"):
        licence.verify(f"{payload}|{sig}", public_key_b64=public_key)


@pytest.mark.parametrize("canvas_id", ["", " 48213", "4821x", "48|213", "48213\n"])
def test_sign_refuses_a_malformed_canvas_id(keypair, canvas_id):
    with pytest.raises(ValueError):
        licence.sign("student@example.com", canvas_id, date(2027, 1, 31), keypair[0])


# ---------------------------------------------------------------- binding

@pytest.fixture
def bound_env(settings_env, monkeypatch, keypair):
    """A valid licence for Canvas account 48213 in the environment."""
    private_key, public_key = keypair
    expires = datetime.now(ZoneInfo("America/New_York")).date() + timedelta(days=1)
    monkeypatch.setattr(licence, "PUBLIC_KEY_B64", public_key)
    monkeypatch.setenv("STUDYBUDDY_LICENCE", licence.sign("student@example.com", "48213", expires, private_key))
    return Settings.load()


def _canvas_says(monkeypatch, answer, calls):
    """answer: a dict Canvas returns, or an exception instance to raise."""
    def fake_get(self, path, **params):
        calls.append(path)
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(CanvasClient, "get", fake_get)


def test_client_refuses_a_different_canvas_account(bound_env, monkeypatch):
    calls = []
    _canvas_says(monkeypatch, {"id": "999", "name": "A Friend"}, calls)
    with pytest.raises(ConfigError, match="different Canvas account"):
        CanvasClient(bound_env)
    assert calls == ["/api/v1/users/self"]


@pytest.mark.parametrize("answer", [{"id": "48213"}, {"id": 48213}])
def test_client_accepts_the_bound_account(bound_env, monkeypatch, answer):
    calls = []
    _canvas_says(monkeypatch, answer, calls)
    CanvasClient(bound_env)
    assert calls == ["/api/v1/users/self"]


def test_every_client_asks_canvas_again(bound_env, monkeypatch):
    """No cache: a file in the copied folder would be the bypass."""
    calls = []
    _canvas_says(monkeypatch, {"id": "48213"}, calls)
    CanvasClient(bound_env)
    CanvasClient(bound_env)
    assert calls == ["/api/v1/users/self"] * 2
    assert not list((bound_env.db_path.parent).rglob("licence*"))


def test_an_unreachable_canvas_is_a_canvas_error_not_a_pass(bound_env, monkeypatch):
    """Transport failure surfaces as the CanvasError the sweep already
    handles, and never as a verdict on the licence."""
    calls = []
    _canvas_says(monkeypatch, CanvasError("GET failed: connection refused"), calls)
    with pytest.raises(CanvasError):
        CanvasClient(bound_env)
    assert calls == ["/api/v1/users/self"]


@pytest.mark.parametrize("error", [CanvasAuthError("401"), CanvasPermissionError("403")])
def test_a_refused_identity_call_fails_closed(bound_env, monkeypatch, error):
    calls = []
    _canvas_says(monkeypatch, error, calls)
    with pytest.raises(type(error)):
        CanvasClient(bound_env)
    assert calls == ["/api/v1/users/self"]


@pytest.mark.parametrize("answer", [{}, {"id": None}, {"id": ""}, {"id": "48 213"}, [], "48213"])
def test_a_malformed_identity_answer_fails_closed(bound_env, monkeypatch, answer):
    _canvas_says(monkeypatch, answer, [])
    with pytest.raises(ConfigError, match="could not confirm"):
        CanvasClient(bound_env)


def test_a_settings_without_a_licence_id_is_refused(bound_env, monkeypatch):
    from dataclasses import replace
    _canvas_says(monkeypatch, {"id": "48213"}, [])
    with pytest.raises(ConfigError, match="names no Canvas account"):
        CanvasClient(replace(bound_env, licence_canvas_id=""))


def test_self_user_id_needs_only_a_token(monkeypatch):
    """The token script prints the buyer's Canvas ID before any licence
    exists, so this must not go through Settings."""
    seen = {}

    class Resp:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {"id": "48213", "name": "A Student"}

    def fake_get(url, headers, timeout):
        seen["url"] = url; seen["auth"] = headers["Authorization"]
        return Resp()

    monkeypatch.setattr("studybuddy.canvas_client.requests.get", fake_get)
    monkeypatch.delenv("STUDYBUDDY_LICENCE", raising=False)
    assert self_user_id("https://yu.instructure.com", "tok") == "48213"
    assert seen == {"url": "https://yu.instructure.com/api/v1/users/self", "auth": "Bearer tok"}


@pytest.mark.parametrize("base", [
    "https://proxy.example.com", "https://instructure.com.evil.net",
    "https://yuinstructure.com", "https://notinstructure.com",
    "https://yu.instructure.com@evil.net",
    "https://evil.net\\@yu.instructure.com",        # urlsplit and requests disagree
    "https://yu.instructure.com:8443", "https://yu.instructure.com/canvas",
    "https://yu.instructure.com?x=1", "https://yu.instructure.com#f",
    "https://yu.instructure.com.",
    "https://.instructure.com", "https://instructure.com",
])
def test_settings_refuse_a_canvas_host_off_instructure(settings_env, monkeypatch, keypair, base):
    """The binding checks an ID, so the answer has to come from Canvas
    itself, not from a host the copied .env points at."""
    private_key, public_key = keypair
    expires = datetime.now(ZoneInfo("America/New_York")).date() + timedelta(days=1)
    monkeypatch.setattr(licence, "PUBLIC_KEY_B64", public_key)
    monkeypatch.setenv("STUDYBUDDY_LICENCE", licence.sign("student@example.com", "48213", expires, private_key))
    monkeypatch.setenv("CANVAS_BASE_URL", base)
    with pytest.raises(ConfigError, match="instructure.com"):
        Settings.load()


@pytest.mark.parametrize("base", ["https://yu.instructure.com", "https://yu.instructure.com/", "https://canvas.test.instructure.com", "https://YU.instructure.com"])
def test_settings_accept_an_instructure_host(settings_env, monkeypatch, keypair, base):
    private_key, public_key = keypair
    expires = datetime.now(ZoneInfo("America/New_York")).date() + timedelta(days=1)
    monkeypatch.setattr(licence, "PUBLIC_KEY_B64", public_key)
    monkeypatch.setenv("STUDYBUDDY_LICENCE", licence.sign("student@example.com", "48213", expires, private_key))
    monkeypatch.setenv("CANVAS_BASE_URL", base)
    assert Settings.load().canvas_base_url.endswith("instructure.com")


def test_self_user_id_refuses_an_off_instructure_host(monkeypatch):
    """The token script feeds .env's base URL straight in; the helper must
    not carry a copied .env's proxy either."""
    def never(*a, **k): raise AssertionError("no request should be made")
    monkeypatch.setattr("studybuddy.canvas_client.requests.get", never)
    with pytest.raises(ConfigError, match="instructure.com"):
        self_user_id("https://evil.net\\@yu.instructure.com", "tok")
