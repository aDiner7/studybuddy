"""The student's own accounts their agent uses, one list for every page that shows them (decision 2026-11-03, one
Connections tab): Today's tab and Careers' Connectors tab draw their rows from here, so the two cannot say different
things about one account.

StudyBuddy holds no key to any of them and cannot see a chat app's connections (decisions 2026-09-12, 2026-10-10): a row
says only what the agent last reported, with report_apps (Gmail, Calendar, Drive) or careers_accounts (Gmail,
Happenstance, Apollo, Cosign), and in which app.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from html import escape as esc
from typing import Any

CONNECTORS = "https://claude.ai/customize/connectors"
GOOGLE_NOTE = "Connect it with your school Google account."
# key, name, what it is for, what the row must say, and the custom connector's address for Claude's prefilled add
# dialog (None: a directory connector, added from Claude's connectors page). The Careers wording is careers_tabs'
# of 2026-10-26, moved here unchanged.
ACCOUNTS = (
    ("gmail", "Gmail", "Reads your school mail, so your agent knows what your classes sent you.",
     "Connect the Gmail your school mail reaches. A personal Gmail works once your school mail forwards to it.", None),
    ("calendar", "Google Calendar", "Keeps your calendar: your classes, deadlines and study time.", GOOGLE_NOTE, None),
    ("drive", "Google Drive", "Files the lectures you save to Drive as notes.", GOOGLE_NOTE, None),
    ("happenstance", "Happenstance", "Finds who you already know at a company, and who can introduce you.",
     "Each search spends your own Happenstance credits. Free to start.", "https://happenstance.ai/mcp"),
    ("apollo", "Apollo", "Finds a verified work email for the people in this week's messages, so fewer bounce.",
     "Apollo's terms say accounts are for business use, not a personal job search, so Apollo could close the account.",
     None),
    ("cosign", "Cosign", "Startup and tech jobs, and who is there, read only. For startup or tech searches.",
     "In Claude only. Approve read only. Cosign joins by invitation or application, so you may have to apply first.",
     "https://api.cosign.co/mcp"),
)
# Gmail for a student Careers is open to: the Careers tab's wording of 2026-10-26.
CAREERS_GMAIL = ("Reads your school mail, and your job alert emails and employers' answers, and writes your messages "
                 "as drafts there. Nothing is sent: you send.")
SCHOOL = ("gmail", "calendar", "drive")
CAREERS = ("gmail", "happenstance", "apollo", "cosign")
# A public profile address, nothing else: no query, no fragment, so the link can only name a profile. An escape is
# kept only for a byte of a non-ASCII letter (%80-%FF), so %2e%2e or %2f cannot climb out of /in/ (Codex, 2026-11-03).
LINKEDIN = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/in/((?:[A-Za-z0-9\-_]|%[89A-Fa-f][0-9A-Fa-f]){3,100})/?")


@dataclass(frozen=True)
class Row:
    key: str
    name: str
    use: str
    tone: str          # ready, check (the agent said it cannot) or new (never said)
    words: str         # the state, in a word or three
    stat: str          # who said it, and when
    note: str
    action: str        # HTML: how to connect it, empty once connected
    at: datetime | None = None   # the report the row reads, None before any


def app_in_use(prefs: dict) -> str:
    """The chat app the student uses, claude or chatgpt, as Today reads it (dashboard._agent)."""
    from studybuddy_server import agentpath
    agent = agentpath.app(prefs.get("agent")) if prefs.get("agent_path") else prefs.get("agent") or "claude"
    return agent if agent in ("claude", "chatgpt") else "claude"


def linkedin_url(raw: str) -> str | None:
    """The profile link as stored, https://www.linkedin.com/in/<name>; None for anything that is not one."""
    m = LINKEDIN.fullmatch(raw.strip())
    return f"https://www.linkedin.com/in/{m.group(1)}" if m else None


def _said(prefs: dict, key: str, app: str) -> tuple[bool, datetime, str] | None:
    """The latest report naming `key`: (has it, when, the app that said). report_apps counts only for the app in use
    (Codex, 2026-10-10: Claude's held after a switch to ChatGPT); careers_accounts is kept with its app and named."""
    seen = []
    if key in SCHOOL and prefs.get("chat_apps_at") and (prefs.get("chat_apps_app") or "claude") == app:
        seen.append((key in (prefs.get("chat_apps") or ()), prefs["chat_apps_at"], prefs.get("chat_apps_app") or "claude"))
    if key in CAREERS and prefs.get("careers_accounts_at"):
        seen.append((key in (prefs.get("careers_accounts") or ()), prefs["careers_accounts_at"],
                     prefs.get("careers_accounts_app") or "claude"))
    return max(seen, key=lambda s: s[1]) if seen else None


def connect(name: str, url: str | None, app: str) -> str:
    """Where the student connects one: Claude's dialog, prefilled for a custom connector; ChatGPT's Plugins."""
    if app == "chatgpt":
        return f"<p class=cact>In ChatGPT, open <b>Plugins</b> and connect {esc(name)}.</p>"
    from studybuddy_server import onboarding               # onboarding imports the dashboard's neighbours
    link = onboarding.claude_add_link(name, url) if url else CONNECTORS
    return (f"<p class=cact><a class=cgo href='{esc(link, quote=True)}' target=_blank rel='noopener noreferrer'>"
            f"Connect {esc(name)} in Claude</a></p>")


def rows(prefs: dict, keys: tuple[str, ...], app: str, tz: Any, careers: bool = False) -> list[Row]:
    """One row for each of `keys`, in ACCOUNTS order. `app` is the chat app in use, claude or chatgpt; `careers`, that
    Careers is open to the student, so Gmail says what Careers does with it too."""
    out = []
    for key, name, use, note, url in ACCOUNTS:
        if key not in keys:
            continue
        said = _said(prefs, key, app)
        at = said[1] if said else None
        if said is None:
            tone, words, stat = "new", "Not checked yet", "Your agent says whether it can use it at its next run."
        else:
            has, at, by = said
            where = "ChatGPT" if by == "chatgpt" else "Claude"
            tone, words = ("ready", "Connected") if has else ("check", "Not connected")
            stat = f"Your agent said on {at.astimezone(tz):%-d %b}, in {where}, that it {'can' if has else 'cannot'} use it."
        use = CAREERS_GMAIL if careers and key == "gmail" else use
        out.append(Row(key, name, use, tone, words, stat, note, "" if tone == "ready" else connect(name, url, app), at))
    return out
