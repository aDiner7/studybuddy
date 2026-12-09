"""Account export and deletion, from Settings (decision 2026-09-07,
retention): the student gets everything private as one zip, and deletion
revokes every grant, destroys the Canvas token at Canvas where the API
allows, then removes the student row, which cascades to every private
table. Pooled course rows are untouched.

The export is one JSON file per private table the student may read,
plus each submission's text as its own file. Tables that hold secrets
or their hashes are not exported: a secret is revoked, never handed back.
"""
from __future__ import annotations

import io
import json
import logging
import re
import uuid
import zipfile
from datetime import date, datetime
from typing import Any, Callable

import requests
from sqlalchemy import Engine, text

from studybuddy_server import careers_contacts, documents, feed, google_mirror, helper, oauth
from studybuddy_server.crypto import CryptoError, MasterKeys, decrypt, token_context
from studybuddy_server.db import student_scope

# Every private table except the ones holding secrets (student_secrets,
# sessions, connector_tokens, helper_tokens, oauth_codes, oauth_pregrants, revoked_families,
# feeds). test_account checks this list against the schema.
EXPORTED = ("students", "enrolments", "preferences", "student_facts", "student_emphasis",
            "work_items", "submissions", "submission_files", "course_docs", "cards",
            "recordings", "mail_reports", "canvas_snapshots", "jobs", "runs",
            "payments", "referrals", "stripe_customers", "milestones", "client_errors", "feedback",
            "agent_calls", "agent_mail", "drive_folders", "messages", "inbox_done", "uploads", "job_leads", "resumes",
            "student_readings", "ask_turns", "follow_status", "shared_notes", "emails_sent", "connections", "connection_imports",
            "people", "outreach", "job_outcomes", "warm_pairs", "broker_asks", "app_followups", "expedites", "interview_emails", "extension_files", "reacher_students", "company_notes", "person_facts", "people_searches", "funded_companies", "check_ins",
            "onboarding_events", "email_actions", "student_memory", "events", "form_code_claims", "client_scopes",
            "graded_work", "missing_watch", "missing_alerts", "missing_digests")
SECRET_TABLES = frozenset({"student_secrets", "sessions", "connector_tokens", "helper_tokens",
                           "oauth_codes", "revoked_families", "feeds", "diagram_cache",
                           "canvas_click_used", "companion_use", "companion_links", "companion_runs",
                           "oauth_pregrants"})


log = logging.getLogger(__name__)


def _json(v: Any) -> Any:
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, (bytes, memoryview)):
        return None                       # an encrypted blob is never exported
    return str(v)


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", s).strip("-")[:80] or "item"


def export_zip(engine: Engine, sid: uuid.UUID) -> bytes:
    """Everything private, as a zip: tables/<name>.json and one file per
    submission under work/<item title>/<kind>-v<n>.<ext>."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z, student_scope(engine, sid) as c:
        for table in EXPORTED:
            rows = [dict(r) for r in c.execute(text(f"SELECT * FROM {table}")).mappings()]
            z.writestr(f"tables/{table}.json", json.dumps(rows, default=_json, indent=1))
        subs = c.execute(text(
            "SELECT s.kind, s.version, s.content, w.title, w.id AS item FROM submissions s "
            "JOIN work_items w ON w.id = s.item_id ORDER BY w.title, s.kind, s.version")).mappings()
        for r in subs:
            ext = "tex" if documents.is_tex(dict(r)) else {"tex": "tex", "source": "txt", "mock_exam": "md"}.get(r["kind"], "md")
            folder = f"{_slug(r['title'])}-{r['item']}"       # two items may share a title
            if r["kind"] == "project":                        # each of its files, where the student's zip puts it
                try:
                    for f in documents.project_files(r["content"]):
                        z.writestr(f"work/{folder}/project-v{r['version']}/{f['path']}", f["content"])
                    continue
                except documents.DocumentError:
                    pass                                      # unreadable: kept as the text it is
            z.writestr(f"work/{folder}/{r['kind']}-v{r['version']}.{ext}", r["content"])
    return buf.getvalue()


def _canvas_token(engine: Engine, keys: MasterKeys, sid: uuid.UUID) -> tuple[str, str] | None:
    with student_scope(engine, sid) as c:
        row = c.execute(text(
            "SELECT sec.canvas_token, u.canvas_origin FROM student_secrets sec "
            "JOIN students s ON s.id = sec.student_id JOIN universities u ON u.id = s.university_id "
            "WHERE sec.student_id = :s"), {"s": sid}).first()
    if row is None or row.canvas_token is None:
        return None
    try:
        return decrypt(row.canvas_token, keys, token_context(sid)).decode(), row.canvas_origin
    except CryptoError:
        return None                       # a blob no key opens cannot be revoked, only deleted


def destroy_canvas_token(token: str, origin: str, delete: Callable = requests.delete) -> bool:
    """DELETE /api/v1/users/self/tokens/:id, where :id may be the token
    hint, the part of a Canvas token before the tilde. Best effort: a
    failure is not a reason to keep the account."""
    hint = token.split("~", 1)[0]
    if not hint or "~" not in token:
        return False
    try:
        resp = delete(f"{origin.rstrip('/')}/api/v1/users/self/tokens/{hint}",
                      headers={"Authorization": f"Bearer {token}"}, timeout=20)
        return 200 <= resp.status_code < 300
    except Exception:                                 # noqa: BLE001 - the row goes regardless
        return False


def revoke_retired(engine: Engine, keys: MasterKeys, sid: uuid.UUID, blob: bytes,
                   delete: Callable = requests.delete) -> bool:
    """Ask Canvas to delete a token the extension just retired (decision 2026-11-27, Codex pass 8): StudyBuddy's copy is
    already gone, so this is the one chance to cancel it. Best effort, as account deletion is; a refusal is logged.
    The address is the school's stored Canvas, never the one a listing named (Codex pass 9)."""
    with student_scope(engine, sid) as c:
        origin = c.execute(text("SELECT u.canvas_origin FROM students s JOIN universities u ON u.id = s.university_id "
                                "WHERE s.id = :s"), {"s": sid}).scalar()
    try:
        token = decrypt(blob, keys, token_context(sid)).decode()
    except CryptoError:
        token = None
    done = bool(token and origin) and destroy_canvas_token(token, origin, delete=delete)
    if not done:
        log.warning("retired Canvas token for %s not cancelled at Canvas", sid)
    return done


def delete_account(engine: Engine, keys: MasterKeys, sid: uuid.UUID, *,
                   google_revoke: Callable | None = None,
                   canvas_delete: Callable = requests.delete) -> dict:
    """Revoke, destroy, then delete. Every external step is best effort
    and reported truthfully: `canvas` and `google` say whether the other
    side confirmed the revocation, so the page after deletion can tell the
    student what to revoke by hand. The row goes regardless."""
    done = {"canvas": False, "google": False, "connector": 0, "helper": 0}
    canvas = _canvas_token(engine, keys, sid)
    if canvas:
        done["canvas"] = destroy_canvas_token(canvas[0], canvas[1], delete=canvas_delete)
    try:
        done["google"] = google_mirror.disconnect(engine, keys, sid,
                                                  **({"post": google_revoke} if google_revoke else {}))
    except CryptoError:
        done["google"] = False
    done["connector"] = oauth.revoke_all(engine, sid)
    done["helper"] = helper.revoke_all(engine, sid)
    with student_scope(engine, sid) as c:
        # The connections' lock first (Codex, 2026-10-10): the cascade reaches their imports, and an import
        # restarting at the same moment would otherwise deadlock with it.
        careers_contacts.lock(c, sid)
        gone = c.execute(text("SELECT delete_account(:s)"), {"s": sid}).scalar_one()
    done["deleted"] = gone == 1
    return done
