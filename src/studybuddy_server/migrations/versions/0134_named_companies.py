"""Careers watches the companies students name (decision 2026-10-20).

`careers_named_companies()` gives the night's sweep the companies students
with Careers on named in their search (`careers_profile.companies`), so the
sweep can find each one's public board once and read it from then on. Names
only, once each, lower case, every one (the sweep drops the known before its
nightly cap, so none is starved by its place in the alphabet): never who named them, so it reads across
students as the shared `job_boards` it feeds does.

`job_leads.told_at` is when the student was told of a job as a new match, by
their agent or by the Careers page drawing it: each job once, so a match that
was not shown is still new (review, 2026-10-20).

Revision ID: 0134
Revises: 0133
"""
from alembic import op

revision = "0134"
down_revision = "0133"

UP = """
CREATE FUNCTION careers_named_companies() RETURNS SETOF text AS $$
    SELECT DISTINCT lower(btrim(n.name)) FROM public.preferences p,
           regexp_split_to_table(coalesce(p.careers_profile->>'companies', ''), '[;,]') AS n(name)
    WHERE p.careers_on AND char_length(btrim(n.name)) BETWEEN 2 AND 200
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION careers_named_companies() FROM public;
GRANT EXECUTE ON FUNCTION careers_named_companies() TO studybuddy_app;
ALTER TABLE job_leads ADD COLUMN told_at timestamptz;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("ALTER TABLE job_leads DROP COLUMN told_at; DROP FUNCTION careers_named_companies()")
