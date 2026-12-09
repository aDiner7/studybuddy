"""Inputs for the GPA card (decisions 2026-09-05 and 2026-09-06): the
university's points table and default bands, pooled; each course's Canvas
grading standard, pooled per course; credits ride on the timetable the
registrar tool submits.

Revision ID: 0014
Revises: 0013
"""
from alembic import op

revision = "0014"
down_revision = "0013"

SQL = """
ALTER TABLE universities ADD COLUMN grade_points jsonb NOT NULL DEFAULT '{}'::jsonb,
                         ADD COLUMN default_scale jsonb NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE courses ADD COLUMN grading_scale jsonb;    -- [[letter, floor], ...] highest first

-- Yeshiva University Undergraduate Catalog, 'Academic Average': no A+; F and G carry 0.
UPDATE universities SET
  grade_points = '{"A": 4.0, "A-": 3.667, "B+": 3.333, "B": 3.0, "B-": 2.667, "C+": 2.333,
                   "C": 2.0, "C-": 1.667, "D+": 1.333, "D": 1.0, "D-": 0.667, "F": 0.0}'::jsonb,
  default_scale = '[["A", 93], ["A-", 90], ["B+", 87], ["B", 83], ["B-", 80], ["C+", 77],
                    ["C", 73], ["C-", 70], ["D+", 67], ["D", 63], ["D-", 60], ["F", 0]]'::jsonb
WHERE slug = 'yu';
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("ALTER TABLE courses DROP COLUMN grading_scale; "
               "ALTER TABLE universities DROP COLUMN grade_points, DROP COLUMN default_scale")
