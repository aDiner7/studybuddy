"""A referral link's welcome page names who sent it (Ari, 2026-11-17): `referrer_first_name(code)` returns the first
word of the name the referrer signed in with, and nothing else about them, for a living account; NULL otherwise. Any
holder of the link may see it, which is what sharing the link shows.

Revision ID: 0180
Revises: 0179
"""
from alembic import op

revision = "0180"
down_revision = "0179"


def upgrade() -> None:
    op.execute(r"""
CREATE FUNCTION referrer_first_name(p_code text) RETURNS text AS $$
    -- The first run of characters that are not whitespace of any kind (Codex passes 1-2): every character Python's
    -- str.isspace() names, plus the zero-width ones, listed outright, because \s follows the database's locale.
    SELECT nullif(left(substring(name FROM
        '^[\x09-\x0d\x1c-\x20\x85\xa0\u1680\u2000-\u200b\u2028\u2029\u202f\u205f\u3000\ufeff]*'
        '([^\x09-\x0d\x1c-\x20\x85\xa0\u1680\u2000-\u200b\u2028\u2029\u202f\u205f\u3000\ufeff]+)'), 40), '')
      FROM public.students
     WHERE referral_code = p_code AND state <> 'deleted'
     LIMIT 1
$$ LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION referrer_first_name(text) FROM public;
GRANT EXECUTE ON FUNCTION referrer_first_name(text) TO studybuddy_app;
""")


def downgrade() -> None:
    op.execute("DROP FUNCTION referrer_first_name(text)")
