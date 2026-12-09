"""Who in a student's own connections is worth writing to about a job, and how (decision 2026-10-08, the
archetypes). Read from the position their LinkedIn export gives, by fixed words: no model, nothing looked up.
The alum and the warm-intro broker are not in an export; the agent asks the student about them."""
from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import text

# Most useful first, for a student after an internship: the order a company's contacts are offered in. A founder,
# CEO or CTO comes after anyone on the team (Ari, 2026-10-26): the agent never looks for one, but one in the
# student's own connections is still offered.
# A broker works elsewhere and knows someone there (plan 2026-10-24, H1): set by the agent, never by a title, and last.
ARCHETYPES = ("hiring_manager", "recruiter", "recent_hire", "peer_engineer", "recent_intern", "other", "founder",
              "broker")
RECENT_HIRE_DAYS = 365           # joined this recently: a recent hire, set from the month the agent read on their page

# Narrow on purpose (Codex, 2026-10-10): a title that matches loosely is "other", whose advice fits anyone.
_NOT = r"\b(assistant to|executive assistant|office manager)\b"
_RULES = (
    ("recruiter", r"\b(recruit\w*|talent acquisition|talent partner|sourcer|university relations|campus relations)\b"),
    ("founder", r"\b(co-?founder|founder|ceo|cto|chief (executive|technology) officer)\b"),
    ("recent_intern", r"\b(intern|internship|co-?op|summer analyst|summer associate)\b"),
    ("hiring_manager", r"\b((engineering|software|product|data|platform|infrastructure|technical) "
                       r"(manager|lead|director)|head of (engineering|product|data|platform)|"
                       r"(director|vp|vice president) of (engineering|product|data)|tech lead|team lead)\b"),
    ("peer_engineer", r"\b(software engineer|engineer|developer|swe|programmer|data scientist|machine learning)\b"),
)

APPROACH = {
    "recruiter": "Ask about the internship process and timeline for the role; one line on why you fit.",
    "hiring_manager": "One line on their team's work, then ask for fifteen minutes about the role.",
    "peer_engineer": "Ask for a referral to one named posting; say why you fit in a line.",
    "recent_intern": "Ask how they got the internship and what helped; they often refer.",
    "recent_hire": "Ask what got them hired and what the process was like; a new joiner often refers.",
    "founder": "Be direct: what you would build for them, and ask for a short call.",
    "other": "Ask who on the team hiring for the role they would suggest you talk to.",
    "broker": "They do not work there: ask them to introduce you to the person their why names, never for a "
              "referral or a job.",
}


def classify(position: str) -> str:
    words = (position or "").lower()
    if re.search(_NOT, words):
        return "other"
    for name, rule in _RULES:
        if re.search(rule, words):
            return name
    return "other"


def rank(archetype: str) -> int:
    return ARCHETYPES.index(archetype) if archetype in ARCHETYPES else len(ARCHETYPES)


def lock(c: Any, sid: uuid.UUID) -> None:
    """The student's one lock for their connections, taken first by every write to them and held to the end of the
    transaction (Codex, 2026-10-10): an import started, continued or finished, a forget, and the account's deletion
    run one at a time, in one order, so two cannot both publish, a forget cannot miss a batch, and none deadlocks."""
    c.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('studybuddy.connections:' || CAST(:s AS text), 0))"),
              {"s": sid})
