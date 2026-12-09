"""Who does what, said once. The public pages' recurring claim lines are rows here, and a page asks for one
with a `{{claim:key}}` slot, and for the trigger with `{{trigger}}` (decision 2026-11-22, the public pages take
their who-does-what lines from one claims table).

A row is fields, not free text: its actor, the subject it is said with, and one or more (verb, object)
clauses. Every verb an actor may use, and every object it may use the verb on, is listed in `SAYS`; an object
is one listed phrase, or several joined by "and" or a comma. So a row cannot credit StudyBuddy with the AI's work
or promise every chat what only Muse does: such a row fails when this module loads. StudyBuddy reads Canvas and the
job boards and plans study time from them; the student's own AI reads its own mail, Drive and transcripts and
does the work when asked (a scheduled run is an extra the student sets up, never promised on a page:
decision 2026-11-23); only Muse is known to message a student first. A new phrase
on a page is a new entry here, read by a person. Hand-written copy around the slots is still read by the
claim reader in `tests/server/test_site.py`.
"""
import re
from dataclasses import dataclass
from typing import Literal, NamedTuple

TRIGGER = "when you ask"

SUBJECTS = {"studybuddy": ("StudyBuddy",), "ai": ("your AI", "Your AI", "your chat"), "muse": ("Muse",)}


class Says(NamedTuple):
    """What one verb may be said of, and whether it is the AI's work said with TRIGGER."""
    objects: frozenset[str]
    trigger: bool = False


# actor -> verb -> what it may be said of. Each object is a phrase true on its own.
SAYS: dict[str, dict[str, Says]] = {
    "studybuddy": {
        "reads": Says(frozenset({"your Canvas"})),
        "pulls in": Says(frozenset({"your Canvas classes", "deadlines", "readings"})),
        "sees": Says(frozenset({"it on Canvas, rubric and all"})),
        "gives": Says(frozenset({"your AI (Muse, ChatGPT or Claude) the full context of your classes"})),
        "turns": Says(frozenset({"your Canvas into context for your AI"})),
        "plans": Says(frozenset({"study time in the gaps between your classes"})),
        "checks": Says(frozenset({"their job boards"})),
    },
    "ai": {
        "reads": Says(frozenset({"your Drive", "your school email", "your lectures"})),
        "prepares": Says(frozenset({"the week"}), trigger=True),
        "writes": Says(frozenset({"its notes", "a quiz"}), trigger=True),
        "does": Says(frozenset({"the work", "the preparation in your own chat"}), trigger=True),
        "finds": Says(frozenset({"internships that fit you"}), trigger=True),
        "helps you put together": Says(frozenset({"applications"}), trigger=True),
    },
    "muse": {"can also message": Says(frozenset({"you when it's time", "you first"}))},
}


@dataclass(frozen=True)
class Claim:
    actor: Literal["studybuddy", "ai", "muse"]
    subject: str
    clauses: tuple[tuple[str, str], ...]
    trigger: bool = False
    pause: bool = False   # a comma before the trigger
    end: Literal["", "."] = ""

    def __post_init__(self) -> None:
        try:
            object.__setattr__(self, "clauses", tuple(tuple(clause) for clause in self.clauses))
            wrong = _problems(self)
        except (TypeError, AttributeError) as e:   # a field of the wrong type is a wrong row too
            wrong = [f"a field of the wrong type: {e}"]
        if wrong:
            raise ValueError(f"{self.actor} {self.subject} {self.clauses}: {'; '.join(wrong)}")

    @property
    def text(self) -> str:
        said = " and ".join(f"{verb} {thing}" for verb, thing in self.clauses)
        line = f"{self.subject} {said}"
        if self.trigger:
            line += (", " if self.pause else " ") + TRIGGER
        return line + self.end


def _pieces(thing: str, allowed: frozenset[str]) -> list[str]:
    """The phrases an object is made of: itself if listed, else its parts between ", " and " and "."""
    return [thing] if thing in allowed else re.split(r", | and ", thing)


def _problems(row: Claim) -> list[str]:
    if row.actor not in SAYS:
        return [f"no actor {row.actor!r}"]
    wrong = []
    if row.subject not in SUBJECTS[row.actor]:
        wrong.append(f"{row.subject!r} is not how {row.actor} is named")
    if not row.clauses or any(len(clause) != 2 or not all(isinstance(part, str) for part in clause)
                              for clause in row.clauses):
        return wrong + ["a row is one or more (verb, object) clauses of words"]
    if len(set(row.clauses)) != len(row.clauses):
        wrong.append("says a clause twice")
    if type(row.trigger) is not bool or type(row.pause) is not bool:
        wrong.append("trigger and pause are True or False")
    if row.end not in ("", ".") or (row.pause and not row.trigger):
        wrong.append("a row ends in nothing or a full stop, and pauses only before its trigger")
    for verb, thing in row.clauses:
        says = SAYS[row.actor].get(verb)
        if says is None:
            wrong.append(f"{row.actor} may not say {verb!r}; it may say {', '.join(SAYS[row.actor])}")
            continue
        pieces = _pieces(thing, says.objects)
        wrong += [f"{row.actor} may not say {verb!r} of {piece!r}" for piece in pieces if piece not in says.objects]
        if len(set(pieces)) != len(pieces):
            wrong.append(f"{thing!r} says a phrase twice")
        if row.trigger != says.trigger:
            wrong.append(f"{verb!r} is the AI's work and carries its trigger" if says.trigger
                         else f"{row.actor} {verb!r} is not the AI's work and takes no trigger")
    return wrong


def _studybuddy(*clauses: tuple[str, str], **said: object) -> Claim:
    return Claim("studybuddy", "StudyBuddy", clauses, **said)


CLAIMS: dict[str, Claim] = {
    # what StudyBuddy reads, and what it makes from it
    "canvas_reads": _studybuddy(("reads", "your Canvas")),
    "canvas_context": _studybuddy(("turns", "your Canvas into context for your AI")),
    "context": _studybuddy(("gives", "your AI (Muse, ChatGPT or Claude) the full context of your classes")),
    # the AI's work, always with its trigger
    "ai_week": Claim("ai", "your AI", (("prepares", "the week"),), trigger=True),
    "ai_notes": Claim("ai", "your AI", (("writes", "its notes and a quiz"),), trigger=True),
    "ai_work": Claim("ai", "your chat", (("does", "the work"),), trigger=True),
    "ai_prep": Claim("ai", "your AI", (("does", "the preparation in your own chat"),), trigger=True, pause=True),
    "ai_finds": Claim("ai", "Your AI", (("finds", "internships that fit you"),
                                        ("helps you put together", "applications")),
                      trigger=True, pause=True, end="."),
}

SLOT = re.compile(r"\{\{claim:(\w+)\}\}")
TRIGGER_SLOT = "{{trigger}}"


def text(key: str) -> str:
    return CLAIMS[key].text


def fill(page: str) -> str:
    """Every `{{claim:key}}` in a page replaced by its row's words, and `{{trigger}}` by TRIGGER; an unknown key
    raises KeyError."""
    return SLOT.sub(lambda m: CLAIMS[m[1]].text, page).replace(TRIGGER_SLOT, TRIGGER)
