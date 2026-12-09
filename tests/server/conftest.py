"""An ephemeral Postgres cluster for the server tests.

Homebrew's postgresql@16 supplies initdb and pg_ctl; the cluster lives in
a temp dir, listens on a unix socket only, and is thrown away after the
session. Set STUDYBUDDY_TEST_PG_BIN if the binaries are elsewhere. Skipped,
not failed, when no initdb is found: the local-build suite has no
Postgres and must stay green.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine, create_engine, text

from studybuddy_server import db

_BIN_HINTS = ("/opt/homebrew/opt/postgresql@16/bin", "/usr/lib/postgresql/16/bin")


def _pg_bin() -> Path | None:
    hint = os.environ.get("STUDYBUDDY_TEST_PG_BIN")
    for d in ([hint] if hint else []) + list(_BIN_HINTS):
        if d and (Path(d) / "initdb").exists():
            return Path(d)
    found = shutil.which("initdb")
    return Path(found).parent if found else None


@pytest.fixture(scope="session")
def pg_cluster(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    pg = _pg_bin()
    if pg is None:
        pytest.skip("no Postgres binaries; server tests need postgresql@16")
    root = tmp_path_factory.mktemp("pg")
    data = root / "data"
    # A unix socket path is capped at 104 bytes on macOS, and pytest's tmp
    # dir under /private/var/folders is longer than that; /tmp is short.
    sock = Path(tempfile.mkdtemp(prefix="studybuddy-pg-", dir="/tmp"))
    # Without a valid locale Postgres on macOS dies with "postmaster became
    # multithreaded during startup"; LC_ALL=C is the documented fix.
    env = {**os.environ, "LC_ALL": "C"}
    subprocess.run(
        [pg / "initdb", "-D", data, "-U", "postgres", "--auth=trust", "-E", "UTF8", "--no-locale"],
        check=True, capture_output=True, env=env,
    )
    subprocess.run(
        [pg / "pg_ctl", "-D", data, "-w", "-l", root / "pg.log", "start",
         "-o", f"-c listen_addresses='' -k {sock} -c fsync=off"],
        check=True, capture_output=True, env=env,
    )
    try:
        yield {"sock": str(sock)}
    finally:
        subprocess.run([pg / "pg_ctl", "-D", data, "-m", "immediate", "stop"],
                       capture_output=True)
        shutil.rmtree(sock, ignore_errors=True)


@pytest.fixture(scope="session")
def migrated_db(pg_cluster: dict[str, str]) -> dict[str, str]:
    """A fresh database at head, with a login for studybuddy_app."""
    sock = pg_cluster["sock"]
    name = "studybuddy_" + uuid.uuid4().hex[:8]
    admin = f"postgresql+psycopg://postgres@/postgres?host={sock}"
    with create_engine(admin, isolation_level="AUTOCOMMIT").connect() as c:
        # Migrate as an ordinary owner, not a superuser: a superuser bypasses
        # row-level security and would hide a missing owner policy.
        c.execute(text(
            "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='studybuddy_owner') "
            "THEN CREATE ROLE studybuddy_owner LOGIN CREATEROLE; END IF; END $$"))
        c.execute(text(f'CREATE DATABASE "{name}" OWNER studybuddy_owner'))
    owner_url = f"postgresql+psycopg://studybuddy_owner@/{name}?host={sock}"
    db.migrate(owner_url, app_password="app-pw", billing_password="billing-pw")
    return {"owner": owner_url,
            "app": f"postgresql+psycopg://studybuddy_app_login@/{name}?host={sock}",
            "billing": f"postgresql+psycopg://studybuddy_billing_login@/{name}?host={sock}"}


@pytest.fixture(scope="session")
def owner_engine(migrated_db: dict[str, str]) -> Engine:
    return create_engine(migrated_db["owner"])


@pytest.fixture(scope="session")
def app_engine(migrated_db: dict[str, str]) -> Engine:
    return db.app_engine(migrated_db["app"])


@pytest.fixture(scope="session")
def billing_engine(migrated_db: dict[str, str]) -> Engine:
    return db.billing_engine(migrated_db["billing"])


@pytest.fixture(scope="module")
def old_path(owner_engine: Engine) -> Iterator[None]:
    """The shelved old path's tests (decision 2026-10-03): for one module, a new account starts
    off the agent path, as every account did before 0078. Put back after the module."""
    with owner_engine.begin() as c:
        c.execute(text("ALTER TABLE preferences ALTER COLUMN agent_path SET DEFAULT false"))
        c.execute(text("ALTER TABLE students DISABLE TRIGGER preferences_at_sign_up"))
    yield
    with owner_engine.begin() as c:
        c.execute(text("ALTER TABLE preferences ALTER COLUMN agent_path SET DEFAULT true"))
        c.execute(text("ALTER TABLE students ENABLE TRIGGER preferences_at_sign_up"))


@pytest.fixture
def two_students(owner_engine: Engine) -> tuple[uuid.UUID, uuid.UUID]:
    """Two fresh students, created as the owner (sign-up runs as owner)."""
    ids = []
    with owner_engine.begin() as c:
        for _ in range(2):
            sid = c.execute(text(
                "INSERT INTO students (google_sub, email) VALUES (:sub, :email) RETURNING id"
            ), {"sub": uuid.uuid4().hex, "email": "s@example.edu"}).scalar_one()
            ids.append(sid)
    return ids[0], ids[1]


@pytest.fixture(autouse=True)
def _no_typesafe(monkeypatch: pytest.MonkeyPatch) -> None:
    """Careers reads TYPESAFE_API_KEY at import and the first sort then goes to
    Jev whatever client a test hands in. No test may: a key in the shell
    would send test data to TypeSafe."""
    from studybuddy_server import scorer
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)       # and a module imported inside a test finds no key
    monkeypatch.setattr(scorer, "JEV", None)



@pytest.fixture(autouse=True)
def _dashboard_in_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    """The browser gate off (decision 2026-10-03): the route tests browse the dashboard as the page in
    Claude sees it. test_site_gate.py turns it back on."""
    from studybuddy_server import inclaude
    monkeypatch.setattr(inclaude, "BROWSER_GATE", False)


@pytest.fixture(autouse=True)
def _careers_open(monkeypatch: pytest.MonkeyPatch) -> None:
    """Careers' invite gate off (decision 2026-10-24): the Careers tests use it as a granted account does.
    test_careers_gate.py turns it back on."""
    from studybuddy_server import careers
    monkeypatch.setattr(careers, "GATE", False)


@pytest.fixture(autouse=True)
def _no_held_diagrams() -> None:
    """A diagram that failed is held in module state (documents._failed): one test's failure is not the next's."""
    from studybuddy_server import documents
    documents._failed.clear()


@pytest.fixture(autouse=True)
def _referrals_flag_reset():
    """STUDYBUDDY_REFERRALS lands in module globals when an app is built (decision 2026-11-21). Reset them before each
    test so one test's app cannot leak its flag into the next; the friends tests ran with it on before 2026-11-21."""
    from studybuddy_server import billing, tools
    tools.REFERRALS = billing.REFERRALS = True
    yield
