"""The student's own agent reads the syllabus (decision 2026-10-02).

Two things. `work_items.kind` takes one kind more, `syllabus`: a course's
syllabus text for the agent to read. And a student's own reading gets a
table of its own, `student_readings`, private like every table that names a
student: `course_extracts` is pooled and carries no student, and the schema
tests hold it to that. `enrolments.extract_id` (0075) now points there, and
lets go when the reading is deleted, so an account's deletion takes its
readings with it. A student may have several readings of one course: the
earlier ones stay, and each names the one it took over from (`replaced`),
which is what lets one be put back.

Nothing set `enrolments.extract_id` under 0075, so repointing it loses
nothing; it is cleared first all the same.

Revision ID: 0076
Revises: 0075
"""
from alembic import op

revision = "0076"
down_revision = "0075"

KINDS = ("'notes', 'homework', 'mock_exam', 'review', 'resume_critique', 'tailored_resume', 'application_answers', "
         "'resume_rewrite', 'job_fit'")

UP = f"""
ALTER TABLE work_items DROP CONSTRAINT work_items_kind_check;
ALTER TABLE work_items ADD CONSTRAINT work_items_kind_check CHECK (kind IN ({KINDS}, 'syllabus'));

CREATE TABLE student_readings (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id   uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    course_id    uuid NOT NULL REFERENCES courses(id),
    material_id  uuid REFERENCES course_materials(id),
    content_hash text NOT NULL,
    payload      jsonb NOT NULL,          -- a validated SyllabusExtract
    flags        jsonb NOT NULL DEFAULT '[]'::jsonb,
    extracted_by text NOT NULL,
    -- the reading this one took over from; null when that was the section's. What putting one back goes to.
    replaced     uuid REFERENCES student_readings(id) ON DELETE SET NULL,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX student_readings_by_course ON student_readings (student_id, course_id, created_at);
SELECT private_table('student_readings');

UPDATE enrolments SET extract_id = NULL;
ALTER TABLE enrolments DROP CONSTRAINT enrolments_extract_id_fkey;
ALTER TABLE enrolments ADD CONSTRAINT enrolments_extract_id_fkey
    FOREIGN KEY (extract_id) REFERENCES student_readings(id) ON DELETE SET NULL;
"""

DOWN = f"""
UPDATE enrolments SET extract_id = NULL;
ALTER TABLE enrolments DROP CONSTRAINT enrolments_extract_id_fkey;
ALTER TABLE enrolments ADD CONSTRAINT enrolments_extract_id_fkey
    FOREIGN KEY (extract_id) REFERENCES course_extracts(id);
DROP TABLE student_readings;
DELETE FROM work_items WHERE kind = 'syllabus';
ALTER TABLE work_items DROP CONSTRAINT work_items_kind_check;
ALTER TABLE work_items ADD CONSTRAINT work_items_kind_check CHECK (kind IN ({KINDS}));
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
