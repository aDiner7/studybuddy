"""Course search for the student's agent (plan 2026-10-24, course-search read, S1).

studybuddy_read "search" finds a term in what StudyBuddy already holds for the
student's classes: the pooled Canvas material, the files their extension
read, what they uploaded, their lecture transcripts and StudyBuddy's notes. Each
table gets a GIN index on `studybuddy_tsv(text)`, and the query uses that same
expression so the planner can match it.

`studybuddy_tsv` never raises. A tsvector is limited to 1 MB of lexemes and
positions, which no cut by characters can promise to stay under (Codex,
2026-10-24). So it indexes the first 200 000 characters, falls back to the
first 20 000 when that is still too large, and to an empty vector after
that. Its COST tells the planner that parsing a text is dear, so it takes the
GIN index over re-parsing every row of a class. An insert must never fail
because of a search index: the night's ingest writes these tables.

The indexes are built CONCURRENTLY, outside the migration's transaction, so
no table is locked against writes while they build (stored generated
columns would rewrite each table under an exclusive lock). An index left
INVALID by a failed concurrent build is dropped first, so a rerun rebuilds it.

Revision ID: 0147
Revises: 0146
"""
from alembic import op

revision = "0147"
down_revision = "0146"

# (index, table, column): every source the search reads.
INDEXES = (
    ("course_materials_tsv", "course_materials", "text"),
    ("extension_files_tsv", "extension_files", "text"),
    ("uploads_tsv", "uploads", "text"),
    ("recordings_tsv", "recordings", "text"),
    ("submissions_tsv", "submissions", "content"),
)

FUNCTION = """
CREATE OR REPLACE FUNCTION studybuddy_tsv(t text) RETURNS tsvector AS $$
BEGIN
    RETURN to_tsvector('english'::regconfig, left(coalesce(t, ''), 200000));
EXCEPTION WHEN program_limit_exceeded THEN
    BEGIN
        RETURN to_tsvector('english'::regconfig, left(t, 20000));
    EXCEPTION WHEN program_limit_exceeded THEN
        RETURN ''::tsvector;
    END;
END
$$ LANGUAGE plpgsql IMMUTABLE PARALLEL SAFE COST 10000;
"""


def upgrade() -> None:
    op.execute(FUNCTION)
    with op.get_context().autocommit_block():
        for name, table, column in INDEXES:
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")
            op.execute(f"CREATE INDEX CONCURRENTLY {name} ON {table} USING gin (studybuddy_tsv({column}))")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        for name, _, _ in INDEXES:
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")
    op.execute("DROP FUNCTION IF EXISTS studybuddy_tsv(text)")
