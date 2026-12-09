"""The first migration, written for the moat (PRD §10).

Pooled per course and university: universities, terms, courses,
course_materials, course_extracts. Private per student, under row-level
security: students' own row, enrolments, student_secrets, sessions,
canvas_snapshots. Every later private table must call private_table().

Revision ID: 0001
Revises: None
"""
from alembic import op

revision = "0001"
down_revision = None

POOLED = """
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE universities (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    slug          text NOT NULL UNIQUE,
    name          text NOT NULL,
    canvas_origin text NOT NULL UNIQUE,
    timezone      text NOT NULL
);

CREATE TABLE terms (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    university_id uuid NOT NULL REFERENCES universities(id),
    name          text NOT NULL,
    starts_on     date,
    ends_on       date,
    UNIQUE (university_id, name)
);

CREATE TABLE courses (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    university_id    uuid NOT NULL REFERENCES universities(id),
    term_id          uuid REFERENCES terms(id),
    canvas_course_id bigint NOT NULL,
    code             text,
    name             text NOT NULL,
    UNIQUE (university_id, canvas_course_id)
);

CREATE TABLE course_materials (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    course_id      uuid NOT NULL REFERENCES courses(id),
    canvas_file_id bigint,
    filename       text NOT NULL,
    kind           text NOT NULL,          -- syllabus|slides|reading|page|transcript
    content_hash   text NOT NULL,
    canvas_updated_at timestamptz,
    UNIQUE (course_id, canvas_file_id, content_hash)
);

CREATE TABLE course_extracts (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    course_id    uuid NOT NULL REFERENCES courses(id),
    material_id  uuid REFERENCES course_materials(id),
    content_hash text NOT NULL,
    payload      jsonb NOT NULL,          -- a validated SyllabusExtract
    extracted_by text NOT NULL,           -- model id
    created_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (course_id, content_hash)
);
"""

PRIVATE = """
CREATE TABLE students (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id    uuid GENERATED ALWAYS AS (id) STORED,
    google_sub    text NOT NULL UNIQUE,
    email         text NOT NULL,
    name          text,
    university_id uuid REFERENCES universities(id),
    state         text NOT NULL DEFAULT 'waitlist'
                  CHECK (state IN ('waitlist','active','expired','deleted')),
    expires_on    date,
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE enrolments (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    course_id  uuid NOT NULL REFERENCES courses(id),
    dropped    boolean NOT NULL DEFAULT false,
    UNIQUE (student_id, course_id)
);

CREATE TABLE student_secrets (
    student_id         uuid PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
    canvas_token       bytea,                 -- crypto.encrypt() blob
    canvas_user_id     bigint,
    canvas_expires_on  date,
    google_refresh     bytea,                 -- crypto.encrypt() blob
    updated_at         timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE sessions (
    token_hash text PRIMARY KEY,
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE canvas_snapshots (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    endpoint   text NOT NULL,
    canvas_id  bigint NOT NULL,
    updated_at timestamptz,
    payload    jsonb NOT NULL,
    fetched_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (student_id, endpoint, canvas_id)
);
"""

ROLES = """
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'studybuddy_app') THEN
        CREATE ROLE studybuddy_app NOLOGIN;
    END IF;
END $$;
GRANT USAGE ON SCHEMA public TO studybuddy_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO studybuddy_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO studybuddy_app;

-- The scoped student, or NULL. A pooled connection that once ran SET LOCAL
-- reports the setting as '' rather than missing, so '' is NULL too.
CREATE OR REPLACE FUNCTION studybuddy_student() RETURNS uuid AS $$
    SELECT nullif(current_setting('studybuddy.student_id', true), '')::uuid
$$ LANGUAGE sql STABLE;

-- Every private table is locked the same way. Called per table, and
-- tests/server/test_schema.py fails if a table with a student_id column
-- was not passed through it.
CREATE OR REPLACE FUNCTION private_table(tbl regclass) RETURNS void AS $$
BEGIN
    EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', tbl);
    EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', tbl);
    EXECUTE format(
        'CREATE POLICY own_rows ON %s FOR ALL TO studybuddy_app '
        'USING (student_id = studybuddy_student()) WITH CHECK (student_id = studybuddy_student())',
        tbl);
    -- FORCE applies to the owner too. The owner is the migration role and
    -- the SECURITY DEFINER doors run as it, so it keeps full access; a
    -- superuser owner would have bypassed this silently, which is why the
    -- tests migrate as an ordinary role.
    EXECUTE format(
        'CREATE POLICY owner_all ON %s FOR ALL TO %I USING (true) WITH CHECK (true)',
        tbl, current_user);
END $$ LANGUAGE plpgsql;

SELECT private_table('students');
SELECT private_table('enrolments');
SELECT private_table('student_secrets');
SELECT private_table('sessions');
SELECT private_table('canvas_snapshots');
"""


def upgrade() -> None:
    for block in (POOLED, PRIVATE, ROLES):
        op.execute(block)


def downgrade() -> None:
    op.execute(
        "DROP TABLE canvas_snapshots, sessions, student_secrets, enrolments, "
        "students, course_extracts, course_materials, courses, terms, universities; "
        "DROP FUNCTION private_table(regclass); DROP FUNCTION studybuddy_student();"
    )
