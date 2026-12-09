"""What the student calls their agent (decision 2026-10-01).

Finn until they give it another name in Settings. StudyBuddy's pages say the name
where they said "your agent", and whoami hands it to the agent to sign its
work with. The name is the student's text and it reaches an agent, so it is
kept to what a name is made of: letters, digits, spaces, hyphens and
apostrophes, a few words long. Nothing that could be markup, a second line
or an instruction's punctuation is stored.
"""
from __future__ import annotations

from collections.abc import Mapping

DEFAULT = "Finn"
LONGEST = 24


def clean(raw: object) -> str | None:
    """The name as StudyBuddy keeps it, or None for no name of the student's own."""
    kept = "".join(ch for ch in str(raw or "").replace("’", "'") if ch.isalnum() or ch in " -'")
    name = " ".join(kept.split())[:LONGEST].strip()
    # It opens sentences ("Max wrote a draft"), so it opens with a capital.
    return name[0].upper() + name[1:] if any(ch.isalnum() for ch in name) else None


def of(prefs: Mapping | None) -> str:
    """The name to say, from the student's preferences row (or none)."""
    return (prefs or {}).get("agent_name") or DEFAULT
