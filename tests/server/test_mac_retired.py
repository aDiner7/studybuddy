"""StudyBuddy for Mac is deleted (decision 2026-11-15): what it left in the database opens nothing.

Codex, 2026-11-15: taking the routes away left the Mac window's sessions good for twelve hours and its
grants refreshable, and left visitors' paragraphs in paraphrase_jobs with nothing to delete them."""
import hashlib
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from studybuddy_server import oauth


def _student(owner_engine) -> uuid.UUID:
    with owner_engine.begin() as c:
        return c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, :e) RETURNING id"),
                         {"g": uuid.uuid4().hex, "e": f"{uuid.uuid4().hex[:8]}@x.edu"}).scalar_one()


def _session(owner_engine, sid: uuid.UUID, mac: bool) -> str:
    h = hashlib.sha256(uuid.uuid4().bytes).hexdigest()
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO sessions (token_hash, student_id, expires_at, mac) "
                       "VALUES (:h, :s, now() + interval '1 hour', :m)"), {"h": h, "s": sid, "m": mac})
    return h


def test_a_mac_session_resolves_to_nobody(owner_engine, app_engine):
    sid = _student(owner_engine)
    mac, site = _session(owner_engine, sid, True), _session(owner_engine, sid, False)
    with app_engine.connect() as c:
        assert c.execute(text("SELECT session_student(:h)"), {"h": mac}).scalar() is None
        assert c.execute(text("SELECT session_student(:h)"), {"h": site}).scalar() == sid


def test_the_mac_client_can_ask_for_no_new_grant(app_engine):
    with pytest.raises(oauth.OAuthError) as exc:
        oauth.check_authorize(app_engine, {"client_id": oauth.MAC_CLIENT_ID, "response_type": "code",
                                           "redirect_uri": "http://127.0.0.1:5000/callback",
                                           "code_challenge": "x" * 43, "code_challenge_method": "S256"})
    assert exc.value.code == "invalid_client"


def test_nothing_can_write_a_mac_credential_again(owner_engine):
    """Codex pass 2: a check in the app is not enough while old machines still run. The client's row is gone,
    so the database itself refuses a Mac code or token, whoever writes it and through whichever path."""
    sid = _student(owner_engine)
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM oauth_clients WHERE client_id = :c"),
                         {"c": oauth.MAC_CLIENT_ID}).scalar() == 0
    with pytest.raises(IntegrityError), owner_engine.begin() as c:
        c.execute(text("INSERT INTO connector_tokens (token_hash, student_id, client_id, kind, family, expires_at) "
                       "VALUES (:h, :s, :c, 'refresh', gen_random_uuid(), now() + interval '1 day')"),
                  {"h": uuid.uuid4().hex, "s": sid, "c": oauth.MAC_CLIENT_ID})
    with pytest.raises(IntegrityError), owner_engine.begin() as c:
        c.execute(text("INSERT INTO oauth_codes (code_hash, student_id, client_id, redirect_uri, code_challenge, expires_at) "
                       "VALUES (:h, :s, :c, 'http://127.0.0.1:1/callback', 'x', now() + interval '1 minute')"),
                  {"h": uuid.uuid4().hex, "s": sid, "c": oauth.MAC_CLIENT_ID})


def test_the_app_can_queue_no_paragraph_again(app_engine):
    """Codex pass 2: an old web machine could still queue a visitor's paragraph after the purge, with no worker
    left to delete it. The app's role may no longer write the table."""
    with pytest.raises(ProgrammingError), app_engine.begin() as c:
        c.execute(text("INSERT INTO paraphrase_jobs (input) VALUES ('a visitor''s paragraph')"))


def test_a_mac_code_written_while_the_migration_runs_waits_and_is_then_refused(owner_engine):
    """Codex pass 3: a code an old machine committed between the purge and the client row's delete made the
    foreign key refuse that delete, and the whole migration rolled back. The purge now locks both credential
    tables first, so a concurrent write waits for it and then finds no client."""
    import importlib.util
    from pathlib import Path

    from sqlalchemy.exc import OperationalError
    path = Path(oauth.__file__).parent / "migrations" / "versions" / "0174_retired_credentials.py"
    spec = importlib.util.spec_from_file_location("retire", path)
    retire = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(retire)
    sid = _student(owner_engine)
    code = ("INSERT INTO oauth_codes (code_hash, student_id, client_id, redirect_uri, code_challenge, expires_at) "
            "VALUES (:h, :s, 'studybuddy-mac', 'http://127.0.0.1:1/callback', 'x', now() + interval '1 minute')")
    with owner_engine.begin() as c:           # the database as it was before 0174: the client is there
        c.execute(text("INSERT INTO oauth_clients (client_id, client_name, redirect_uris) "
                       "VALUES ('studybuddy-mac', 'StudyBuddy for Mac', '[]')"))
    migration = owner_engine.connect()
    try:
        tx = migration.begin()
        before, client_and_after = retire.PURGE.split("DELETE FROM oauth_clients")
        migration.execute(text(before))                         # the codes and tokens are purged; the client is not yet
        with pytest.raises(OperationalError), owner_engine.begin() as c:
            c.execute(text("SET LOCAL lock_timeout = '300ms'"))
            c.execute(text(code), {"h": uuid.uuid4().hex, "s": sid})      # an old machine's write: it waits
        migration.execute(text("DELETE FROM oauth_clients" + client_and_after))
        tx.commit()
    finally:
        migration.close()
        with owner_engine.begin() as c:       # whatever happened above, leave the database retired
            c.execute(text("DELETE FROM oauth_codes WHERE client_id = 'studybuddy-mac'"))
            c.execute(text("DELETE FROM oauth_clients WHERE client_id = 'studybuddy-mac'"))
            c.execute(text("REVOKE INSERT ON paraphrase_jobs FROM studybuddy_app"))
    with pytest.raises(IntegrityError), owner_engine.begin() as c:
        c.execute(text(code), {"h": uuid.uuid4().hex, "s": sid})


def test_the_migration_and_a_disconnect_all_do_not_deadlock(owner_engine):
    """Codex pass 4: revoke_all deletes the student's Mac session and then writes oauth_codes; a migration
    that locked the credential tables first and then went for that session held each other for ever, and
    Postgres ended one of them. The migration takes sessions first, as revoke_all does, so it waits its turn."""
    import importlib.util
    import threading
    from pathlib import Path
    path = Path(oauth.__file__).parent / "migrations" / "versions" / "0174_retired_credentials.py"
    spec = importlib.util.spec_from_file_location("retire", path)
    retire = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(retire)
    sid = _student(owner_engine)
    _session(owner_engine, sid, True)
    failed: list[BaseException] = []

    def migrate() -> None:
        try:
            with owner_engine.begin() as c:
                c.execute(text(retire.PURGE))
        except BaseException as exc:                    # noqa: BLE001 - the test reports whatever ended it
            failed.append(exc)

    disconnect = owner_engine.connect()
    try:
        tx = disconnect.begin()                         # revoke_all, paused after its first write
        disconnect.execute(text("DELETE FROM sessions WHERE student_id = :s AND mac"), {"s": sid})
        runner = threading.Thread(target=migrate)
        runner.start()
        runner.join(timeout=1.5)                        # the migration is now waiting on something
        assert runner.is_alive(), "the migration did not wait for the disconnect"
        disconnect.execute(text("SET LOCAL lock_timeout = '3s'"))
        disconnect.execute(text("UPDATE oauth_codes SET used = true WHERE student_id = :s AND NOT used"), {"s": sid})
        disconnect.execute(text("UPDATE connector_tokens SET revoked = true WHERE student_id = :s AND NOT revoked"),
                           {"s": sid})
        tx.commit()
        runner.join(timeout=10)
        assert not runner.is_alive() and failed == []
    finally:
        disconnect.close()
        runner.join(timeout=10)
