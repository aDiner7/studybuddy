"""Where membership shows (plan 2026-10-03, slice 2).

`preferences.member_welcomed`: the one-time welcome on Today was dismissed.
`members_so_far()`: how many have ever joined, for the Settings line. The
counter only goes up and hands out numbers without gaps, so it is the highest
number given; the app role cannot read the counter, so it asks this door.

Revision ID: 0083
Revises: 0082
"""
from alembic import op

revision = "0083"
down_revision = "0082"

SQL = """
ALTER TABLE preferences ADD COLUMN member_welcomed boolean NOT NULL DEFAULT false;

CREATE FUNCTION members_so_far() RETURNS integer AS $$
    SELECT n FROM public.member_counter
$$ LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION members_so_far() FROM public;
GRANT EXECUTE ON FUNCTION members_so_far() TO studybuddy_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP FUNCTION members_so_far(); ALTER TABLE preferences DROP COLUMN member_welcomed")
