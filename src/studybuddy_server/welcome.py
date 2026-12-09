"""The page a friend's referral link opens (Ari, 2026-11-17): the landing page's look (its nav, white hero, pricing
card and footer, all from landing.css), naming who invited them by first name only, what StudyBuddy gives them, the free
rule and one button into sign-up. The link's cookie is set by the route, so the friend is credited when they sign
in, as before.

Notes between friends (Ari, 2026-11-17): the friend may pick one of a few funny notes to send whoever invited them as
they accept, which the inviter's Muse quotes with the join news, or text it themselves; the inviter gets a funny line
with their link to send. StudyBuddy sends nothing itself, and no one types a note: they are picked from NOTES."""
from __future__ import annotations

import hashlib
import hmac
import re
import urllib.parse
from html import escape

from studybuddy_server import assets, site

# The notes a friend may send whoever invited them, picked, never typed (Ari, 2026-11-17, after two review passes found
# free text kept getting past every cleaning rule), in Ari's own words, exactly as he wrote them, typos kept by his
# choice. Stored by number (0-7, migration 0182); a new note takes a new number, and a migration widening the bound.
NOTES = (
    # 0-3: the first lines (train 86), no longer offered, kept so a note picked with them still says what was picked
    # (train 89 review: replacing them in place would have changed an unread note's words).
    "I'm in. If I start sleeping 8 hours a night, that's on you.",
    "I'm in. Blame yourself when I finish my homework before dinner.",
    "I joined. Let's see who gets their weekend back first.",
    "I'm in. My GPA says thanks.",
    # 4-7: Ari's lines, the ones the page offers.
    "You handed your homework to an AI? That's a crime. Im Committing it immediately.",
    "Schoolwork automated? Disgusting. Signing up.",
    "Cheating the system? Unacceptable. Is there a waitlist?",
    "We're automating integrity? Finally. Sorry, I mean unacceptable.",
)
OFFERED = (4, 5, 6, 7)          # the notes the page offers; a number never changes its words once shipped

# Ari's own lines for a student to send friends with their link (2026-11-17), kept exactly as he wrote them.
INVITES = (
    "You spend an unhealthy amount of time in the library, now you can spend it with me.",
    "You're a degenerate. Now you can be a productive one.",
    "college automated, tom foolery loading",
    "You're going to spend the weekend in the library again. Or you could not",
)


def note_text(note_id: int, first: str | None = None) -> str:
    """A note as the friend sends it: Ari's line exactly (2026-11-17); the page names the inviter above them."""
    return NOTES[note_id]


def share_lines(link: str) -> list[str]:
    """The inviter's lines to a friend, each with their link."""
    return [f"{line} {link}" for line in INVITES]


def note_id(raw: str | None) -> int | None:
    """The picked note's number, or None for no note or anything else: only the exact strings "0".."3" count, never
    a conversion of whatever was sent (Codex pass 3: a superscript digit or a huge number failed the accept)."""
    return {str(n): n for n in range(len(NOTES))}.get(raw or "")


def sms(body: str) -> str:
    """A link that opens the phone's messages with `body` written, for the person to send themselves."""
    return "sms:?&amp;body=" + urllib.parse.quote(body)


_SEALED = re.compile(r"c[a-z0-9]{1,20}\.[0-9]{1,2}\.[0-9a-f]{64}")


def seal(secret: str, code: str, picked: int) -> str:
    """The picked note, bound to the invite it answers and signed: delivered only with that code."""
    body = f"{code}.{picked}"
    return body + "." + hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()


def unseal(secret: str, raw: str | None, code: str | None) -> int | None:
    """The note sealed for `code`, or None when it is missing, forged or for another invite."""
    # The whole cookie's grammar first (Codex pass 3): a malformed one is ignored, never an error in sign-in.
    if not raw or not code or not _SEALED.fullmatch(raw):
        return None
    got_code, picked, sig = raw.split(".")
    body = f"{got_code}.{picked}"
    if not hmac.compare_digest(sig, hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()):
        return None
    return note_id(picked) if got_code == code else None


def page(first_name: str | None, base: str, path: str, code: str | None = None) -> str:
    # Python's split knows every Unicode space too: the first word only, whatever the database returned.
    words = (first_name or "").split()
    first = words[0][:40] if words else None
    who = escape(first) if first else "A friend"
    if code:
        to = escape(first) if first else "them"
        choices = "".join(
            f"<label class=\"invite-pick\"><input type=radio name=note value={n}{' checked' if n == OFFERED[0] else ''}>"
            f"<span>{escape(note_text(n, first))}</span></label>" for n in OFFERED)
        accept = (f"<form class=\"invite-note\" method=post action='/r/{code}/accept'>"
                  f"<fieldset><legend>Send {to} a note when you join</legend>{choices}"
                  "<label class=\"invite-pick\"><input type=radio name=note value=none><span>No note</span></label>"
                  "</fieldset>"
                  "<button class=\"btn btn-light\" type=submit>Accept the invite <span class=\"arr\">→</span></button>"
                  f"<a class=\"invite-sms\" id=note-sms href='{sms(note_text(OFFERED[0], first))}' "
                  f"data-first='{escape(first or '', quote=True)}'>Or text it to {to} yourself</a></form>"
                  # Keeps the text link on the picked note; the page works without it.
                  f"<script defer src='{assets.url('welcome.js')}'></script>")
    else:
        accept = '<a class="btn btn-light" href="/auth/google">Accept the invite <span class="arr">→</span></a>'
    return site._fill("welcome.html", base, path, {"WHO": who, "ACCEPT": accept})
