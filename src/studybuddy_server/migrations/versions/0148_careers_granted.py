"""Careers is invite-only while it is in testing (decision 2026-10-24): `preferences.careers_granted`, off for every
account. The admins on STUDYBUDDY_ADMIN_EMAILS when this runs are given access; every other account with Careers on has it
switched off, its waiting Careers work parked as careers.switch parks it. An admin gives or takes access from the
account's page; the action log takes `careers_grant` and `careers_revoke`.

Revision ID: 0148
Revises: 0147
"""
import os

import sqlalchemy as sa
from alembic import op

revision = "0148"
down_revision = "0147"

# As they stand: a migration keeps the lists it was written with.
ACTIONS = "'comp', 'trial', 'end', 'signout', 'delete', 'message', 'broadcast', 'approve', 'path_on', 'path_off', 'followers'"
KINDS = ("'resume_critique', 'tailored_resume', 'application_answers', 'resume_rewrite', 'job_fit', 'find_posting', "
         "'interview_prep', 'offer_review'")
PARKED = "Careers is off"


def upgrade() -> None:
    op.execute("ALTER TABLE preferences ADD COLUMN careers_granted boolean NOT NULL DEFAULT false")
    admins = [e.strip().lower() for e in os.environ.get("STUDYBUDDY_ADMIN_EMAILS", "").split(",") if e.strip()]
    if admins:
        op.get_bind().execute(sa.text(
            "INSERT INTO preferences (student_id, careers_granted) SELECT id, true FROM students "
            "WHERE lower(email) = ANY(:e) ON CONFLICT (student_id) DO UPDATE SET careers_granted = true"), {"e": admins})
    op.get_bind().execute(sa.text(
        f"UPDATE work_items w SET status = 'needs_you', needs_you = :why, claimed_until = NULL FROM preferences p "
        f"WHERE p.student_id = w.student_id AND p.careers_on AND NOT p.careers_granted "
        f"AND w.kind IN ({KINDS}) AND w.status IN ('queued', 'claimed')"), {"why": PARKED})
    op.execute("UPDATE preferences SET careers_on = false WHERE careers_on AND NOT careers_granted")
    op.execute("ALTER TABLE admin_actions DROP CONSTRAINT admin_actions_action_check")
    op.execute(f"ALTER TABLE admin_actions ADD CONSTRAINT admin_actions_action_check "
               f"CHECK (action IN ({ACTIONS}, 'careers_grant', 'careers_revoke'))")


def downgrade() -> None:
    op.execute("DELETE FROM admin_actions WHERE action IN ('careers_grant', 'careers_revoke')")
    op.execute("ALTER TABLE admin_actions DROP CONSTRAINT admin_actions_action_check")
    op.execute(f"ALTER TABLE admin_actions ADD CONSTRAINT admin_actions_action_check CHECK (action IN ({ACTIONS}))")
    op.execute("ALTER TABLE preferences DROP COLUMN careers_granted")
