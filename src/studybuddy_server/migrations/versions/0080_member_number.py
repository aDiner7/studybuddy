"""Membership is a permanent number at the first finished run (decision 2026-10-03).

`students.member_no`: NULL until the student's first finished run, then the
next number, never changed. It comes from `member_counter`, one row bumped
inside the run's transaction: a rolled-back run gives its number back, two
runs finishing together queue on the row, and the counter never goes down,
so a deleted account's number is retired, not reused. A sequence would leave
a gap at every rollback.

`claim_member_no` is the app's door, called when a run finishes: only the
student in scope, only once. The app role has no write on either column:
its UPDATE grant names columns, and its table-wide INSERT is met by a trigger
that blanks `member_no` on every new row, so a number set at insert never lands.

Revision ID: 0080
Revises: 0079
"""
from alembic import op

revision = "0080"
down_revision = "0079"

SQL = """
CREATE TABLE member_counter (one boolean PRIMARY KEY DEFAULT true CHECK (one), n integer NOT NULL);
INSERT INTO member_counter (n) VALUES (0);
-- 0001's default privileges hand every new table to studybuddy_app; this one is the door's alone.
REVOKE ALL ON member_counter FROM public, studybuddy_app;
ALTER TABLE students ADD COLUMN member_no integer UNIQUE;

CREATE FUNCTION claim_member_no() RETURNS integer AS $$
DECLARE me uuid := nullif(current_setting('studybuddy.student_id', true), '')::uuid;
        mine integer;
BEGIN
    IF me IS NULL THEN
        RETURN NULL;
    END IF;
    SELECT member_no INTO mine FROM public.students WHERE id = me FOR UPDATE;
    IF NOT FOUND OR mine IS NOT NULL THEN
        RETURN mine;
    END IF;
    UPDATE public.member_counter SET n = n + 1 RETURNING n INTO mine;
    UPDATE public.students SET member_no = mine WHERE id = me;
    RETURN mine;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION claim_member_no() FROM public;
GRANT EXECUTE ON FUNCTION claim_member_no() TO studybuddy_app;

-- studybuddy_app keeps 0001's table-wide INSERT on students, and a column cannot be
-- taken out of it, so a new row's number is blanked here: only the door numbers.
CREATE FUNCTION students_join_unnumbered() RETURNS trigger AS $$
BEGIN
    NEW.member_no := NULL;
    RETURN NEW;
END $$ LANGUAGE plpgsql;
CREATE TRIGGER students_join_unnumbered BEFORE INSERT ON students
    FOR EACH ROW EXECUTE FUNCTION students_join_unnumbered();
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TRIGGER students_join_unnumbered ON students; DROP FUNCTION students_join_unnumbered(); "
               "DROP FUNCTION claim_member_no(); ALTER TABLE students DROP COLUMN member_no; "
               "DROP TABLE member_counter")
