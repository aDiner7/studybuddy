"""How many absences a course allows, and how many are left.

Two halves, from two sources that disagree about what they know:

  ALLOWANCE comes from the syllabus. Most of Ari's professors have not posted
  one, so for most courses the honest answer is "not stated" -- which this
  module returns rather than a default. A guessed allowance is worse than
  none: it would tell him he has absences in hand that the professor never
  granted.

  ABSENCES come from Canvas Roll Call, which does NOT publish a list of missed
  sessions. It publishes a SCORE. So the count is derived from that score
  against the sessions held so far, and is labelled an estimate everywhere it
  is shown, because Roll Call can weight a late arrival differently from an
  absence and nothing in the API says how.
"""
from __future__ import annotations

import re

WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
         "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11,
         "twelve": 12}

# A number, in digits or words, sitting next to "absence(s)".
_NEAR = re.compile(
    r"\b(?P<n>\d{1,2}|" + "|".join(WORDS) + r")\b[^.;]{0,40}?\babsence",
    re.IGNORECASE)
# "every third absence", "each second absence" -- a RATE, not an allowance.
# Reading one as a budget would tell Ari he has three absences in hand when
# the rule is that every third one costs him a grade.
_RATE = re.compile(r"\b(every|each|per)\b[^.;]{0,20}?\babsence", re.IGNORECASE)
_ORDINAL = re.compile(r"\b(first|second|third|fourth|fifth|sixth|seventh|"
                      r"eighth|ninth|tenth)\b", re.IGNORECASE)


def allowance_in(text: str | None) -> int | None:
    """The number of absences a policy allows, or None when it does not say.

    None is a real answer here and the common one: six of seven courses have
    no syllabus at all.
    """
    if not text:
        return None
    for sentence in re.split(r"(?<=[.;])\s+", text):
        if "absence" not in sentence.lower() and "absent" not in sentence.lower():
            continue
        if _RATE.search(sentence) or _ORDINAL.search(sentence):
            continue                      # a rate or a nth-absence rule
        found = _NEAR.search(sentence)
        if not found:
            continue
        raw = found.group("n").lower()
        return WORDS.get(raw, int(raw) if raw.isdigit() else None)
    return None


def estimated_absences(score: float | None, points: float | None,
                       sessions: int) -> int | None:
    """Absences implied by a Roll Call score, or None when it cannot be told.

    Roll Call publishes a score, not a register. This converts one to the
    other and is therefore an ESTIMATE -- it assumes every session counts
    equally and that the score reflects attendance alone.
    """
    if score is None or not points or sessions <= 0:
        return None
    missed = sessions * (1 - (score / points))
    return max(0, round(missed))


def attended_percent(held: int, used: int | None) -> int | None:
    """Share of classes held so far that were attended, as a whole percent.

    None when there is no absence estimate or no class yet -- a percentage
    of nothing is not 100%.
    """
    if used is None or held <= 0:
        return None
    return round(100 * (held - used) / held)


def remaining(allowance: int | None, used: int | None) -> int | None:
    """Absences left before the penalty. None when either half is unknown."""
    if allowance is None or used is None:
        return None
    return allowance - used
