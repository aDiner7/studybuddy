"""The connector (hosted-behavior §5): OAuth clients, codes and tokens,
the work queue, submissions, and the onboarding facts the two onboarding
tools write. Clients are pooled (a registration is not a student);
everything else is private. Two doors resolve a bearer token and an
authorization code before a scope exists.

Revision ID: 0012
Revises: 0011
"""
from alembic import op

revision = "0012"
down_revision = "0011"

SQL = """
CREATE TABLE oauth_clients (
    client_id     text PRIMARY KEY,
    client_name   text,
    redirect_uris jsonb NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE oauth_codes (
    code_hash      text PRIMARY KEY,
    student_id     uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    client_id      text NOT NULL REFERENCES oauth_clients(client_id),
    redirect_uri   text NOT NULL,
    code_challenge text NOT NULL,
    expires_at     timestamptz NOT NULL,
    used           boolean NOT NULL DEFAULT false
);
SELECT private_table('oauth_codes');

CREATE TABLE connector_tokens (
    token_hash text PRIMARY KEY,
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    client_id  text NOT NULL REFERENCES oauth_clients(client_id),
    kind       text NOT NULL CHECK (kind IN ('access', 'refresh')),
    family     uuid NOT NULL,          -- one grant; revoking one revokes all
    expires_at timestamptz NOT NULL,
    revoked    boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_used  timestamptz
);
CREATE INDEX connector_tokens_student ON connector_tokens (student_id, family);
SELECT private_table('connector_tokens');

CREATE TABLE work_items (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id    uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    kind          text NOT NULL CHECK (kind IN ('notes', 'homework', 'mock_exam', 'review')),
    course_id     uuid REFERENCES courses(id),
    source_hash   text NOT NULL,       -- idempotency: the same material stages once
    title         text NOT NULL,
    brief         jsonb NOT NULL,      -- what get_item returns
    status        text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'claimed', 'done')),
    claimed_until timestamptz,
    created_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (student_id, kind, source_hash)
);
SELECT private_table('work_items');

CREATE TABLE submissions (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id   uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    item_id      uuid NOT NULL REFERENCES work_items(id) ON DELETE CASCADE,
    kind         text NOT NULL,        -- notes|doc|tex|source|mock_exam
    version      integer NOT NULL,
    content_hash text NOT NULL,
    content      text NOT NULL,
    meta         jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (student_id, item_id, content_hash)
);
SELECT private_table('submissions');

CREATE TABLE student_facts (
    student_id    uuid PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
    timetable     jsonb,
    prior_gpa     real,
    prior_credits real,
    updated_at    timestamptz NOT NULL DEFAULT now()
);
SELECT private_table('student_facts');

CREATE OR REPLACE FUNCTION connector_student(p_hash text) RETURNS uuid AS $$
    SELECT t.student_id FROM public.connector_tokens t JOIN public.students st ON st.id = t.student_id
    WHERE t.token_hash = p_hash AND t.kind = 'access' AND NOT t.revoked
      AND t.expires_at > now() AND st.state IN ('waitlist', 'active')
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION refresh_student(p_hash text) RETURNS uuid AS $$
    SELECT t.student_id FROM public.connector_tokens t JOIN public.students st ON st.id = t.student_id
    WHERE t.token_hash = p_hash AND t.kind = 'refresh' AND NOT t.revoked
      AND t.expires_at > now() AND st.state IN ('waitlist', 'active')
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION oauth_code_student(p_hash text) RETURNS uuid AS $$
    SELECT c.student_id FROM public.oauth_codes c
    WHERE c.code_hash = p_hash AND NOT c.used AND c.expires_at > now()
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

REVOKE ALL ON FUNCTION connector_student(text), refresh_student(text), oauth_code_student(text) FROM public;
GRANT EXECUTE ON FUNCTION connector_student(text), refresh_student(text), oauth_code_student(text) TO studybuddy_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute(
        "DROP FUNCTION connector_student(text), refresh_student(text), oauth_code_student(text); "
        "DROP TABLE student_facts, submissions, work_items, connector_tokens, oauth_codes, oauth_clients"
    )
