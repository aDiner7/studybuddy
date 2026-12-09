"""Key rotation re-wraps every stored secret without decrypting; backups
are encrypted under their own key, pruned at thirty days, and a restore
into a fresh database is rehearsed for real."""
import base64
import os
import subprocess
import uuid
from pathlib import Path
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, text

from studybuddy_server import backup, crypto, rewrap
from studybuddy_server.canvas_link import link_canvas
from studybuddy_server.google_mirror import store as store_google


def _keys(*kids):
    return crypto.MasterKeys.from_env(",".join(f"{k}:{base64.b64encode(os.urandom(32)).decode()}" for k in kids))


def _unique_keys(*names):
    """Key ids unique to this test: the shared database holds other tests'
    students under their own "k1"s, which a rotation must skip, not fail."""
    tag = uuid.uuid4().hex[:6]
    return _keys(*(f"{n}-{tag}" for n in names))


def test_rewrap_moves_every_blob_to_the_current_key_and_is_idempotent(owner_engine, app_engine):
    old = _unique_keys("k1")
    with owner_engine.begin() as c:
        sid = c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, 'r@y.edu') RETURNING id"),
                        {"g": uuid.uuid4().hex}).scalar_one()
    link_canvas(app_engine, old, sid, "yu", "1~tok", prove=lambda o, t: "4242")
    store_google(app_engine, old, sid, "refresh-1")
    both = crypto.MasterKeys((_unique_keys("k2").current, old.current))
    first = rewrap.rewrap_all(owner_engine, both)
    assert first["canvas_token"] == 1 and first["google_refresh"] == 1
    second = rewrap.rewrap_all(owner_engine, both)
    assert second["canvas_token"] == 0 and second["google_refresh"] == 0
    assert second["unknown_key"] == first["unknown_key"], "other tests' keys are skipped, never touched"
    with owner_engine.connect() as c:
        row = c.execute(text("SELECT canvas_token, google_refresh FROM student_secrets WHERE student_id = :s"),
                        {"s": sid}).one()
    new_kid = both.current[0]
    assert crypto.key_id(bytes(row.canvas_token)) == new_kid and crypto.key_id(bytes(row.google_refresh)) == new_kid
    new_only = crypto.MasterKeys((both.current,))
    assert crypto.decrypt(bytes(row.canvas_token), new_only, crypto.token_context(sid)) == b"1~tok"
    assert crypto.decrypt(bytes(row.google_refresh), new_only, f"google_refresh:{sid}") == b"refresh-1"


def test_backup_encryption_round_trip_and_refusals():
    key = backup.backup_key(base64.b64encode(os.urandom(32)).decode())
    blob = backup.encrypt(b"PGDMP...", key)
    assert blob[:8] == b"COASTBK1" and b"PGDMP" not in blob
    assert backup.decrypt(blob, key) == b"PGDMP..."
    with pytest.raises(backup.BackupError):
        backup.decrypt(blob, backup.backup_key(base64.b64encode(os.urandom(32)).decode()))
    with pytest.raises(backup.BackupError):
        backup.decrypt(b"not a backup", key)
    with pytest.raises(backup.BackupError):
        backup.backup_key("short")


class FakeR2:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, ContentType=None):
        self.objects[Key] = Body

    def list_objects_v2(self, Bucket, Prefix):
        return {"Contents": [{"Key": k} for k in self.objects if k.startswith(Prefix)]}

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key)

    def get_object(self, Bucket, Key):
        import io
        return {"Body": io.BytesIO(self.objects[Key])}


def test_run_uploads_encrypted_and_prunes_at_thirty_days():
    key = backup.backup_key(base64.b64encode(os.urandom(32)).decode())
    r2 = FakeR2()
    now = datetime(2026, 10, 1, 6, 0, tzinfo=timezone.utc)
    r2.objects[backup.object_key(now - timedelta(days=31))] = b"old"
    r2.objects[backup.object_key(now - timedelta(days=29))] = b"recent"
    r2.objects["unrelated/file"] = b"x"
    name = backup.run("postgresql://x", key, r2, "bucket", now=now, dumper=lambda url: b"DUMP" + url.encode())
    assert name == "studybuddy-db/2026-10-01T060000Z.dump.enc"
    assert backup.decrypt(r2.objects[name], key) == b"DUMPpostgresql://x"
    assert backup.object_key(now - timedelta(days=31)) not in r2.objects
    assert backup.object_key(now - timedelta(days=29)) in r2.objects and "unrelated/file" in r2.objects


def test_restore_rehearsal_into_a_fresh_database(migrated_db, owner_engine, pg_cluster):
    """The real thing: pg_dump the migrated database, encrypt, decrypt, and
    pg_restore into an empty one, then read a row back."""
    key = backup.backup_key(base64.b64encode(os.urandom(32)).decode())
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO students (google_sub, email) VALUES ('backup-sub', 'b@y.edu') "
                       "ON CONFLICT DO NOTHING"))
    r2 = FakeR2()
    name = backup.run(migrated_db["owner"], key, r2, "bucket")
    sock = pg_cluster["sock"]
    fresh = "studybuddy_restore_" + uuid.uuid4().hex[:8]
    admin = f"postgresql+psycopg://postgres@/postgres?host={sock}"
    with create_engine(admin, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f'CREATE DATABASE "{fresh}" OWNER studybuddy_owner'))
    target = f"postgresql+psycopg://studybuddy_owner@/{fresh}?host={sock}"
    backup.fetch_and_restore(r2, "bucket", name, key, target)
    with create_engine(target).connect() as c:
        assert c.execute(text("SELECT email FROM students WHERE google_sub = 'backup-sub'")).scalar_one() == "b@y.edu"
        assert c.execute(text("SELECT count(*) FROM pg_policy WHERE polname = 'own_rows'")).scalar_one() >= 10
        # Codex pass B: the role boundary comes back with the rows.
        acl = c.execute(text("SELECT proacl::text FROM pg_proc WHERE proname = 'record_payment'")).scalar_one()
        assert "studybuddy_billing=X" in acl and "studybuddy_app=X" not in acl and "=X/" not in acl.split("studybuddy_owner=X")[0]
        assert c.execute(text("SELECT has_function_privilege('studybuddy_app', 'record_payment(uuid,text,integer,text,date,text,text,text,boolean)', "
                              "'EXECUTE')")).scalar_one() is False
        assert c.execute(text("SELECT has_table_privilege('studybuddy_app', 'students', 'SELECT')")).scalar_one() is True
        assert c.execute(text("SELECT has_column_privilege('studybuddy_app', 'students', 'state', 'UPDATE')")).scalar_one() is False


def test_the_password_never_reaches_argv(monkeypatch):
    """Codex pass B: pg_dump gets the password from its environment."""
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"], seen["env"] = cmd, kw.get("env") or {}
        Path(cmd[[i for i, a in enumerate(cmd) if a.startswith("--file=")][0]][7:]).write_bytes(b"PGDMP")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(backup.subprocess, "run", fake_run)
    backup.dump("postgresql+psycopg://studybuddy:s3cret@db.internal:5432/studybuddy")
    assert "s3cret" not in " ".join(seen["cmd"]) and seen["env"]["PGPASSWORD"] == "s3cret"
    assert "postgresql://studybuddy@db.internal:5432/studybuddy" in seen["cmd"]
    assert "STUDYBUDDY_MASTER_KEYS" not in seen["env"]


@pytest.mark.parametrize("url, expected_url, password", [
    ("postgresql://studybuddy@db.internal:5432/studybuddy?password=s3cret&sslmode=require",
     "postgresql://studybuddy@db.internal:5432/studybuddy?sslmode=require", "s3cret"),
    ("postgresql+psycopg://studybuddy:p%40ss@db.internal/studybuddy", "postgresql://studybuddy@db.internal/studybuddy", "p@ss"),
    ("postgresql://studybuddy:s3cret@[::1]:5432/studybuddy", "postgresql://studybuddy@[::1]:5432/studybuddy", "s3cret"),
    ("postgresql://studybuddy@db.internal/studybuddy?password=a%2Bb%3Fc", "postgresql://studybuddy@db.internal/studybuddy", "a+b?c"),
    ("postgresql://studybuddy@db.internal/studybuddy?%70assword=s3cret&sslmode=require",
     "postgresql://studybuddy@db.internal/studybuddy?sslmode=require", "s3cret"),
])
def test_every_password_form_leaves_the_url_intact(url, expected_url, password):
    """Codex pass C: a query-string password, a percent-encoded one, and
    an IPv6 authority."""
    clean, env = backup._split_password(url)
    assert clean == expected_url and env["PGPASSWORD"] == password
    assert password not in clean and "password=" not in clean


def test_restore_gets_the_password_from_the_environment_too(monkeypatch):
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"], seen["env"] = cmd, kw.get("env") or {}
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(backup.subprocess, "run", fake_run)
    backup.restore(b"PGDMP", "postgresql://studybuddy@[::1]/studybuddy?password=s3cret")
    assert "s3cret" not in " ".join(seen["cmd"]) and seen["env"]["PGPASSWORD"] == "s3cret"
    assert "--dbname=postgresql://studybuddy@[::1]/studybuddy" in seen["cmd"]


def test_no_password_passes_through_and_a_raw_query_character_in_one_is_refused():
    clean, env = backup._split_password("postgresql://studybuddy@db.internal/studybuddy?sslmode=require")
    assert clean == "postgresql://studybuddy@db.internal/studybuddy?sslmode=require" and "PGPASSWORD" not in env
    for url in ("postgresql://studybuddy:pa?ss@db.internal/studybuddy", "postgresql://studybuddy:pa#ss@db.internal/studybuddy",
                "postgresql://studybuddy@db.internal/studybuddy?password=part#secret"):
        with pytest.raises(backup.BackupError):
            backup._split_password(url)
    assert backup._scrubbed("x\ny", {"PGPASSWORD": ""}) == "x\ny"
    assert backup._scrubbed("bad s3cret here", {"PGPASSWORD": "s3cret"}) == "bad *** here"


def test_the_restore_log_line_carries_no_password(monkeypatch, caplog):
    monkeypatch.setattr(backup, "backup_key", lambda: b"k" * 32)
    monkeypatch.setattr(backup, "r2_client", lambda: object())
    monkeypatch.setattr(backup, "fetch_and_restore", lambda *a: None)
    monkeypatch.setenv("STUDYBUDDY_R2_BUCKET", "b")
    with caplog.at_level("INFO"):
        backup.main(["restore", "studybuddy-2026-09-08.dump.enc", "postgresql://studybuddy@db.internal/studybuddy?password=s3cret"])
    assert "s3cret" not in caplog.text and "db.internal" in caplog.text


def test_an_encoded_parameter_name_never_reaches_argv(monkeypatch):
    """Codex pass D: libpq decodes `%70assword` to `password`; so must the split."""
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"], seen["env"] = cmd, kw.get("env") or {}
        Path(cmd[[i for i, a in enumerate(cmd) if a.startswith("--file=")][0]][7:]).write_bytes(b"PGDMP")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(backup.subprocess, "run", fake_run)
    backup.dump("postgresql://studybuddy@db.internal/studybuddy?%70assword=s3cret")
    assert "s3cret" not in " ".join(seen["cmd"]) and seen["env"]["PGPASSWORD"] == "s3cret"


def _dump_naming_a_role(pg_cluster, role: str) -> tuple[bytes, str]:
    """A dump whose policy and grant name `role`, from a cluster that then
    forgets the role: what a backup looks like to a brand-new server."""
    sock = pg_cluster["sock"]
    admin = f"postgresql+psycopg://postgres@/postgres?host={sock}"
    src = "studybuddy_src_" + uuid.uuid4().hex[:8]
    with create_engine(admin, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f'CREATE ROLE "{role}"'))
        c.execute(text(f'CREATE DATABASE "{src}"'))
    with create_engine(f"postgresql+psycopg://postgres@/{src}?host={sock}").begin() as c:
        c.execute(text("CREATE TABLE notes (id int PRIMARY KEY, body text)"))
        c.execute(text("INSERT INTO notes VALUES (1, 'kept')"))
        c.execute(text("ALTER TABLE notes ENABLE ROW LEVEL SECURITY"))
        c.execute(text(f'CREATE POLICY owner_all ON notes TO "{role}" USING (true) WITH CHECK (true)'))
        c.execute(text(f'GRANT SELECT ON notes TO "{role}"'))
    data = backup.dump(f"postgresql://postgres@/{src}?host={sock}")
    with create_engine(admin, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f'DROP DATABASE "{src}" WITH (FORCE)'))
        c.execute(text(f'DROP ROLE "{role}"'))
    return data, admin


def test_restore_creates_the_roles_the_dump_names(pg_cluster):
    """The restore drill of 2026-09-17: production's dump named a third role,
    studybuddy_school (Fly's owner user), in 27 policies, and pg_restore died at
    the first one on a server that had never heard of it. The docstring
    promised two roles. A restore now makes what the dump names."""
    role = "drill_owner_" + uuid.uuid4().hex[:8]
    data, admin = _dump_naming_a_role(pg_cluster, role)
    sock = pg_cluster["sock"]
    fresh = "studybuddy_restore_" + uuid.uuid4().hex[:8]
    with create_engine(admin, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f'CREATE DATABASE "{fresh}"'))
    backup.restore(data, f"postgresql://postgres@/{fresh}?host={sock}")
    with create_engine(f"postgresql+psycopg://postgres@/{fresh}?host={sock}").connect() as c:
        assert c.execute(text("SELECT body FROM notes WHERE id = 1")).scalar_one() == "kept"
        assert c.execute(text("SELECT roles::text FROM pg_policies WHERE policyname = 'owner_all'")).scalar_one() == "{" + role + "}"
        made = c.execute(text("SELECT rolcanlogin, rolsuper FROM pg_roles WHERE rolname = :r"), {"r": role}).one()
    assert made == (False, False), "a placeholder for the grants: it cannot log in and holds nothing else"


def test_a_restore_that_may_not_create_a_role_says_which(pg_cluster):
    role = "drill_owner_" + uuid.uuid4().hex[:8]
    data, admin = _dump_naming_a_role(pg_cluster, role)
    sock = pg_cluster["sock"]
    fresh, who = "studybuddy_restore_" + uuid.uuid4().hex[:8], "drill_limited_" + uuid.uuid4().hex[:8]
    with create_engine(admin, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f'CREATE ROLE "{who}" LOGIN'))
        c.execute(text(f'CREATE DATABASE "{fresh}" OWNER "{who}"'))
    with pytest.raises(backup.BackupError) as err:
        backup.restore(data, f"postgresql://{who}@/{fresh}?host={sock}")
    assert role in str(err.value) and "CREATE ROLE" in str(err.value)
