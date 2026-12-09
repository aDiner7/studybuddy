"""Token renewal against a fake Canvas: expiry recorded, a week-out token
replaced and proved against the stored user id, failures leave the stored
token alone, and no token value reaches the run row."""
import base64
import os
import uuid
from datetime import datetime, timezone

from sqlalchemy import Engine, text

from studybuddy_server import crypto, nightly, token_health
from studybuddy_server.canvas_link import link_canvas
from studybuddy_server.db import student_scope
from tests.server.test_extraction import GOOD, FakeAnthropic
from tests.server.test_ingest import FakeCanvas

NOW = datetime(2026, 9, 8, 6, 0, tzinfo=timezone.utc)


def _keys():
    return crypto.MasterKeys.from_env("k1:" + base64.b64encode(os.urandom(32)).decode())


def _student(owner_engine, app_engine, keys, token="1721~oldtokenvalue"):
    with owner_engine.begin() as c:
        sid = c.execute(text(
            "INSERT INTO students (google_sub, email) VALUES (:g, 't@y.edu') RETURNING id"
        ), {"g": uuid.uuid4().hex}).scalar_one()
    link_canvas(app_engine, keys, sid, "yu", token, prove=lambda o, t: "4242")
    return sid


class FakeCanvasTokens:
    def __init__(self, expires_at: str, new_user="4242", create_status=200):
        self.expires_at, self.new_user, self.create_status = expires_at, new_user, create_status
        self.calls: list[tuple[str, str, str]] = []
        self.deleted: list[str] = []

    def __call__(self, method, url, token, body):
        self.calls.append((method, url.rsplit("/api/v1/", 1)[-1], token))
        if url.endswith("/user_generated_tokens"):
            return 200, [{"id": "11", "visible_token": token[:8] + "...", "workflow_state": "active",
                          "expires_at": self.expires_at}]
        if method == "POST" and url.endswith("/users/self/tokens"):
            return self.create_status, {"id": "12", "visible_token": "1721~newtokenvalue"}
        if url.endswith("/users/self"):
            return 200, {"id": self.new_user if token == "1721~newtokenvalue" else "4242"}
        if method == "DELETE":
            self.deleted.append(url.rsplit("/", 1)[-1])
            return 200, None
        raise AssertionError(url)


def _stored(owner_engine, keys, sid):
    with owner_engine.connect() as c:
        blob, exp = c.execute(text(
            "SELECT canvas_token, canvas_expires_on FROM student_secrets WHERE student_id = :s"),
            {"s": sid}).one()
    return crypto.decrypt(blob, keys, crypto.token_context(sid)).decode(), exp


def test_a_healthy_token_only_records_its_expiry(owner_engine, app_engine):
    keys = _keys()
    sid = _student(owner_engine, app_engine, keys)
    http = FakeCanvasTokens("2026-11-30T00:00:00Z")
    st = token_health.check_and_renew(app_engine, keys, sid, http=http, now=NOW)
    assert st == token_health.TokenStatus("2026-11-30", False)
    assert _stored(owner_engine, keys, sid) == ("1721~oldtokenvalue", __import__("datetime").date(2026, 11, 30))
    assert [c[0] for c in http.calls] == ["GET"]


def test_a_token_a_week_out_is_renewed_proved_and_the_old_one_deleted(owner_engine, app_engine):
    keys = _keys()
    sid = _student(owner_engine, app_engine, keys)
    http = FakeCanvasTokens("2026-09-12T00:00:00Z")
    st = token_health.check_and_renew(app_engine, keys, sid, http=http, now=NOW)
    assert st.renewed and st.expires_on == "2026-12-06" and st.note is None
    token, exp = _stored(owner_engine, keys, sid)
    assert token == "1721~newtokenvalue" and str(exp) == "2026-12-06"
    assert http.deleted == ["11"]
    assert ("GET", "users/self", "1721~newtokenvalue") in http.calls


def test_a_new_token_for_another_user_is_deleted_and_the_old_kept(owner_engine, app_engine):
    keys = _keys()
    sid = _student(owner_engine, app_engine, keys)
    http = FakeCanvasTokens("2026-09-12T00:00:00Z", new_user="9999")
    st = token_health.check_and_renew(app_engine, keys, sid, http=http, now=NOW)
    assert not st.renewed and "failed verification" in st.note
    assert _stored(owner_engine, keys, sid)[0] == "1721~oldtokenvalue"
    assert http.deleted == ["12"]
    assert "1721~" not in st.note


def test_canvas_refusing_to_mint_keeps_the_old_token(owner_engine, app_engine):
    keys = _keys()
    sid = _student(owner_engine, app_engine, keys)
    http = FakeCanvasTokens("2026-09-12T00:00:00Z", create_status=400)
    st = token_health.check_and_renew(app_engine, keys, sid, http=http, now=NOW)
    assert not st.renewed and "token create returned 400" in st.note
    assert _stored(owner_engine, keys, sid)[0] == "1721~oldtokenvalue"


def test_the_night_runs_the_token_step_first_and_logs_no_token(owner_engine, app_engine, monkeypatch):
    keys = _keys()
    sid = _student(owner_engine, app_engine, keys)
    http = FakeCanvasTokens("2026-09-12T00:00:00Z")
    api = FakeAnthropic(GOOD)
    monkeypatch.setattr("studybuddy_server.extraction.fetch_syllabus_text", lambda canvas, cid: None)
    monkeypatch.setattr("studybuddy_server.ingest.client_for", lambda e, k, s: FakeCanvas())
    r = nightly.run_night(app_engine, sid, FakeCanvas(), api, keys=keys, http=http)
    assert r.status == "ok" and any("renewed" in n for n in r.notes)
    with student_scope(app_engine, sid) as c:
        changes = c.execute(text("SELECT changes::text FROM runs WHERE id = :id"),
                            {"id": r.run_id}).scalar_one()
    assert "newtokenvalue" not in changes and "oldtokenvalue" not in changes


def test_a_renewal_racing_a_retire_never_brings_the_token_back(owner_engine, app_engine):
    """Codex pass 8, P2: the student's extension retires the token (decision 2026-11-27) while the night is renewing
    it. The renewal's write is conditional on a token still being there: nothing comes back, and the token just
    made at Canvas is deleted rather than left working."""
    keys = _keys()
    sid = _student(owner_engine, app_engine, keys)

    class Racing(FakeCanvasTokens):
        def __call__(self, method, url, token, body):
            if method == "POST" and url.endswith("/users/self/tokens"):
                with owner_engine.begin() as c:              # the extension's listing lands now
                    c.execute(text("UPDATE student_secrets SET canvas_token = NULL, canvas_expires_on = NULL "
                                   "WHERE student_id = :s"), {"s": sid})
            return super().__call__(method, url, token, body)

    http = Racing("2026-09-12T00:00:00Z")
    st = token_health.check_and_renew(app_engine, keys, sid, http=http, now=NOW)
    assert not st.renewed
    with owner_engine.connect() as c:
        row = c.execute(text("SELECT canvas_token, canvas_expires_on FROM student_secrets WHERE student_id = :s"),
                        {"s": sid}).one()
    assert row.canvas_token is None and row.canvas_expires_on is None
    assert "12" in http.deleted, "the token made for nobody is deleted at Canvas"


def test_an_expiry_is_not_recorded_for_a_retired_token(owner_engine, app_engine):
    keys = _keys()
    sid = _student(owner_engine, app_engine, keys)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE student_secrets SET canvas_token = NULL, canvas_expires_on = NULL WHERE student_id = :s"),
                  {"s": sid})
    token_health._record_expiry(app_engine, sid, "2026-12-01")
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT canvas_expires_on FROM student_secrets WHERE student_id = :s"),
                         {"s": sid}).scalar() is None
