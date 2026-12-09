"""Every table in the app schema is locked by row-level security, or is on
a short allowlist of global/system tables with a stated reason (G6 data
safety).

`test_schema.py` proves that every table *with a `student_id` column* has
forced RLS and a correct policy. This file closes the other half of the
gap: a new table can ship with no `student_id` column at all and so slip
past that check while still holding data that should be isolated. Here
*every* base table must either carry forced RLS with a policy, or be named
in `ALLOWLIST` with a reason. A per-student table (one with a `student_id`
column) may never be allowlisted — that is the guard that stops a real
private table from hiding here instead of being locked.
"""
from sqlalchemy import Engine, text

# Global, pooled, billing-intake or door-only tables that hold no row a
# single student owns, so row-level security on `student_id` does not apply.
# Each needs a reason; the tests below refuse a stale or per-student entry.
ALLOWLIST: dict[str, str] = {
    "alembic_version": "Alembic's own migration pointer, not application data.",
    # The moat (migration 0001): pooled per course and university, read by every
    # classmate, owned by no student.
    "universities": "pooled: one row per university, shared across students.",
    "terms": "pooled: one row per term, shared across students.",
    "courses": "pooled: one row per course, shared across students.",
    "course_materials": "pooled: a course's files, shared across students.",
    "course_extracts": "pooled: cached LLM extraction per course, shared across students.",
    # Global registries and the worker's bookkeeping.
    "oauth_clients": "global OAuth client registry, shared across students.",
    "clock_marks": "the worker's once-a-day claim marks; holds no student data.",
    "member_counter": "a single-row global sequence; door-only (REVOKEd from studybuddy_app).",
    "companion_day": "one row a day counting Mac companion calls across StudyBuddy; door-only (REVOKEd from studybuddy_app).",
    # Billing intake keyed on a Stripe session, not yet tied to an account.
    "held_payments": "billing intake keyed on a Stripe session with no owner until claimed.",
    "consumed_sessions": "billing replay guard keyed on a Stripe session id; door-only.",
    "pending_reversals": "a refund or dispute seen before its payment, keyed on a Stripe invoice id; door-only (0170).",
    "refund_settlements": "how a refunded Stripe charge took a reward back, keyed on the charge id; door-only (0170).",
    "referral_activations": "each Canvas login counted once toward a referrer's free month; door-only (0173).",
    "friend_noted": "which friends have sent their one note to whoever invited them; door-only (0181).",
    "friend_news": "a friend's join or start not yet told to their referrer's agent; door-only, taken once (0178).",
    "student_identities": "every Canvas login and school email an account ever held; a counted friend's and a pinned "
                          "referrer's outlive the account so a friend counts once; door-only, no student_id (0177).",
    # Pooled careers/outreach data, shared across students.
    "board_postings": "pooled public job-board scrape, shared across students.",
    "paraphrase_jobs": "the landing page's rewriter queue: signed-out visitors' paragraphs, no student, deleted after an hour.",
    "paraphraser_beat": "one row: when the rewriter's machine last said it was alive. Holds no student data.",
    "job_boards": "pooled company-to-board map, shared across students.",
    "reacher_domains": "pooled per-domain deliverability cache, shared across students.",
    # Written and read only through SECURITY DEFINER doors; studybuddy_app has no grant.
    "admin_actions": "admin audit log; door-only (REVOKEd from studybuddy_app).",
    "follower_imports": "follower-list intake; door-only (REVOKEd from studybuddy_app).",
    # Migration bookkeeping.
    "_seed_0138_rows": "0138's list of university ids it seeded, so its downgrade removes only those; no student data.",
    "share_signups": "referral count behind the share doors; door-only (REVOKEd from studybuddy_app).",
}

_ALL_TABLES = """
SELECT c.relname,
       c.relrowsecurity AS rls,
       c.relforcerowsecurity AS forced,
       (SELECT count(*) FROM pg_policy p WHERE p.polrelid = c.oid) AS policies,
       EXISTS (SELECT 1 FROM pg_attribute a WHERE a.attrelid = c.oid
               AND a.attname = 'student_id' AND NOT a.attisdropped) AS has_student_id
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind = 'r'
"""


def _tables(engine: Engine) -> list:
    with engine.connect() as c:
        return c.execute(text(_ALL_TABLES)).all()


def test_every_table_has_forced_rls_or_is_allowlisted(owner_engine: Engine) -> None:
    rows = _tables(owner_engine)
    assert rows, "no tables found"
    offenders = [r.relname for r in rows
                 if r.relname not in ALLOWLIST
                 and not (r.rls and r.forced and r.policies >= 1)]
    assert offenders == [], (
        "tables with neither forced RLS+policy nor an allowlist entry: "
        f"{offenders}. Lock them with private_table() in a migration, or, if "
        "they are truly global/system, add them to ALLOWLIST with a reason.")


def test_no_per_student_table_is_allowlisted(owner_engine: Engine) -> None:
    """A table with a student_id column is per-student and must be locked, never
    allowlisted: this is what stops a real private table hiding on the list."""
    rows = _tables(owner_engine)
    smuggled = [r.relname for r in rows if r.has_student_id and r.relname in ALLOWLIST]
    assert smuggled == [], f"per-student tables must not be allowlisted: {smuggled}"


def test_allowlist_has_no_stale_entries(owner_engine: Engine) -> None:
    """Every allowlisted name is a real table that indeed lacks forced RLS, so
    the list cannot quietly cover a table that has since been locked or dropped."""
    rows = {r.relname: r for r in _tables(owner_engine)}
    for name in ALLOWLIST:
        assert name in rows, f"allowlisted table does not exist: {name}"
        r = rows[name]
        assert not (r.rls and r.forced and r.policies >= 1), (
            f"{name} now has forced RLS+policy; drop it from ALLOWLIST")


def test_every_allowlist_entry_states_a_reason() -> None:
    for name, reason in ALLOWLIST.items():
        assert reason and reason.strip(), f"allowlist entry {name} needs a reason"
