"""Canvas token rotation: swap only our own token, only in time, never leak it.

Yeshiva's Canvas caps a student's token at 90 days, and a dead token cannot mint its
successor, so the daily sweep renews it a week out. A wrong match here would
delete a token that is not ours; a leak would put a credential in a log.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests

from studybuddy.config import Settings
from studybuddy.token_rotation import (
    TokenRotationError, find_own_token, needs_rotation, rewrite_env_token, rotate,
)

OLD = "1721~OLDoldOLDoldOLDoldOLDoldOLDoldOLDold"
NEW = "1721~NEWnewNEWnewNEWnewNEWnewNEWnewNEWnew"
NOW = datetime(2026, 9, 5, 12, 0, tzinfo=timezone.utc)
BASE = "https://yu.instructure.com"


def _settings():
    return Settings(canvas_base_url=BASE, canvas_token=OLD, db_path=Path("x.db"),
                    default_target_grade="A-", canvas_term_id=None)


def _entry(id_, token, days, state="active"):
    return {"id": id_, "visible_token": token[:10] + "...", "workflow_state": state,
            "expires_at": (NOW + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")}


class FakeHttp:
    """Records (method, path, token) and answers from a script of statuses."""

    def __init__(self, listing, fail=None):
        self.listing = listing
        self.fail = fail or {}          # "create" | "verify" | "delete_old" -> status
        self.calls = []

    def __call__(self, method, url, token, json=None):
        path = url.removeprefix(BASE)
        self.calls.append((method, path, token))
        if method == "GET" and path.endswith("/user_generated_tokens"):
            return 200, self.listing
        if method == "POST":
            self.create_body = json
            s = self.fail.get("create", 200)
            return s, ({"id": "999", "visible_token": NEW,
                        "expires_at": json["token"]["expires_at"]} if s == 200 else None)
        if method == "GET" and path.endswith("/users/self"):
            return self.fail.get("verify", 200), {"id": "55621"}
        if method == "DELETE":
            if path.endswith("/999"):
                return 200, {}
            return self.fail.get("delete_old", 200), {}
        raise AssertionError(f"unexpected call {method} {path}")


def _env(tmp_path):
    p = tmp_path / ".env"
    p.write_text(f"CANVAS_BASE_URL={BASE}\nCANVAS_TOKEN={OLD}\nLLM_KEY=abc\n")
    p.chmod(0o600)
    return p


# ---------------------------------------------------------------- find_own_token

def test_own_token_found_by_unique_prefix():
    listing = [_entry("1", "1721~OTHERxxxx", 40), _entry("2", OLD, 40)]
    assert find_own_token(listing, OLD)["id"] == "2"


def test_zero_matches_refuses():
    with pytest.raises(TokenRotationError):
        find_own_token([_entry("1", "1721~OTHERxxxx", 40)], OLD)


def test_two_matches_refuse():
    with pytest.raises(TokenRotationError):
        find_own_token([_entry("1", OLD, 40), _entry("2", OLD, 40)], OLD)


def test_deleted_entries_are_ignored():
    listing = [_entry("1", OLD, 40, state="deleted"), _entry("2", OLD, 40)]
    assert find_own_token(listing, OLD)["id"] == "2"


# ---------------------------------------------------------------- needs_rotation

def test_no_expiry_means_no_rotation():
    assert needs_rotation(None, NOW) is False


@pytest.mark.parametrize("days,expected", [(8, False), (7, True), (1, True), (-1, True)])
def test_seven_day_threshold(days, expected):
    at = (NOW + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert needs_rotation(at, NOW) is expected


# ---------------------------------------------------------------- rewrite_env_token

def test_rewrite_keeps_other_lines_and_mode(tmp_path):
    p = _env(tmp_path)
    rewrite_env_token(p, NEW)
    assert p.read_text() == f"CANVAS_BASE_URL={BASE}\nCANVAS_TOKEN={NEW}\nLLM_KEY=abc\n"
    assert p.stat().st_mode & 0o777 == 0o600
    assert list(tmp_path.iterdir()) == [p]        # no temp file left behind


def test_rewrite_appends_when_line_missing(tmp_path):
    p = tmp_path / ".env"
    p.write_text("LLM_KEY=abc")
    rewrite_env_token(p, NEW)
    assert p.read_text() == f"LLM_KEY=abc\nCANVAS_TOKEN={NEW}\n"


# ---------------------------------------------------------------- rotate

def test_far_expiry_makes_no_changes(tmp_path):
    p = _env(tmp_path)
    http = FakeHttp([_entry("2", OLD, 40)])
    out = []
    assert rotate(http, _settings(), p, NOW, out.append) == 0
    assert [m for m, _, _ in http.calls] == ["GET"]
    assert p.read_text().count(OLD) == 1
    assert out == ["canvas token expires 2026-10-15"]


def test_rotation_order_and_env_swap(tmp_path):
    p = _env(tmp_path)
    http = FakeHttp([_entry("1", "1721~OTHERxxxx", 40), _entry("2", OLD, 6)])
    out = []
    assert rotate(http, _settings(), p, NOW, out.append) == 0
    assert [(m, path, tok == NEW) for m, path, tok in http.calls] == [
        ("GET", "/api/v1/users/self/user_generated_tokens", False),
        ("POST", "/api/v1/users/self/tokens", False),
        ("GET", "/api/v1/users/self", True),
        ("DELETE", "/api/v1/users/self/tokens/2", True),
    ]
    assert http.create_body["token"]["purpose"] == "StudyBuddy, rotated on 2026-09-05"
    assert http.create_body["token"]["expires_at"].startswith("2026-12-03")
    assert p.read_text() == f"CANVAS_BASE_URL={BASE}\nCANVAS_TOKEN={NEW}\nLLM_KEY=abc\n"
    _assert_no_token(out)


def test_verify_failure_leaves_env_untouched_and_deletes_new(tmp_path):
    p = _env(tmp_path)
    before = p.read_bytes()
    http = FakeHttp([_entry("2", OLD, 3)], fail={"verify": 401})
    out = []
    assert rotate(http, _settings(), p, NOW, out.append) == 1
    assert p.read_bytes() == before
    assert ("DELETE", "/api/v1/users/self/tokens/999", OLD) in http.calls
    assert not any(path.endswith("/tokens/2") for _, path, _ in http.calls)
    assert out and out[0].startswith("WARNING: canvas token rotation failed")
    _assert_no_token(out)


def test_create_failure_leaves_env_untouched(tmp_path):
    p = _env(tmp_path)
    before = p.read_bytes()
    http = FakeHttp([_entry("2", OLD, 3)], fail={"create": 403})
    out = []
    assert rotate(http, _settings(), p, NOW, out.append) == 1
    assert p.read_bytes() == before
    _assert_no_token(out)


def test_delete_old_failure_still_succeeds_with_warning(tmp_path):
    p = _env(tmp_path)
    http = FakeHttp([_entry("2", OLD, 2)], fail={"delete_old": 500})
    out = []
    assert rotate(http, _settings(), p, NOW, out.append) == 0
    assert p.read_text().count(NEW) == 1
    assert any(line.startswith("WARNING: old canvas token could not be deleted") for line in out)
    _assert_no_token(out)


def test_ambiguous_listing_makes_no_changes(tmp_path):
    p = _env(tmp_path)
    before = p.read_bytes()
    http = FakeHttp([_entry("1", OLD, 2), _entry("2", OLD, 2)])
    out = []
    assert rotate(http, _settings(), p, NOW, out.append) == 1
    assert p.read_bytes() == before
    assert [m for m, _, _ in http.calls] == ["GET"]


def _assert_no_token(lines):
    joined = "\n".join(lines)
    assert OLD not in joined and NEW not in joined
    assert OLD[:10] not in joined and NEW[:10] not in joined


# ---------------------------------------------------------------- status file

def _status(tmp_path):
    import json
    return json.loads((tmp_path / "cache" / "canvas-token.json").read_text())


def test_status_records_expiry_when_nothing_to_do(tmp_path):
    http = FakeHttp([_entry("2", OLD, 40)])
    rotate(http, _settings(), _env(tmp_path), NOW, lambda _: None,
           status_path=tmp_path / "cache" / "canvas-token.json")
    s = _status(tmp_path)
    assert s["expires_at"].startswith("2026-10-15") and s["error"] is None
    assert OLD not in (tmp_path / "cache" / "canvas-token.json").read_text()


def test_status_records_new_expiry_after_rotation(tmp_path):
    http = FakeHttp([_entry("2", OLD, 6)])
    rotate(http, _settings(), _env(tmp_path), NOW, lambda _: None,
           status_path=tmp_path / "cache" / "canvas-token.json")
    s = _status(tmp_path)
    assert s["expires_at"].startswith("2026-12-03") and s["error"] is None
    assert NEW not in (tmp_path / "cache" / "canvas-token.json").read_text()


def test_status_records_failure_with_old_expiry(tmp_path):
    http = FakeHttp([_entry("2", OLD, 3)], fail={"create": 403})
    rotate(http, _settings(), _env(tmp_path), NOW, lambda _: None,
           status_path=tmp_path / "cache" / "canvas-token.json")
    s = _status(tmp_path)
    assert s["expires_at"].startswith("2026-09-08")
    assert "token create returned 403" in s["error"]


def test_the_new_token_is_asked_for_within_the_90_day_cap():
    """Yeshiva's Canvas answers 400 "Expiration date cannot be more than 90
    days in the future" at 91 and at 119 (probed live 2026-09-05). Asking for
    more would leave the sweep on a dying token with only a warning."""
    from studybuddy.token_rotation import NEW_TOKEN_DAYS
    assert NEW_TOKEN_DAYS <= 90


def test_an_unreachable_canvas_is_not_a_token_failure(tmp_path):
    """A DNS or connection failure says nothing about the token. The status
    records it as `unreachable`, leaves `error` empty so the dashboard does
    not send the student to paste a new token, and keeps the expiry from the
    last successful check so the seven-day alarm still fires offline."""
    status_path = tmp_path / "cache" / "canvas-token.json"
    rotate(FakeHttp([_entry("2", OLD, 40)]), _settings(), _env(tmp_path), NOW,
           lambda _: None, status_path=status_path)
    prior = _status(tmp_path)["expires_at"]

    def down(method, url, token, json=None):
        raise requests.ConnectionError("Failed to resolve 'yu.instructure.com'")

    lines = []
    assert rotate(down, _settings(), _env(tmp_path), NOW + timedelta(days=1),
                  lines.append, status_path=status_path) == 1
    s = _status(tmp_path)
    assert s["error"] is None
    assert "Failed to resolve" in s["unreachable"]
    assert s["expires_at"] == prior
    assert any("unreachable" in line for line in lines)


def test_a_canvas_that_hangs_is_unreachable_too(tmp_path):
    """ReadTimeout is not a ConnectionError in requests; it must land in the
    same branch, or a Canvas that accepts the socket and stalls sends the
    student to paste a new token."""
    def hangs(method, url, token, json=None):
        raise requests.ReadTimeout("Read timed out")

    rotate(hangs, _settings(), _env(tmp_path), NOW, lambda _: None,
           status_path=tmp_path / "cache" / "canvas-token.json")
    s = _status(tmp_path)
    assert s["error"] is None and "Read timed out" in s["unreachable"]


def test_a_drop_after_the_swap_keeps_the_new_expiry(tmp_path):
    """The network dies during the final delete of the old token. .env
    already holds the new one, so the status must carry the new expiry, or
    tomorrow's page alarms about a renewal that succeeded."""
    class DropOnDelete(FakeHttp):
        def __call__(self, method, url, token, json=None):
            if method == "DELETE" and not url.endswith("/999"):
                raise requests.ConnectionError("gone")
            return super().__call__(method, url, token, json)

    env = _env(tmp_path)
    rotate(DropOnDelete([_entry("2", OLD, 3)]), _settings(), env, NOW, lambda _: None,
           status_path=tmp_path / "cache" / "canvas-token.json")
    s = _status(tmp_path)
    assert NEW in env.read_text()
    assert s["expires_at"].startswith("2026-12-03") and s["error"] is None
    assert "gone" in s["unreachable"]
