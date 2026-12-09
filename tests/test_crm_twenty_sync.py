"""Unit tests for the StudyBuddy -> Twenty CRM sync. No network, no Postgres.

The DB is a fake DB-API connection and Twenty is a fake client that records
every call, so the mapping, the upsert/idempotency, the cursor and the
redaction are all exercised without a live service.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from studybuddy_crm_sync import config, studybuddy, state, sync
from studybuddy_crm_sync.config import Config, FieldNames
from studybuddy_crm_sync.twenty import TwentyClient, TwentyError

UTC = timezone.utc


def _cfg(tmp_path: Path, fields: FieldNames | None = None) -> Config:
    return Config(
        studybuddy_database_url="postgresql://crm_login:s3cr3t-pw@127.0.0.1:15432/studybuddy_school",
        twenty_base_url="http://localhost:3000",
        api_key_file=tmp_path / "api-key.txt",
        state_path=tmp_path / "state.json",
        fields=fields or FieldNames(),
    )


def _row(sid: str, email: str, name=None, school=None, instagram=None, created=None):
    return (sid, email, name, school, instagram, created or datetime(2026, 10, 1, tzinfo=UTC))


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn
        self._rows: list = []

    def execute(self, sql, params=None):
        if "READ ONLY" in sql:
            self.conn.read_only = True
        else:
            assert self.conn.read_only, "SELECT ran before the transaction was set read-only"
            self._rows = self.conn.rows

    def fetchall(self):
        return self._rows

    def close(self):
        pass


class FakeConn:
    def __init__(self, rows):
        self.rows = rows
        self.read_only = False
        self.rolled_back = False
        self.closed = False

    def cursor(self):
        return FakeCursor(self)

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


class FakeTwenty:
    """Records lookups/creates/updates; `existing` maps studybuddyUserId -> record."""

    def __init__(self, existing=None, fail_write_on=None, id_field="studybuddyUserId"):
        self.existing = dict(existing or {})
        self.fail_write_on = fail_write_on
        self.id_field = id_field
        self.lookups: list[str] = []
        self.creates: list[dict] = []
        self.updates: list[tuple[str, dict]] = []

    def find_person_by_studybuddy_id(self, studybuddy_id, field_name):
        self.lookups.append(studybuddy_id)
        rec = self.existing.get(studybuddy_id)
        return dict(rec) if rec else None

    def create_person(self, payload):
        cid = payload[self.id_field]
        if cid == self.fail_write_on:
            raise TwentyError("Twenty POST /rest/people -> HTTP 500: boom")
        rec = {"id": f"rec-{cid}", **payload}
        self.existing[cid] = rec
        self.creates.append(payload)
        return {"data": {"createPerson": rec}}

    def update_person(self, record_id, payload):
        if payload[self.id_field] == self.fail_write_on:
            raise TwentyError("Twenty PATCH -> HTTP 500: boom")
        self.updates.append((record_id, payload))
        return {"data": {"updatePerson": {"id": record_id, **payload}}}


# ---- name split -------------------------------------------------------------

@pytest.mark.parametrize("name,email,first,last", [
    ("Ada Lovelace", "a@x.edu", "Ada", "Lovelace"),
    ("Ada B. Lovelace", "a@x.edu", "Ada", "B. Lovelace"),
    ("Cher", "c@x.edu", "Cher", ""),
    (None, "jsmith@school.edu", "jsmith", ""),
    ("", "jsmith@school.edu", "jsmith", ""),
    ("  ", "jsmith@school.edu", "jsmith", ""),
    (None, "", "", ""),
])
def test_split_name(name, email, first, last):
    assert sync.split_name(name, email) == (first, last)


def test_person_payload_maps_every_field(tmp_path):
    cfg = _cfg(tmp_path)
    s = studybuddy.Signup("sid-1", "ada@x.edu", "Ada Lovelace", "Example University", "ada.handle",
                     datetime(2026, 10, 1, tzinfo=UTC))
    p = sync.person_payload(s, cfg)
    assert p["name"] == {"firstName": "Ada", "lastName": "Lovelace"}
    assert p["emails"] == {"primaryEmail": "ada@x.edu"}
    assert p["contactType"] == "STUDENT_USER"
    assert p["school"] == "Example University"
    assert p["leadSource"] == "STUDYBUDDY_SIGNUP"
    assert p["signedUpToStudyBuddy"] is True
    assert p["studybuddyUserId"] == "sid-1"
    assert p["socialHandle"] == "ada.handle"


def test_person_payload_null_social_handle(tmp_path):
    cfg = _cfg(tmp_path)
    s = studybuddy.Signup("sid-2", "b@x.edu", "Bo", None, None, datetime(2026, 10, 1, tzinfo=UTC))
    p = sync.person_payload(s, cfg)
    assert p["socialHandle"] is None
    assert p["school"] is None


def test_payload_honours_configured_field_names(tmp_path):
    cfg = _cfg(tmp_path, FieldNames(studybuddy_user_id="studybuddy_id", social_handle="ig"))
    s = studybuddy.Signup("sid-3", "c@x.edu", "Cy", "U", "cy", datetime(2026, 10, 1, tzinfo=UTC))
    p = sync.person_payload(s, cfg)
    assert p["studybuddy_id"] == "sid-3" and p["ig"] == "cy"
    assert "studybuddyUserId" not in p and "socialHandle" not in p


# ---- read-only read ---------------------------------------------------------

def test_read_signups_sets_read_only_and_maps_rows():
    rows = [_row("s1", "a@x.edu", "Ada", "U", "ig", datetime(2026, 9, 1, tzinfo=UTC))]
    conn = FakeConn(rows)
    out = studybuddy.read_signups(conn, None, 500)
    assert conn.read_only and conn.rolled_back
    assert out == [studybuddy.Signup("s1", "a@x.edu", "Ada", "U", "ig", datetime(2026, 9, 1, tzinfo=UTC))]


# ---- upsert / idempotency ---------------------------------------------------

def test_first_run_creates_then_advances_cursor(tmp_path):
    cfg = _cfg(tmp_path)
    rows = [_row("s1", "a@x.edu", created=datetime(2026, 9, 1, tzinfo=UTC)),
            _row("s2", "b@x.edu", created=datetime(2026, 9, 2, tzinfo=UTC))]
    client = FakeTwenty()
    r = sync.run(cfg, conn=FakeConn(rows), client=client)
    assert r.created == 2 and r.updated == 0
    assert [p["studybuddyUserId"] for p in client.creates] == ["s1", "s2"]
    saved = state.load(cfg.state_path)
    assert saved.student_id == "s2" and saved.created_at == datetime(2026, 9, 2, tzinfo=UTC)


def test_rerun_is_idempotent_skips_done_rows(tmp_path):
    cfg = _cfg(tmp_path)
    rows = [_row("s1", "a@x.edu", created=datetime(2026, 9, 1, tzinfo=UTC)),
            _row("s2", "b@x.edu", created=datetime(2026, 9, 2, tzinfo=UTC))]
    client = FakeTwenty()
    sync.run(cfg, conn=FakeConn(rows), client=client)
    # Same rows again: the cursor is past both, so nothing is touched.
    client2 = FakeTwenty(existing=client.existing)
    r2 = sync.run(cfg, conn=FakeConn(rows), client=client2)
    assert r2.seen == 2 and r2.created == 0 and r2.updated == 0
    assert client2.creates == [] and client2.updates == []


def test_existing_record_is_patched_not_duplicated(tmp_path):
    cfg = _cfg(tmp_path)
    rows = [_row("s1", "a@x.edu", created=datetime(2026, 9, 1, tzinfo=UTC))]
    # Cursor absent but Twenty already has the person (e.g. the state file was lost).
    client = FakeTwenty(existing={"s1": {"id": "rec-s1", "studybuddyUserId": "s1"}})
    r = sync.run(cfg, conn=FakeConn(rows), client=client)
    assert r.created == 0 and r.updated == 1
    assert client.creates == [] and client.updates[0][0] == "rec-s1"


# ---- cursor: stop on failure ------------------------------------------------

def test_failure_stops_cursor_at_last_success(tmp_path):
    cfg = _cfg(tmp_path)
    rows = [_row("s1", "a@x.edu", created=datetime(2026, 9, 1, tzinfo=UTC)),
            _row("s2", "b@x.edu", created=datetime(2026, 9, 2, tzinfo=UTC)),
            _row("s3", "c@x.edu", created=datetime(2026, 9, 3, tzinfo=UTC))]
    client = FakeTwenty(fail_write_on="s2")
    r = sync.run(cfg, conn=FakeConn(rows), client=client)
    assert r.created == 1 and r.stopped_at == "s2"
    assert "s3" not in [sid for sid, _ in r.processed]
    saved = state.load(cfg.state_path)
    assert saved.student_id == "s1"               # did not advance past the failure


def test_no_secret_in_stop_error(tmp_path):
    cfg = _cfg(tmp_path)
    rows = [_row("s1", "a@x.edu", created=datetime(2026, 9, 1, tzinfo=UTC))]

    class LeakyClient(FakeTwenty):
        def create_person(self, payload):
            raise TwentyError("auth failed with Authorization: Bearer sk-live-SECRET123")

    r = sync.run(cfg, conn=FakeConn(rows), client=LeakyClient())
    assert r.stopped_at == "s1"
    assert "sk-live-SECRET123" not in (r.error or "") and "***" in (r.error or "")


# ---- dry run ----------------------------------------------------------------

def test_dry_run_writes_nothing_and_keeps_cursor(tmp_path):
    cfg = _cfg(tmp_path)
    rows = [_row("s1", "a@x.edu", created=datetime(2026, 9, 1, tzinfo=UTC)),
            _row("s2", "b@x.edu", created=datetime(2026, 9, 2, tzinfo=UTC))]
    client = FakeTwenty(existing={"s1": {"id": "rec-s1", "studybuddyUserId": "s1"}})
    r = sync.run(cfg, conn=FakeConn(rows), client=client, dry_run=True)
    assert r.would_create == 1 and r.would_update == 1
    assert client.creates == [] and client.updates == []
    assert client.lookups == ["s1", "s2"], "dry run still performs Twenty lookups"
    assert not cfg.state_path.exists(), "dry run does not write the cursor"


# ---- bounds -----------------------------------------------------------------

def test_bounds_first_run_and_cursor_and_since():
    assert sync._bounds(None, None) == (None, None)
    cur = state.Cursor(datetime(2026, 9, 2, tzinfo=UTC), "s2")
    assert sync._bounds(cur, None) == (datetime(2026, 9, 2, tzinfo=UTC), (datetime(2026, 9, 2, tzinfo=UTC), "s2"))
    since_dt = datetime(2026, 9, 5, tzinfo=UTC)
    assert sync._bounds(cur, "2026-09-05T00:00:00+00:00") == (since_dt, (since_dt, ""))
    with pytest.raises(ValueError, match="not an ISO 8601"):
        sync._bounds(None, "nonsense")


def test_since_override_includes_boundary_rows(tmp_path):
    cfg = _cfg(tmp_path)
    boundary = datetime(2026, 9, 5, tzinfo=UTC)
    rows = [_row("s9", "z@x.edu", created=boundary)]          # exactly at --since
    client = FakeTwenty()
    r = sync.run(cfg, conn=FakeConn(rows), client=client, since="2026-09-05T00:00:00+00:00")
    assert r.created == 1


# ---- atomic cursor write ----------------------------------------------------

def test_cursor_write_is_atomic_and_leaves_no_temp(tmp_path):
    path = tmp_path / "nested" / "state.json"
    cur = state.Cursor(datetime(2026, 9, 2, tzinfo=UTC), "s2")
    state.save(path, cur)
    assert json.loads(path.read_text())["last_id"] == "s2"
    assert list(path.parent.glob(".*tmp")) == []
    assert state.load(path) == cur


def test_malformed_cursor_is_reported(tmp_path):
    path = tmp_path / "state.json"
    path.write_text("{}")
    with pytest.raises(state.StateError, match="malformed"):
        state.load(path)


# ---- redaction --------------------------------------------------------------

def test_redact_scrubs_url_password_and_bearer():
    msg = ("connect to postgresql://crm_login:s3cr3t-pw@host:15432/db failed; "
           "header Authorization: Bearer sk-live-abc123")
    out = config.redact(msg)
    assert "s3cr3t-pw" not in out and "sk-live-abc123" not in out
    assert "crm_login:***@host" in out and "Bearer ***" in out


def test_twenty_error_body_is_redacted():
    def opener(method, url, headers, body):
        return 401, b'{"messages":["invalid token Bearer sk-live-SECRET"]}'

    client = TwentyClient("http://localhost:3000", "sk-live-SECRET", opener=opener)
    with pytest.raises(TwentyError) as ei:
        client.find_person_by_studybuddy_id("s1", "studybuddyUserId")
    assert "sk-live-SECRET" not in str(ei.value) and "Bearer ***" in str(ei.value)


def test_twenty_client_sends_bearer_and_filter():
    seen = {}

    def opener(method, url, headers, body):
        seen["method"], seen["url"], seen["headers"] = method, url, headers
        return 200, json.dumps({"data": {"people": [{"id": "rec-1"}]}}).encode()

    client = TwentyClient("http://localhost:3000", "key-123", opener=opener)
    rec = client.find_person_by_studybuddy_id("abc", "studybuddyUserId")
    assert rec == {"id": "rec-1"}
    assert seen["headers"]["Authorization"] == "Bearer key-123"
    assert "filter=studybuddyUserId[eq]:abc" in seen["url"] and seen["method"] == "GET"


# ---- check-fields -----------------------------------------------------------

def test_check_fields_reports_present_and_missing(tmp_path):
    cfg = _cfg(tmp_path)

    class MetaClient:
        def metadata_objects(self):
            return {"data": {"objects": [{"nameSingular": "person", "namePlural": "people",
                     "fields": [{"name": n} for n in
                                ["name", "emails", "contactType", "school", "leadSource", "studybuddyUserId"]]}]}}

    report = sync.check_fields(cfg, client=MetaClient())
    assert report["studybuddyUserId"] is True and report["school"] is True
    assert report["signedUpToStudyBuddy"] is False and report["socialHandle"] is False


def _meta_person(fields):
    return {"nameSingular": "person", "namePlural": "people",
            "fields": [{"name": n} for n in fields]}


def test_check_fields_accepts_data_list_shape(tmp_path):
    """Twenty may return {"data": [objects...]} — a bare list, not a dict."""
    cfg = _cfg(tmp_path)

    class MetaClient:
        def metadata_objects(self):
            return {"data": [_meta_person(
                ["name", "emails", "contactType", "school", "leadSource",
                 "signedUpToStudyBuddy", "studybuddyUserId", "socialHandle"])]}

    report = sync.check_fields(cfg, client=MetaClient())
    assert all(report.values()), report


def test_check_fields_accepts_data_dict_shape(tmp_path):
    """And {"data": {"objects": [...]}} — the GraphQL-ish envelope."""
    cfg = _cfg(tmp_path)

    class MetaClient:
        def metadata_objects(self):
            return {"data": {"objects": [_meta_person(
                ["name", "emails", "contactType", "studybuddyUserId"])]}}

    report = sync.check_fields(cfg, client=MetaClient())
    assert report["studybuddyUserId"] is True and report["contactType"] is True
    assert report["school"] is False


def test_check_fields_bare_objects_and_bad_shapes(tmp_path):
    """A top-level {"objects": [...]} works; a garbage shape reports all
    missing rather than crashing."""
    cfg = _cfg(tmp_path)
    assert sync._metadata_objects({"objects": [_meta_person(["studybuddyUserId"])]})
    for bad in ({"data": "oops"}, {"data": 5}, [], "nope", {"data": {}}):
        assert sync._metadata_objects(bad) == []

    class BadClient:
        def metadata_objects(self):
            return ["unexpected", "list", "at", "top"]

    report = sync.check_fields(cfg, client=BadClient())
    assert not any(report.values()), report


# ---- config loading ---------------------------------------------------------

def test_config_requires_database_url(monkeypatch):
    monkeypatch.delenv("STUDYBUDDY_CRM_DATABASE_URL", raising=False)
    with pytest.raises(config.ConfigError, match="STUDYBUDDY_CRM_DATABASE_URL"):
        config.load(None)


def test_config_json_and_env_override_fields(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDYBUDDY_CRM_DATABASE_URL", "postgresql://u:pw@h/db")
    monkeypatch.setenv("TWENTY_FIELD_SOCIAL_HANDLE", "ig_handle")
    cfg_file = tmp_path / "cfg.json"
    cfg_file.write_text(json.dumps({"twenty_base_url": "http://crm.local:3000/",
                                    "fields": {"studybuddy_user_id": "studybuddy_id"}}))
    cfg = config.load(cfg_file)
    assert cfg.twenty_base_url == "http://crm.local:3000"          # trailing slash trimmed
    assert cfg.fields.studybuddy_user_id == "studybuddy_id"                  # from JSON
    assert cfg.fields.social_handle == "ig_handle"                 # env beats JSON/default


def test_read_api_key_missing_file_is_reported_without_secret(tmp_path):
    cfg = _cfg(tmp_path)   # api_key_file does not exist
    with pytest.raises(config.ConfigError, match="cannot read Twenty API key"):
        cfg.read_api_key()


def test_read_api_key_strips_and_rejects_empty(tmp_path):
    cfg = _cfg(tmp_path)
    cfg.api_key_file.write_text("  my-key\n")
    assert cfg.read_api_key() == "my-key"
    cfg.api_key_file.write_text("   \n")
    with pytest.raises(config.ConfigError, match="empty"):
        cfg.read_api_key()
