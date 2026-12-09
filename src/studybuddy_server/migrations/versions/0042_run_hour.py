"""The night runs at the student's hour in their zone (decision 2026-09-17).

One 01:00 New York for every student, queued in a batch, became a Settings
choice: a zone (NULL means the university's), an hour (default 2) and the
weekdays (seven 0/1 flags, Monday first). `enqueue_nights` now takes the
clock instead of a date and queues a student's night the minute their own
local clock has passed their hour on a chosen day, once per local date.

Revision ID: 0042
Revises: 0041
"""
from alembic import op

revision = "0042"
down_revision = "0041"

SQL = """
ALTER TABLE preferences
    ADD COLUMN run_tz text,
    ADD COLUMN run_hour integer NOT NULL DEFAULT 2 CHECK (run_hour BETWEEN 0 AND 23),
    ADD COLUMN run_days text NOT NULL DEFAULT '1111111' CHECK (run_days ~ '^[01]{7}$');

-- A zone name that Postgres does not know falls back to New York rather
-- than failing the enqueue for every student (a test university carries
-- "America/Atlantis"; a typo in universities.timezone would do the same).
CREATE OR REPLACE FUNCTION safe_zone(z text) RETURNS text AS $$
BEGIN
    PERFORM now() AT TIME ZONE z;
    RETURN z;
EXCEPTION WHEN invalid_parameter_value THEN
    RETURN 'America/New_York';
END $$ LANGUAGE plpgsql IMMUTABLE;

DROP FUNCTION enqueue_nights(date);
-- Tonight's job for every linked student whose own clock has passed their
-- hour on a day they chose, once: the row is unique on student and local
-- date, so a rerun adds nothing and a changed hour applies to the next
-- date with no job. The clock is a parameter so a test can set it.
CREATE OR REPLACE FUNCTION enqueue_nights(p_now timestamptz DEFAULT now()) RETURNS integer AS $$
    WITH due AS (
        SELECT ls.id AS student_id,
               p_now AT TIME ZONE safe_zone(COALESCE(p.run_tz, u.timezone, 'America/New_York')) AS local_now,
               COALESCE(p.run_hour, 2) AS hour,
               COALESCE(p.run_days, '1111111') AS days
        FROM public.linked_students() AS ls(id)
        JOIN public.students s ON s.id = ls.id
        LEFT JOIN public.universities u ON u.id = s.university_id
        LEFT JOIN public.preferences p ON p.student_id = s.id),
    ins AS (
        INSERT INTO public.jobs (student_id, kind, due_on)
        SELECT student_id, 'night', local_now::date FROM due
        WHERE extract(hour FROM local_now) >= hour
          AND substr(days, extract(isodow FROM local_now)::int, 1) = '1'
        ON CONFLICT (student_id, kind, due_on) DO NOTHING RETURNING 1)
    SELECT count(*)::integer FROM ins
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION enqueue_nights(timestamptz) FROM public;
GRANT EXECUTE ON FUNCTION enqueue_nights(timestamptz) TO studybuddy_app;
"""

DOWN = """
DROP FUNCTION enqueue_nights(timestamptz);
CREATE OR REPLACE FUNCTION enqueue_nights(p_due date) RETURNS integer AS $$
    WITH ins AS (
        INSERT INTO public.jobs (student_id, kind, due_on)
        SELECT id, 'night', p_due FROM public.linked_students() AS id
        ON CONFLICT (student_id, kind, due_on) DO NOTHING RETURNING 1)
    SELECT count(*)::integer FROM ins
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION enqueue_nights(date) FROM public;
GRANT EXECUTE ON FUNCTION enqueue_nights(date) TO studybuddy_app;
ALTER TABLE preferences DROP COLUMN run_tz, DROP COLUMN run_hour, DROP COLUMN run_days;
DROP FUNCTION safe_zone(text);
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute(DOWN)
