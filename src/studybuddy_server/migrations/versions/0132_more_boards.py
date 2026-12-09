"""Careers reads boards for every field (decision 2026-10-19): SmartRecruiters, Workable and Workday join
Greenhouse, Lever and Ashby in `job_boards` and `board_postings`. A SmartRecruiters company is named with capitals
and a Workday board as `tenant.wd5.Site`, so the slug check widens to letters, digits, hyphens, dots and
underscores; which of those a vendor's slug may use is checked in `boards.valid`, before any request.

Revision ID: 0132
Revises: 0131
"""
from alembic import op

revision = "0132"
down_revision = "0131"

_OLD_VENDORS = "('greenhouse', 'lever', 'ashby')"
_VENDORS = "('greenhouse', 'lever', 'ashby', 'smartrecruiters', 'workable', 'workday')"
_OLD_SLUG = "'^[a-z0-9]+(-[a-z0-9]+)*$'"
_SLUG = "'^[A-Za-z0-9]([A-Za-z0-9._-]{0,198}[A-Za-z0-9])?$'"


def _checks(table: str, vendors: str, slug: str) -> str:
    return (f"ALTER TABLE {table} DROP CONSTRAINT {table}_vendor_check, DROP CONSTRAINT {table}_slug_check, "
            f"ADD CONSTRAINT {table}_vendor_check CHECK (vendor IN {vendors}), "
            f"ADD CONSTRAINT {table}_slug_check CHECK (slug ~ {slug});")


def upgrade() -> None:
    op.execute(_checks("job_boards", _VENDORS, _SLUG))
    op.execute(_checks("board_postings", _VENDORS, _SLUG))


def downgrade() -> None:
    # A board only the new vendors keep is forgotten; job_boards then says nothing of that company, as before.
    op.execute(f"DELETE FROM board_postings WHERE vendor NOT IN {_OLD_VENDORS}")
    op.execute(f"DELETE FROM job_boards WHERE vendor IS NOT NULL AND vendor NOT IN {_OLD_VENDORS}")
    op.execute(_checks("job_boards", _OLD_VENDORS, _OLD_SLUG))
    op.execute(_checks("board_postings", _OLD_VENDORS, _OLD_SLUG))
