"""Preferences (hosted-behavior §3 step 9): the Settings card, one row per
student, defaults matching the local build. study_on_shabbat defaults to
false: this is a Yeshiva University student.

Revision ID: 0010
Revises: 0009
"""
from alembic import op

revision = "0010"
down_revision = "0009"

SQL = """
CREATE TABLE preferences (
    student_id             uuid PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
    study_on_shabbat       boolean NOT NULL DEFAULT false,
    study_window           text NOT NULL DEFAULT 'evening'
                           CHECK (study_window IN ('morning','afternoon','evening')),
    evening_start_hour     integer NOT NULL DEFAULT 20,
    latest_start_hour      integer NOT NULL DEFAULT 23,
    hours_per_weight_point real NOT NULL DEFAULT 0.15,
    theme                  text NOT NULL DEFAULT 'system' CHECK (theme IN ('system','light','dark')),
    text_size              integer NOT NULL DEFAULT 0,
    updated_at             timestamptz NOT NULL DEFAULT now()
);
SELECT private_table('preferences');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TABLE preferences")
