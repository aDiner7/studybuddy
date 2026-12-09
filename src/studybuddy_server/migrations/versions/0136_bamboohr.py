"""Careers also reads BambooHR boards (decision 2026-10-19): `bamboohr` joins the vendors `job_boards` and
`board_postings` may name. A BambooHR board is a company's own subdomain of bamboohr.com, reached by the company's
name like the fixed-host five; its slug is a plain slug, which 0132's widened slug check already admits, so only the
vendor check widens here.

Revision ID: 0136
Revises: 0135
"""
from alembic import op

revision = "0136"
down_revision = "0135"

_OLD_VENDORS = "('greenhouse', 'lever', 'ashby', 'smartrecruiters', 'workable', 'workday')"
_VENDORS = "('greenhouse', 'lever', 'ashby', 'smartrecruiters', 'workable', 'workday', 'bamboohr')"


def _check(table: str, vendors: str) -> str:
    return (f"ALTER TABLE {table} DROP CONSTRAINT {table}_vendor_check, "
            f"ADD CONSTRAINT {table}_vendor_check CHECK (vendor IN {vendors});")


def upgrade() -> None:
    op.execute(_check("job_boards", _VENDORS))
    op.execute(_check("board_postings", _VENDORS))


def downgrade() -> None:
    # A board only BambooHR kept is forgotten; job_boards then says nothing of that company, as before.
    op.execute("DELETE FROM board_postings WHERE vendor = 'bamboohr'")
    op.execute("DELETE FROM job_boards WHERE vendor = 'bamboohr'")
    op.execute(_check("job_boards", _OLD_VENDORS))
    op.execute(_check("board_postings", _OLD_VENDORS))
