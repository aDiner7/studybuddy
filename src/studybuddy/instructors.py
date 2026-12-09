"""Which professor teaches a course, and how to reach them.

Neither source is sufficient alone. Canvas names the teachers of a course but
publishes no address for them -- the `teachers` include carries a display name
and an avatar, nothing more. The syllabus carries the address but no structure,
and it carries SEVERAL: every YU syllabus repeats a boilerplate paragraph
naming the Office of Disability Services and the Learning Success Center, so
"the first address in the file" is as likely to be an office as a professor.

The two together are enough. An address is accepted only when its local part
matches the name of a Canvas teacher OF THAT COURSE. That single rule is what
separates the professor from the accommodations office, and it means nothing
here ever invents an address from a name -- a guess that would look right and
send Ari's mail to a stranger.
"""
from __future__ import annotations

import re

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# Trailing digits disambiguate people who share a name (`knovak1`), and a
# leading title is not part of the address.
_TRAILING_DIGITS = re.compile(r"\d+$")
_TITLES = {"dr", "prof", "professor", "rabbi", "mr", "mrs", "ms", "rav"}


def emails_in(text: str | None) -> list[str]:
    """Every address in a block of text, lowercased, in order of appearance."""
    return [m.lower() for m in EMAIL_RE.findall(text or "")]


def _name_parts(name: str) -> list[str]:
    """`Prof. Aaron M. Reyes` -> `['aaron', 'reyes']`.

    Single letters go: a middle initial is never in the address, and keeping
    it would let a lone initial stand in for a surname.
    """
    parts = []
    for raw in re.split(r"[^A-Za-z]+", (name or "").lower()):
        if len(raw) > 1 and raw not in _TITLES:
            parts.append(raw)
    return parts


def matches_name(email: str, name: str) -> bool:
    """Does this address belong to this person?

    Three real shapes, all observed in YU syllabi:

        august.kessler@yu.edu   first.last
        knovak1@yu.edu            initial + surname + a disambiguating digit
        okafor@yu.edu             surname alone

    The SURNAME is required in every case. Matching on a first name alone
    would accept `aaron.something@` for any Aaron on campus, and matching on a
    fragment would accept the accommodations office, which is the specific
    failure this whole module exists to avoid.
    """
    parts = _name_parts(name)
    if not parts:
        return False
    surname = parts[-1]
    given = parts[0] if len(parts) > 1 else ""
    local = _TRAILING_DIGITS.sub("", email.split("@")[0].lower())

    if local == surname:
        return True
    if given and local in {f"{given}.{surname}", f"{given}_{surname}",
                           f"{given}{surname}", f"{given[0]}{surname}",
                           f"{surname}{given[0]}"}:
        return True
    return False


def instructor_in(text: str | None, teachers: list[dict]) -> tuple[str, str] | None:
    """`(name, email)` for the teacher this text gives an address for.

    Returns None rather than falling back to the first address found. A course
    whose syllabus names only the disability office must produce NOTHING: an
    office on the board labelled as Ari's professor is worse than a blank.
    """
    found = emails_in(text)
    if not found or not teachers:
        return None
    for teacher in teachers:
        name = (teacher or {}).get("display_name") or ""
        for email in found:
            if matches_name(email, name):
                return (name, email)
    return None
