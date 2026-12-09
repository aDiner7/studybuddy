"""The registrar's schedule, read from Banner's View Registration Information page.

Banner 9 Student Self-Service (`banner.oci.yu.edu/StudentRegistrationSsb`,
reached from InsideTrack -> View My Schedule) shows, per term, a table of
registrations and a "Schedule Details" list with days, clock times,
building and room, term dates, instructors and CRN. The onboarding agent
opens that page in the browser, the student signs in, and the agent saves
the page text once per term. This module turns that text into records and
seeds the per-course files from them, so nobody retypes a timetable.

The page text is the only input. There is no login code here: Banner sits
behind the university's CAS single sign-on, and the session lives in the
student's browser, where it belongs. See
decisions/2026-09-05-the-agent-reads-the-registrar-page-nobody-retypes-it.md.

Both halves of the page are used and joined on CRN:
- the table gives the course code (`POL 1101`), section, credit hours and
  status (Registered / Waitlisted);
- the details give every meeting block, the term dates and the instructors.

A waitlisted section is recorded but never seeded: scheduling a class the
student is not in is the phantom-event failure this project keeps refusing.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from pydantic import BaseModel, Field

DAY_CODES = {
    "Monday": "MO", "Tuesday": "TU", "Wednesday": "WE", "Thursday": "TH",
    "Friday": "FR", "Saturday": "SA", "Sunday": "SU",
}

_TERM_HEADER = re.compile(r"^Class Schedule for (?P<term>.+?)\s*$", re.M)
_KNOWN_STATUS = {"Registered", "Waitlisted", "Dropped", "Withdrawn"}
# "First Year Writing FYWR 1020, 361 3 90664 Lecture ... Registered **Web Registered**09/01/2026"
_TABLE_ROW = re.compile(
    r"^(?P<title>.+?) (?P<subject>[A-Z]{2,4}) (?P<number>\d{4}[A-Z]?), (?P<section>\S+) "
    r"(?P<hours>\d+(?:\.\d+)?) (?P<crn>\d{5}) .*? (?P<status>[A-Za-z]+) (?:\*\*|Wait List)",
    re.M,
)
# "First Year Writing | First Year Writing 1020 Section 361 | Class Begin: 08/31/2026 | Class End: 01/05/2027"
_DETAIL_HEADER = re.compile(
    r"^(?P<title>[^|\n]+?) \| (?P<long>[^|\n]+?) (?P<number>\d{4}[A-Z]?) Section (?P<section>\S+) \| "
    r"Class Begin: (?P<begin>\d\d/\d\d/\d{4}) \| Class End: (?P<end>\d\d/\d\d/\d{4})\s*$",
    re.M,
)
_RANGE = re.compile(r"^(?P<a>\d\d/\d\d/\d{4}) -- (?P<b>\d\d/\d\d/\d{4})\s*$")
_TIME = re.compile(
    r"^(?:(?P<start>\d{1,2}:\d\d [AP]M) - (?P<end>\d{1,2}:\d\d [AP]M)|-) Type: (?P<type>[^:]+?) "
    r"Location: (?P<location>.+?) Building: (?P<building>.+?) Room: (?P<room>.+?)\s*$"
)
_CRN = re.compile(r"^CRN: (?P<crn>\d{5})\s*$")
_INSTRUCTOR = re.compile(r"^Instructor: (?P<name>.+?)(?: \(Primary\))?\s*$")


class MeetingBlock(BaseModel):
    days: list[str]                      # MO..SU
    start: str | None = None             # "15:00"
    end: str | None = None
    building: str | None = None
    room: str | None = None
    first_day: str | None = None         # ISO
    last_day: str | None = None


class Registration(BaseModel):
    term: str                            # "Fall 2026"
    code: str                            # "POL-1101"
    title: str
    section: str
    crn: str
    status: str                          # Registered | Waitlisted | ...
    credit_hours: float | None = None
    class_begin: str | None = None       # ISO
    class_end: str | None = None
    instructors: list[str] = Field(default_factory=list)
    primary_instructor: str | None = None
    meetings: list[MeetingBlock] = Field(default_factory=list)

    @property
    def is_registered(self) -> bool:
        return self.status == "Registered"

    @property
    def is_zman(self) -> bool:
        """The Jewish-studies track runs its own term, named Zman."""
        return "zman" in self.term.lower()


class RegistrarParseError(ValueError):
    pass


def _iso(us_date: str) -> str:
    return datetime.strptime(us_date, "%m/%d/%Y").date().isoformat()


def _hhmm(t: str | None) -> str | None:
    return datetime.strptime(t, "%I:%M %p").strftime("%H:%M") if t else None


def _none(s: str | None) -> str | None:
    return None if s is None or s.strip() in ("", "None") else s.strip()


def _display_name(banner_name: str) -> str:
    """'Lindgren, David Eli' -> 'David Eli Lindgren'."""
    if "," in banner_name:
        last, first = banner_name.split(",", 1)
        return f"{first.strip()} {last.strip()}"
    return banner_name.strip()


def parse_schedule_page(text: str) -> list[Registration]:
    """Parse one term's saved page text into registrations.

    Raises RegistrarParseError when the page has no term header, no table
    rows, or a details block whose CRN is missing from the table, because a
    silent partial import would be trusted for a semester.
    """
    text = text.replace("\r\n", "\n")
    headers = _TERM_HEADER.findall(text)
    if not headers:
        raise RegistrarParseError("no 'Class Schedule for <term>' line; save the whole page text")
    if len(headers) > 1:
        raise RegistrarParseError(f"{len(headers)} terms in one file ({', '.join(h.strip() for h in headers)}); save one file per term")
    term = headers[0].strip()

    rows: dict[str, dict] = {}
    for m in _TABLE_ROW.finditer(text):
        if m.group("status") not in _KNOWN_STATUS:
            raise RegistrarParseError(f"unknown registration status {m.group('status')!r} for CRN {m.group('crn')}")
        if m.group("crn") in rows:
            raise RegistrarParseError(f"CRN {m.group('crn')} appears twice in the table")
        rows[m.group("crn")] = m.groupdict()
    if not rows:
        raise RegistrarParseError("no registration table rows found; the page text must include the table above the details")
    # Banner prints the row count under the table. A page saved before the
    # table finished loading would otherwise read as a term with fewer
    # courses, and on the unattended path that looks like a drop.
    m = re.search(r"^Records:\s*(\d+)\s*$", text, flags=re.M)
    if m and int(m.group(1)) != len(rows):
        raise RegistrarParseError(f"table shows {len(rows)} row(s) but the page says Records: {m.group(1)}; save the page again once it has fully loaded")

    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if _DETAIL_HEADER.match(line)]
    if not starts:
        raise RegistrarParseError("no Schedule Details blocks; open the 'Schedule Details' tab before saving the page")

    regs: list[Registration] = []
    seen_crns: set[str] = set()
    for n, start in enumerate(starts):
        end = starts[n + 1] if n + 1 < len(starts) else len(lines)
        block = lines[start:end]
        head = _DETAIL_HEADER.match(block[0]).groupdict()
        crn = None
        for line in block:
            m = _CRN.match(line)
            if m:
                crn = m.group("crn")
        if crn is None:
            raise RegistrarParseError(f"details block for {head['title']!r} has no CRN line")
        row = rows.get(crn)
        if row is None:
            raise RegistrarParseError(f"CRN {crn} ({head['title']}) is in the details but not in the table")

        meetings: list[MeetingBlock] = []
        instructors: list[str] = []
        primary: str | None = None
        pending_range: tuple[str, str] | None = None
        pending_days: list[str] | None = None
        in_instructors = False
        for line in block[1:]:
            s = line.strip()
            if (m := _RANGE.match(s)):
                pending_range = (_iso(m.group("a")), _iso(m.group("b")))
                in_instructors = False
                continue
            if pending_range and pending_days is None and (s == "None" or all(d in DAY_CODES for d in s.split(","))):
                pending_days = [] if s == "None" else [DAY_CODES[d] for d in s.split(",")]
                continue
            if (m := _TIME.match(s)):
                start_t, end_t = _hhmm(m.group("start")), _hhmm(m.group("end"))
                if start_t and (pending_range is None or not pending_days):
                    raise RegistrarParseError(
                        f"{head['title']}: a timed block has no date range or days line before it; save the page again")
                first, last = pending_range or (None, None)
                meetings.append(MeetingBlock(
                    days=pending_days or [], start=start_t, end=end_t,
                    building=_none(m.group("building")), room=_none(m.group("room")),
                    first_day=first, last_day=last))
                pending_range, pending_days = None, None
                continue
            if (m := _INSTRUCTOR.match(s)):
                name = _display_name(m.group("name"))
                primary = primary or name
                instructors.append(name)
                in_instructors = True
                continue
            if s == "No specified Instructor":
                in_instructors = False
                continue
            if _CRN.match(s):
                in_instructors = False
                continue
            if in_instructors and s and "," in s and not s.startswith("Message:"):
                instructors.append(_display_name(s))
        # A block with no clock time ("- Type: Class ... Room: None") is a
        # registration with no published meeting; keep the record, no meeting.
        meetings = [mb for mb in meetings if mb.start and mb.end]

        if crn in seen_crns:
            raise RegistrarParseError(f"CRN {crn} has two Schedule Details blocks")
        seen_crns.add(crn)
        regs.append(Registration(
            term=term,
            code=f"{row['subject']}-{row['number']}",
            title=head["title"].strip(),
            section=row["section"],
            crn=crn,
            status=row["status"],
            credit_hours=float(row["hours"]),
            class_begin=_iso(head["begin"]),
            class_end=_iso(head["end"]),
            instructors=instructors,
            primary_instructor=primary,
            meetings=meetings,
        ))
    missing = sorted(set(rows) - seen_crns)
    if missing:
        names = ", ".join(f"{rows[c]['subject']} {rows[c]['number']} ({c})" for c in missing)
        raise RegistrarParseError(f"table rows with no Schedule Details block: {names}; expand nothing, just save the whole page")
    return regs


# ---------------------------------------------------------------- seeding

@dataclass
class SeedReport:
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)      # waitlisted etc.
    dropped: list[str] = field(default_factory=list)      # registered before, gone now
    notes: list[str] = field(default_factory=list)
    changes: list[str] = field(default_factory=list)      # old vs new meeting times, per updated course


def _same_block(a: dict, b: dict) -> bool:
    keys = ("days", "start", "end", "first_day", "last_day")
    return tuple(a.get(k) for k in keys) == tuple(b.get(k) for k in keys)


def _times(blocks: list[dict]) -> str:
    """'MOWE 15:00-16:15; TH 11:00-12:00', with a block's own range when it has one."""
    parts = []
    for b in blocks:
        span = f" ({b['first_day'] or '..'}..{b['last_day'] or '..'})" if b.get("first_day") or b.get("last_day") else ""
        parts.append(f"{''.join(b.get('days') or [])} {b.get('start')}-{b.get('end')}{span}")
    return "; ".join(parts) or "no meeting times"


def last_class_days(root: Path) -> dict[str, str]:
    """The last regular class day per track from data/yu-no-class-days.json.

    Keys are "uts" (the Zman track) and "general". Empty when the file is
    missing, in which case Banner's date stands and the fortnight is invented.
    """
    path = root / "data" / "yu-no-class-days.json"
    if not path.exists():
        return {}
    days = json.loads(path.read_text()).get("last_regular_class_day") or {}
    return {k: v for k, v in days.items() if isinstance(v, str)}


def _term_end(reg: Registration, last_class: str | None) -> str | None:
    """Banner's Class End, capped at the last regular class day when that
    day falls inside this registration's term. The cap describes one term;
    a page for another term keeps Banner's date."""
    if last_class and reg.class_begin and reg.class_end and reg.class_begin <= last_class <= reg.class_end:
        return last_class
    return reg.class_end


def seed_extract(existing: dict | None, reg: Registration, today: date,
                 last_class: str | None = None) -> tuple[dict, str]:
    """Return (extract dict, 'created'|'updated'|'unchanged').

    Meeting times and the course name come from the registrar. Term dates
    only fill a blank, and the end is capped at `last_class`: Banner's
    "Class End" is the end of the term including the exam period
    (2027-01-05 for every Fall 2026 course), while classes actually stop
    earlier (2026-12-23), and a weekly rule run to the later date invents a
    fortnight of classes (calendar_sync.py runs its RRULE to term_end). Everything a
    syllabus supplies (components, key dates, policies) is left alone. A
    block that already has syllabus-listed dates keeps them when the
    registrar agrees on days and times, because those dates encode the
    holiday gaps the registrar does not.
    """
    room = lambda mb: " ".join(p for p in (mb.building, mb.room) if p) or None
    new_blocks = []
    for mb in reg.meetings:
        block = {"days": mb.days, "start": mb.start, "end": mb.end, "room": room(mb), "label": None, "dates": []}
        # Banner ranges every block; only one narrower than the term says anything.
        if (mb.first_day, mb.last_day) != (reg.class_begin, reg.class_end) and (mb.first_day or mb.last_day):
            block["first_day"], block["last_day"] = mb.first_day, mb.last_day
        new_blocks.append(block)
    stamp = f"registrar_import.py from Banner Schedule Details, {today.isoformat()}"
    term_end = _term_end(reg, last_class)
    if existing is None:
        return ({
            "course_name": f"{reg.title} ({reg.code.replace('-', ' ')})",
            "components": [], "grading_scheme": "weighted", "key_dates": [],
            "meeting_times": new_blocks,
            "term_start": reg.class_begin, "term_end": term_end,
            "source_file": None, "extracted_by": stamp,
            "notes": "Registrar detail schedule (banner.oci.yu.edu). Authoritative for days, "
                     "clock times, building/room and term dates. No syllabus read yet: "
                     "components unknown.",
        }, "created")

    out = json.loads(json.dumps(existing))
    changed = False
    old_blocks = out.get("meeting_times") or []
    merged = []
    for nb in new_blocks:
        kept = next((ob for ob in old_blocks if _same_block(ob, nb)), None)
        if kept is not None:
            if kept.get("room") != nb["room"] and nb["room"]:
                kept = {**kept, "room": nb["room"]}
                changed = True
            merged.append(kept)
        else:
            merged.append(nb)
            changed = True
    if len(merged) != len(old_blocks):
        changed = True
    out["meeting_times"] = merged
    for key, val in (("term_start", reg.class_begin), ("term_end", term_end)):
        if val and not out.get(key):
            out[key] = val
            changed = True
    if changed:
        out["extracted_by"] = f"{existing.get('extracted_by') or ''}; {stamp}".strip("; ")
        return out, "updated"
    return out, "unchanged"


TRUST_MARK = "the student confirmed the registrar entry is stale and these meeting times stand."


def _registrar_times(reg: Registration) -> str:
    return "; ".join(f"{''.join(mb.days)} {mb.start}-{mb.end}" for mb in reg.meetings) or "no meeting times"


def already_trusted(existing: dict | None, reg: Registration) -> bool:
    """A disagreement the student has ruled on stays ruled on -- THAT one.

    The sweep re-reads Banner unattended; without this, JTH-1101 would come
    back as "would update" on every read and either churn the student's
    times or block the apply on a question already answered. The ruling is
    keyed on what the registrar said at the time: if Banner later moves the
    course again, that is a new disagreement and surfaces as "updated".
    """
    return bool(existing) and f"({_registrar_times(reg)}); {TRUST_MARK}" in (existing.get("notes") or "")


def trusted_extract(existing: dict, reg: Registration, today: date) -> tuple[dict, str]:
    """Keep the extract's meeting times; record what the registrar said instead."""
    out = json.loads(json.dumps(existing))
    line = f"Registrar disagreed on {today.isoformat()} ({_registrar_times(reg)}); {TRUST_MARK}"
    if already_trusted(out, reg):
        return out, "unchanged"
    out["notes"] = ((out.get("notes") or "").rstrip() + "\n" + line).strip()
    return out, "updated"


def seed_files(regs: list[Registration], root: Path, today: date, apply: bool,
               trust_extract: set[str] | None = None,
               previous_codes: set[str] | None = None) -> SeedReport:
    """Seed extracts, credits, morning group and instructors from registrations.

    `trust_extract` names courses whose existing meeting times are kept even
    where the registrar disagrees, because the student has confirmed the
    registrar is stale (JTH-1101 on 2026-09-05). The disagreement is written
    into the extract's notes so the next reader knows it was deliberate, and
    it is honoured on every later read without the flag.

    `previous_codes` is what the LAST snapshot listed as Registered. A code
    in it that no page now registers was dropped: its extract is archived
    and its credits and instructor entry removed. Same provenance rule as
    roster.py -- a course
    the registrar never served (a syllabus-only extract) is never touched.
    """
    rep = SeedReport()
    trust_extract = set(trust_extract or ())
    extracts = root / "data" / "extracts"
    credits_path = root / "data" / "course-credits.json"
    instr_path = root / "data" / "course-instructors.json"
    credits = json.loads(credits_path.read_text()) if credits_path.exists() else {"credits": {}, "groups": {}}
    instr = json.loads(instr_path.read_text()) if instr_path.exists() else {"instructors": {}}
    credits.setdefault("credits", {}); credits.setdefault("groups", {}); instr.setdefault("instructors", {})
    caps = last_class_days(root)

    zman_codes: list[str] = []
    for reg in regs:
        if not reg.is_registered:
            rep.skipped.append(f"{reg.code} section {reg.section}: {reg.status}")
            continue
        path = extracts / f"{reg.code}.json"
        existing = json.loads(path.read_text()) if path.exists() else None
        if existing is not None and (reg.code in trust_extract or already_trusted(existing, reg)):
            seeded, verdict = trusted_extract(existing, reg, today)
        else:
            seeded, verdict = seed_extract(existing, reg, today,
                                           last_class=caps.get("uts" if reg.is_zman else "general"))
        getattr(rep, verdict).append(reg.code)
        if verdict == "updated" and existing is not None:
            before, after = _times(existing.get("meeting_times") or []), _times(seeded.get("meeting_times") or [])
            if before != after:
                rep.changes.append(f"{reg.code}: extract has {before}; registrar says {after}")
        if apply and verdict != "unchanged":
            extracts.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(seeded, indent=2) + "\n")
        if not reg.meetings:
            rep.notes.append(f"{reg.code}: registrar publishes no meeting times; nothing goes on the calendar")
        if reg.credit_hours is not None and credits["credits"].get(reg.code) != reg.credit_hours:
            credits["credits"][reg.code] = reg.credit_hours
            rep.notes.append(f"{reg.code}: credits {reg.credit_hours:g}")
        if reg.is_zman:
            zman_codes.append(reg.code)
        cur = instr["instructors"].get(reg.code) or {}
        if reg.primary_instructor and not cur.get("name"):
            instr["instructors"][reg.code] = {"name": reg.primary_instructor, "email": cur.get("email")}
            rep.notes.append(f"{reg.code}: instructor {reg.primary_instructor} (email unknown)")

    if zman_codes:
        # The morning track: which classes share the zman calendar. NOT a
        # GPA unit -- Banner grades each at its own hours, so no credits and
        # no grade rule are written here, and any a student added by hand
        # are left as they are.
        morning = credits["groups"].get("morning") or {}
        if sorted(morning.get("courses") or []) != sorted(zman_codes):
            credits["groups"]["morning"] = {
                **morning,
                "name": morning.get("name") or "Morning session",
                "courses": sorted(zman_codes),
            }
            rep.notes.append(f"groups.morning: {', '.join(sorted(zman_codes))} "
                             "(the calendar track; each is graded on its own)")
    registered = {reg.code for reg in regs if reg.is_registered}
    for code in sorted(set(previous_codes or ()) - registered):
        source = extracts / f"{code}.json"
        if not source.exists():
            continue
        rep.dropped.append(code)
        if apply:
            archive = extracts / "archived"
            archive.mkdir(parents=True, exist_ok=True)
            target = archive / source.name
            if target.exists():                    # dropped once before: keep both
                target = archive / f"{code}.{today.isoformat()}.json"
            source.rename(target)
            credits["credits"].pop(code, None)
            instr["instructors"].pop(code, None)

    if apply:
        credits_path.write_text(json.dumps(credits, indent=2) + "\n")
        instr_path.write_text(json.dumps(instr, indent=2) + "\n")
    return rep
