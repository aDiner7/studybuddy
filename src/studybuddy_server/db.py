"""Postgres access with tenant isolation (hosted-behavior §2 rule 4).

Two roles. The migration role owns the tables. The application role,
`studybuddy_app`, is not the owner, so row-level security applies to it and
`FORCE ROW LEVEL SECURITY` makes sure it applies even if that ever
changes. Every private table has one policy: the row's `student_id`
must equal the connection's `studybuddy.student_id` setting. With no setting
the comparison is NULL, so an unscoped query sees nothing and an
unscoped insert is refused.

`student_scope()` is the only sanctioned way to touch private tables. It
sets the id with SET LOCAL inside a transaction, so it cannot leak to the
next use of a pooled connection.
"""
from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, text

APP_ROLE = "studybuddy_app"
DATABASE_URL_ENV = "STUDYBUDDY_DATABASE_URL"
BILLING_URL_ENV = "STUDYBUDDY_BILLING_DATABASE_URL"
MIGRATION_URL_ENV = "STUDYBUDDY_MIGRATION_DATABASE_URL"
MIGRATIONS = Path(__file__).with_name("migrations")


def normalise(url: str) -> str:
    """Fly hands out `postgres://`; SQLAlchemy wants the driver named."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def _url(env: str) -> str:
    url = os.environ.get(env, "").strip()
    if not url:
        raise RuntimeError(f"{env} is not set")
    return normalise(url)


def app_engine(url: str | None = None) -> Engine:
    return create_engine(normalise(url) if url else _url(DATABASE_URL_ENV), pool_pre_ping=True)


def billing_engine(url: str | None = None) -> Engine:
    """The billing role's engine: the webhook, the nightly expiry and the
    admin ledger. It can reach nothing private except through its doors."""
    return create_engine(normalise(url) if url else _url(BILLING_URL_ENV), pool_pre_ping=True)


def migrate_engine(url: str | None = None) -> Engine:
    """The owner-role engine, for maintenance that runs over every student
    (key rewrap, backups). Never for a request."""
    return create_engine(normalise(url) if url else _url(MIGRATION_URL_ENV), pool_pre_ping=True)


def _login_role(c, name: str, member_of: str, password: str) -> None:
    exists = c.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :n"), {"n": name}).scalar()
    literal = password.replace("'", "''")
    if exists:
        c.execute(text(f"ALTER ROLE {name} LOGIN PASSWORD '{literal}'"))
    else:
        c.execute(text(f"CREATE ROLE {name} LOGIN PASSWORD '{literal}' IN ROLE {member_of}"))


def migrate(url: str | None = None, app_password: str | None = None,
            billing_password: str | None = None, crm_password: str | None = None) -> None:
    """Bring the schema to head as the owner role, then grant studybuddy_app.

    With `app_password` (STUDYBUDDY_APP_ROLE_PASSWORD on Fly) the login role the
    app connects as is created or re-keyed: a member of studybuddy_app, no more.
    `crm_password` (STUDYBUDDY_CRM_ROLE_PASSWORD) does the same for the CRM pull's
    read-only login, a member of studybuddy_crm_reader (migration 0135).
    """
    cfg = Config()
    owner = normalise(url) if url else _url(MIGRATION_URL_ENV)
    cfg.set_main_option("script_location", str(MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", owner)
    command.upgrade(cfg, "head")
    # A role password cannot be a bind parameter; it is quoted as a literal.
    # CREATE ROLE's defaults are already NOSUPERUSER / NOBYPASSRLS, and naming
    # them on ALTER needs a superuser, which the test owner is not.
    password = app_password if app_password is not None else os.environ.get("STUDYBUDDY_APP_ROLE_PASSWORD", "")
    billing = billing_password if billing_password is not None else os.environ.get("STUDYBUDDY_BILLING_ROLE_PASSWORD", "")
    crm = crm_password if crm_password is not None else os.environ.get("STUDYBUDDY_CRM_ROLE_PASSWORD", "")
    with create_engine(owner, isolation_level="AUTOCOMMIT").connect() as c:
        if password:
            _login_role(c, "studybuddy_app_login", "studybuddy_app", password)
        if billing:
            _login_role(c, "studybuddy_billing_login", "studybuddy_billing", billing)
        if crm:
            _login_role(c, "studybuddy_crm_login", "studybuddy_crm_reader", crm)


@contextmanager
def student_scope(engine: Engine, student_id: uuid.UUID) -> Iterator[Connection]:
    """A transaction in which every private table is filtered to one student."""
    with engine.begin() as conn:
        conn.execute(
            text("SELECT set_config('studybuddy.student_id', :sid, true)"),
            {"sid": str(student_id)},
        )
        yield conn


@contextmanager
def shared_scope(engine: Engine) -> Iterator[Connection]:
    """A transaction with no student. Private tables return nothing here."""
    with engine.begin() as conn:
        yield conn
