"""Read-only access to YU student mail.

YU student mail is Google Workspace, not Microsoft: the MX for mail.yu.edu is
aspmx.l.google.com, while staff on yu.edu are on Outlook. Signing into Outlook
with a student address fails with OwaUserHasNoMailboxAndNoLicenseAssigned.

This is a SECOND Google account (the student's mail.yu.edu address, set as
SCHOOL_EMAIL in .env), separate from the one the
calendar writes to (owner@example.com). One token cannot span two accounts,
so this module has its own token file and its own scope. That separation is
deliberate: the mail grant is read-only and cannot touch the calendar, and the
calendar grant cannot read mail.

Why the search is narrow: an automated job reading a personal inbox should be
constrained by construction, not by good intentions. course_mail_query() only
ever matches YU senders within a recent window.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import os
import re
from dataclasses import dataclass
from pathlib import Path

GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
DEFAULT_TOKEN_PATH = "./token-school.json"


def school_address() -> str:
    """The student's school Google account, from SCHOOL_EMAIL in .env.

    Read at call time, not import time, because .env is loaded by
    Settings.load() and this module is imported before that. Empty when unset:
    the sign-in then shows Google's account picker with no hint, and mail
    links open in whichever account the browser has first.
    """
    return os.getenv("SCHOOL_EMAIL", "").strip()

# Senders worth reading. Anything outside these domains is never fetched.
YU_DOMAINS = ("yu.edu", "mail.yu.edu")


def course_mail_query(days: int = 30) -> str:
    """Gmail query for course-relevant mail from YU senders in the last N days."""
    senders = " OR ".join(f"from:{d}" for d in YU_DOMAINS)
    return f"({senders}) newer_than:{days}d"


def mail_service(credentials_path: str, token_path: str = DEFAULT_TOKEN_PATH):
    """Authorised read-only Gmail client for the school account."""
    from .calendar_sync import google_service

    return google_service(
        credentials_path, token_path,
        scopes=GMAIL_SCOPES, api="gmail", version="v1",
        login_hint=school_address() or None,
    )


# Seen message ids only -- never subjects or bodies. A standing job that keeps a
# local copy of an inbox is a liability; it only needs to know what it has
# already reported.
SEEN_FILE = Path(__file__).resolve().parents[2] / "data" / "cache" / "mail-seen.json"

# Triage is keyword-based on purpose. This runs unattended with no API key, so it
# must be deterministic, offline and testable. Ordered: the first match wins, and
# an exam date beats a generic mention of an assignment.
CATEGORY_PATTERNS: list[tuple[str, str]] = [
    ("EXAM", r"\b(exam|midterm|final|test)\b"),
    # "room change", "room has changed" and "room will change" are all real
    # phrasings, so match on proximity rather than one fixed wording.
    # "room assignment" was a real miss: the first live run ignored
    # "Fall 2026 Schedules and Room Assignments", which is precisely the kind of
    # mail this watch exists to catch. Bare "schedule" is deliberately NOT a
    # trigger -- careers and events mail is full of it.
    ("SCHEDULE", r"\b(cancel\w*|reschedul\w*|relocat\w*|no class|moved to)\b"
                 r"|\broom\b[^.]{0,20}\b(chang|assign)"),
    ("DEADLINE", r"\b(extension|extended|postpon\w*|due date|deadline)\b"),
    ("ASSIGNMENT", r"\b(assignment|homework|problem set|pset|submission)\b"),
]


# Importance, taken FROM the pattern order rather than restated. The list is
# already ranked -- an exam date beats a generic mention of an assignment --
# and a second ranking beside it would drift the first time either was
# reordered. Unclassified mail sorts below everything with a category.
CATEGORY_RANK: dict[str | None, int] = {
    name: i for i, (name, _) in enumerate(CATEGORY_PATTERNS)
}
CATEGORY_RANK[None] = len(CATEGORY_PATTERNS)


def received_at(item) -> datetime:
    """When a message arrived, as a comparable aware datetime.

    Never raises and never returns None: an unreadable date sorts to the
    bottom rather than taking the panel down with it. A NAIVE date is read as
    UTC, because comparing naive against aware raises TypeError and one badly
    formed header should not be able to do that.

    This exists because the ordering used to compare the RAW RFC-2822 STRING.
    "Wed, 2 Sep 2026" against "Mon, 31 Aug 2026" is decided by W against M --
    the day of the WEEK ordered the inbox.
    """
    raw = item.get("received") if isinstance(item, dict) else getattr(item, "received", "")
    try:
        when = parsedate_to_datetime(raw or "")
    except (TypeError, ValueError):
        return datetime.min.replace(tzinfo=timezone.utc)
    if when is None:
        return datetime.min.replace(tzinfo=timezone.utc)
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def by_importance(items: list[dict]) -> list[dict]:
    """Most important first, newest first within a kind.

    Both halves of what Ari asked for, in that order: an exam date that
    arrived last week still outranks a room change from this morning, because
    it is the one with a deadline attached. Recency decides everything else.
    """
    return sorted(items,
                  key=lambda i: (CATEGORY_RANK.get(i.get("category"),
                                                   len(CATEGORY_PATTERNS)),
                                 -received_at(i).timestamp()))


@dataclass(frozen=True)
class MailItem:
    message_id: str
    sender: str
    subject: str
    received: str
    category: str | None = None


def classify(subject: str, snippet: str = "") -> str | None:
    """Which kind of course news this is, or None if it is not course news.

    Returning None is the common case and is the point: most YU mail is not
    about a class, and a watch that reports everything gets ignored.

    THE SUBJECT ONLY. `snippet` is accepted so callers need not change, and is
    deliberately not read: a subject is a summary the sender wrote, while a
    snippet is the first hundred characters of a body that may mention a room
    or a deadline in passing.

    Measured against the real inbox rather than assumed: of 25 messages,
    exactly TWO were classified only because of their snippet, and both were
    careers events -- "TONIGHT: Fall 2026 Tech Meet & Greet" and its
    follow-up. Zero real course mail came from the snippet.

    The cost was not cosmetic. A classified message keeps the full 14-day
    window where everything else is dropped after 3, so each false positive
    promoted itself above the registrar's mail for a fortnight. That is
    exactly the crowding this panel exists to prevent.
    """
    text = subject.lower()
    for category, pattern in CATEGORY_PATTERNS:
        if re.search(pattern, text):
            return category
    return None


def load_seen(path: Path = SEEN_FILE) -> set[str]:
    """Message ids already reported. Missing or corrupt file means 'none'."""
    try:
        return set(json.loads(path.read_text())["seen"])
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def save_seen(seen: set[str], path: Path = SEEN_FILE, keep: int = 2000) -> None:
    """Persist reported ids, newest kept, so the file cannot grow without bound."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"seen": sorted(seen)[-keep:]}, indent=2))


def new_items(items: list[MailItem], seen: set[str]) -> list[MailItem]:
    """Course-relevant items not yet reported, most recent first.

    Sorted on the PARSED date. This compared `i.received` -- the raw RFC-2822
    string -- so "Wed, 2 Sep 2026" was ordered against "Mon, 31 Aug 2026" by
    the letter W against M, and the day of the week decided what Ari saw
    first.
    """
    fresh = [i for i in items if i.category and i.message_id not in seen]
    return sorted(fresh, key=received_at, reverse=True)


def header(payload: dict, name: str) -> str:
    """One header value from a Gmail payload, '' when absent."""
    for entry in (payload or {}).get("headers", []):
        if entry.get("name", "").lower() == name.lower():
            return entry.get("value", "")
    return ""


def to_item(message: dict) -> MailItem:
    """A Gmail `messages.get` response, reduced to what the watch reports."""
    payload = message.get("payload", {})
    subject = header(payload, "Subject")
    snippet = message.get("snippet", "")
    return MailItem(
        message_id=message.get("id", ""),
        sender=header(payload, "From"),
        subject=subject,
        received=header(payload, "Date"),
        category=classify(subject, snippet),
    )


def fetch_recent(service, query: str, max_results: int = 25) -> list[MailItem]:
    """Metadata for recent matching mail. Bodies are never requested."""
    listed = service.users().messages().list(
        userId="me", q=query, maxResults=max_results,
    ).execute().get("messages", [])

    items = []
    for stub in listed:
        message = service.users().messages().get(
            userId="me", id=stub["id"], format="metadata",
            metadataHeaders=["Subject", "From", "Date"],
        ).execute()
        items.append(to_item(message))
    return items


DIGEST_FILE = Path(__file__).resolve().parents[2] / "data" / "cache" / "school-mail.json"


class MailCache:
    """Where the banked school-mail digest lives.

    The default is the student's cache. A test points `STUDYBUDDY_MAIL_DIGEST` at
    its own file: the personal cache is gitignored, and a clone has none.
    """

    @staticmethod
    def path() -> Path:
        raw = os.environ.get("STUDYBUDDY_MAIL_DIGEST", "").strip()
        return Path(raw) if raw else DIGEST_FILE


# How long each kind of message stays on the board. Course mail is the point
# of the panel and keeps the full fetch window; everything else is context
# that goes stale fast -- a careers newsletter from last week is not something
# Ari will act on, and twenty of them bury the one message that matters.
KEEP_COURSE_DAYS = 14
KEEP_OTHER_DAYS = 3


def prune(items: list[dict], now: datetime | None = None,
          course_days: int = KEEP_COURSE_DAYS,
          other_days: int = KEEP_OTHER_DAYS) -> list[dict]:
    """Drop messages the board should stop showing.

    Age is measured per KIND, not uniformly: a classified message is the
    signal and an unclassified one is background. Applied when the digest is
    WRITTEN, so the cache stays small rather than being filtered on the way
    out every build.

    A message whose date cannot be parsed is KEPT. Dropping it would delete
    something real on the strength of a formatting quirk, and the fetch
    window already bounds how old anything here can be.
    """
    now = now or datetime.now(timezone.utc)
    kept = []
    for item in items:
        limit = course_days if item.get("category") else other_days
        try:
            when = parsedate_to_datetime(item.get("received", ""))
        except (TypeError, ValueError):
            kept.append(item)
            continue
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        if (now - when).days <= limit:
            kept.append(item)
    return kept


def write_digest(items: list[MailItem], fetched: str,
                 path: Path = DIGEST_FILE) -> None:
    """Bank what the mail watch just saw, for the dashboard to render.

    The watch runs in the sweep and the dashboard is built separately, so the
    only way the board can show mail is if the watch leaves it somewhere. It
    is a CACHE, not a record: overwritten each run, and stamped so the page
    can admit how old it is rather than implying it is live.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    # message_id is carried so the board can link straight to the mail. It was
    # already on MailItem and simply never written out, which is why the panel
    # could name a message but not open it.
    rows = [{"sender": i.sender, "subject": i.subject,
             "received": i.received, "category": i.category,
             "message_id": i.message_id}
            for i in items]
    path.write_text(json.dumps({
        "fetched": fetched,
        # Pruned on WRITE, so the cache stays small rather than being filtered
        # on the way out on every build.
        "items": prune(rows),
    }, indent=2) + "\n")


def gmail_link(message_id: str | None) -> str:
    """A permalink to one message in the SCHOOL mailbox, or "".

    `?authuser=<address>` -- NOT an address in the `u/` slot, which Gmail
    rejects with "Temporary Error (404)", and not `u/0` either: school mail is
    a different Google account from the calendar and is not the first one.
    Both wrong forms were tried against the real mailbox; this is the one that
    opened the message, and Gmail then redirected it to the right index
    itself.

    Empty for a message with no id, which is every item cached before the id
    was written out. The caller renders no button rather than a dead link.
    """
    if not message_id:
        return ""
    address = school_address()
    if not address:
        return f"https://mail.google.com/mail/#all/{message_id}"
    return f"https://mail.google.com/mail/?authuser={address}#all/{message_id}"


def read_digest(path: Path | None = None) -> dict:
    """The last banked mail, or an empty digest. Never raises.

    A corrupt or missing cache must not stop the dashboard building: losing
    the mail panel is a smaller failure than losing the whole board.
    """
    path = MailCache.path() if path is None else path
    if not path.exists():
        return {"fetched": "", "items": []}
    try:
        raw = json.loads(path.read_text())
    except json.JSONDecodeError:
        return {"fetched": "", "items": []}
    return {"fetched": raw.get("fetched", ""),
            "items": [i for i in raw.get("items", []) if isinstance(i, dict)]}


def sender_name(sender: str) -> str:
    """`Wilf Registrar <wilfregistrar@yu.edu>` -> `Wilf Registrar`.

    Falls back to the address when there is no display name, and strips the
    stray quotes Gmail leaves around names containing a comma.
    """
    name = (sender or "").split("<")[0].strip().strip('"').strip()
    if name:
        return name
    return (sender or "").strip("<>").split("@")[0]


def clean_subject(subject: str) -> str:
    """Drop the `[Adminwilf]` style list tag YU puts on every broadcast.

    The tag is the same on nearly every message, so it costs a line's width
    and carries no information the reader wants.
    """
    return re.sub(r"^\s*\[[^\]]{1,24}\]\s*", "", subject or "").strip()


def dedupe(items: list[dict]) -> list[dict]:
    """Drop repeats of the same message, keeping the FIRST seen.

    The registrar resends one broadcast for days: "Fall 2026 Schedules and
    Room Assignments" arrived on the 28th and again on the 31st, and two
    identical rows in a summary read as a rendering fault rather than as a
    resend. Keyed on sender plus cleaned subject, and the list is newest
    first, so the survivor is the most recent copy.
    """
    seen, out = set(), []
    for item in items:
        key = (sender_name(item.get("sender", "")).lower(),
               clean_subject(item.get("subject", "")).lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out
