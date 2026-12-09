"""What a connected agent may do, enforced here (harness item 4,
~/workspace/studybuddy-harness/PERMISSIONS.md, spec 2026-11-04).

Until now StudyBuddy's guardrails were prompt rules: the instructions and the
tool descriptions told the agent to stop before Submit and never touch
Canvas, and that held only while the agent obeyed. Scopes move the line
into the server. Each (student, client) pair — a student and one of their
agents, Claude, ChatGPT, Codex — holds a set of scopes on its grant, and
the MCP layer refuses a call whose scope the pair does not hold, whoever
asked for it. The refusal is a structured error, `scope_denied: <scope>`,
never a silent no-op.

Defaults deny: a pair with nothing recorded holds `read` (and `events`,
which travels with it). Widening is the student's act — a choice on the
consent page when the agent connects, or the toggles in Settings after —
never something a driver can request mid-run. Grants made before scopes
existed were backfilled with the full set by migration 0163, so a
connected agent kept working the day this shipped; the default binds
every grant made since.

The scope lives in `client_scopes`, keyed (student_id, client_id): the
client_id a client registered with at /oauth/register. Token families
rotate under it untouched, a reconnect re-consents and overwrites it,
and revoking one client's tokens never disturbs another's scopes.
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Engine, text

from studybuddy_server.db import student_scope

ALL = ("read", "draft", "careers", "careers.fill", "screen", "events", "admin")

# For the student, in Settings: what each scope is called and what it lets
# an agent do, in their words rather than the map's.
LABELS = {
    "read": ("Read", "see your courses, calendar, grades and the work staged for it"),
    "draft": ("Write drafts", "file notes, quizzes and homework drafts to your account, claim work and report its runs"),
    "careers": ("Careers", "read your job search and stage leads, fits, resume edits and application packs"),
    "careers.fill": ("Fill forms", "relay a button press inside StudyBuddy's own Careers pages"),
    "screen": ("Screen", "drive the StudyBuddy app on your Mac — your Allow tap is still asked on every run"),
    "events": ("Events", "read the feed of what changed, as it changes"),
    "admin": ("Small actions", "the studybuddy_write door: hide or show a class, report a bug, answer a page button"),
}

# A pair with no recorded consent, or a request that asked for read: it can look, not write.
DEFAULT = frozenset({"read", "events"})
FULL = frozenset(ALL)

# The authorize request's grant: full unless it asks for read (decision 2026-11-19: the page offers no choice).
CONSENT = {"read": DEFAULT, "full": FULL}

# Every tool StudyBuddy serves, and the one scope that gates it (the spec's map,
# live tools/list 2026-11-04). A tool missing here is ungated, so a new
# tool is a deliberate addition to this map, never an accident. The Careers
# connector's own tools (careers_mcp.TOOLS) are gated by `careers` as a
# family: that connector is the Careers surface, and its reads are Careers
# reads. report_apps, get_events and the screen_* tools are served on
# master but not in every checkout; they are mapped here so the map is
# complete wherever they land.
TOOL_SCOPES: dict[str, str] = {
    # read
    "whoami": "read", "list_work": "read", "get_courses": "read",
    "get_calendar": "read", "get_grades": "read", "get_today": "read",
    "notes_brief": "read", "get_cards": "read", "studybuddy_read": "read",
    # message_studybuddy landed on master (train 34) after this map was drawn.
    # It is the agent's side of the owner mail: whoami (read) hands the
    # mail to every connection on every run, and master's design answers
    # it from any connected agent, so it rides with read — gating it
    # behind an opt-in scope would silently strand Ari's messages for a
    # default-grant driver. It touches no student data and stages no work.
    "message_studybuddy": "read",
    # draft: get_item claims the item for six hours, so it mutates and is
    # not a read; grade_card writes the student's grade back, so it is not
    # a read either — a read-only driver can show cards but not grade them.
    "get_item": "draft", "submit_notes": "draft", "submit_draft": "draft",
    "submit_mock_exam": "draft", "submit_timetable": "draft",
    "submit_prior_gpa": "draft", "submit_mail_report": "draft",
    "submit_handed_notes": "draft", "grade_card": "draft",
    "report_run": "draft",
    # careers
    "submit_job_leads": "careers", "submit_resume_edits": "careers",
    "submit_job_fit": "careers", "submit_posting": "careers",
    "get_application": "careers", "report_fill": "careers",
    "report_apps": "careers",
    "careers_whoami": "careers", "careers_setup": "careers",
    "careers_read": "careers", "careers_mark": "careers",
    "careers_interview_email": "careers", "careers_asked": "careers",
    "careers_form_answer": "careers", "careers_knockout_override": "careers",
    "careers_followed_up": "careers",
    "careers_expedited": "careers", "careers_skip": "careers",
    "careers_sort": "careers", "careers_forget_people": "careers",
    "careers_forget_connections": "careers", "careers_check_file": "careers",
    "submit_company_research": "careers", "submit_connections": "careers",
    "submit_outreach": "careers", "submit_people": "careers",
    "submit_voice": "careers",
    # Added on master after the Oct 21 snapshot: the Careers connector's own
    # later tools are careers as a family, as are the form-code claim and the
    # Muse-gated test page (integration, 2026-11-04).
    "careers_accounts": "careers", "careers_remember": "careers",
    "careers_searched": "careers", "submit_funded": "careers", "careers_form_code": "careers",
    "show_test_page": "careers",
    # careers.fill: submit_form relays a button press inside StudyBuddy's own
    # pages — it acts rather than stages, so it is a scope of its own.
    "submit_form": "careers.fill",
    # events (the sibling get_events build): the feed and its webhooks.
    "get_events": "events",
    # admin: the write door entire — hide/show course, report_bug, form.
    "studybuddy_write": "admin",
}


def scope_for(name: Any) -> str | None:
    """The scope a tool call needs, or None for a name StudyBuddy does not gate
    (an unknown tool is refused by the dispatcher itself)."""
    return TOOL_SCOPES.get(name) if isinstance(name, str) else None


def scope_for_logged(name: Any, door_writes: dict, door_reads: dict) -> str | None:
    """The scope the call log keeps for a logged name (calls.py): a tool's
    own scope, a studybuddy_write `what` under admin, a studybuddy_read `what` under
    read. The door tables are the caller's (tools'), passed in so this
    module imports nothing of tools."""
    if isinstance(name, str):
        if name in TOOL_SCOPES:
            return TOOL_SCOPES[name]
        if name in door_writes:
            return "admin"
        if name in door_reads:
            return "read"
    return None


def _stored(c, student_id: uuid.UUID, client_id: str) -> frozenset[str] | None:
    """The recorded scopes for the pair, or None when nothing is recorded."""
    row = c.execute(text("SELECT scopes FROM client_scopes WHERE student_id = :s AND client_id = :c"),
                    {"s": student_id, "c": client_id}).scalar()
    return frozenset(row) if row is not None else None


def effective(engine: Engine, student_id: uuid.UUID, client_id: str) -> frozenset[str]:
    """What a (student, client) pair holds: its record, or the default."""
    with student_scope(engine, student_id) as c:
        return _stored(c, student_id, client_id) or DEFAULT


def held_scopes(engine: Engine, student_id: uuid.UUID, client: dict | None) -> frozenset[str] | None:
    """The scopes behind a bearer, as the dispatchers see them. None when
    the caller is not an OAuth client at all — the site's own calls and
    the page's, which carry no client id, are not a driver's and are not
    gated. oauth.bearer_client rides the recorded scopes on the client
    dict (the `scopes` key, None when nothing is recorded), so the common
    path reads no table; a dict without the key is looked up here."""
    client_id = (client or {}).get("id")
    if not client_id:
        return None
    if "scopes" in (client or {}):
        raw = client["scopes"]
        return frozenset(raw) if raw is not None else DEFAULT
    return effective(engine, student_id, str(client_id))


def denied_scope(engine: Engine, student_id: uuid.UUID, name: str,
                 client: dict | None) -> str | None:
    """The scope a call is missing, or None when it may run. The check the
    MCP layer makes before the tool runs (PERMISSIONS.md rule 1). A name
    the map does not hold is refused for a driver whatever it holds, so a
    path that forgets to map a name fails closed; the site's and the
    page's own calls (no client id) are not gated, as before."""
    needed = scope_for(name)
    held = held_scopes(engine, student_id, client)
    if held is None:
        return None
    if needed is None:
        return "unmapped"
    return None if needed in held else needed


def record_consent(c, student_id: uuid.UUID, client_id: str, access: str) -> None:
    """The consent page's choice, on the caller's connection: it is part of
    issuing the code, so the grant and its scopes land together. A
    reconnect overwrites — consent is the student's latest word."""
    scopes = CONSENT.get(access, DEFAULT)
    c.execute(text(
        "INSERT INTO client_scopes (student_id, client_id, scopes) VALUES (:s, :c, :sc) "
        "ON CONFLICT (student_id, client_id) DO UPDATE SET scopes = EXCLUDED.scopes, updated_at = now()"),
        {"s": student_id, "c": client_id, "sc": sorted(scopes)})


def set_scopes(engine: Engine, student_id: uuid.UUID, client_id: str, scopes) -> frozenset[str]:
    """The Settings act: replace a pair's scopes with exactly these. Only
    names in ALL are kept, so a form can never invent one. Returns what
    was stored."""
    keep = frozenset(s for s in scopes if s in ALL)
    with student_scope(engine, student_id) as c:
        c.execute(text(
            "INSERT INTO client_scopes (student_id, client_id, scopes) VALUES (:s, :c, :sc) "
            "ON CONFLICT (student_id, client_id) DO UPDATE SET scopes = EXCLUDED.scopes, updated_at = now()"),
            {"s": student_id, "c": client_id, "sc": sorted(keep)})
    return keep
