"""Spaced repetition (decision 2026-09-07): SM-2, with Ari's intervals of
2026-09-30 (`review`), over the quiz questions
the student's own Claude wrote. Cards are built nightly from each notes
item's latest version, retired when the note no longer carries the
question, reviewed on one page, exported for Anki, and placed on the
calendar as one fifteen-minute block per day with cards due. New cards
enter the queue twenty a day (decision 2026-09-17).
"""
from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from sqlalchemy import Engine, text

from studybuddy.calendar_sync import CalendarEvent
from studybuddy.study import EVENING_LATEST, busy_blocks, free_from
from studybuddy_server.db import student_scope

REVIEW_UID_PREFIX = "canvas-agent-review-"
BLOCK_MINUTES = 15
# In the order of the buttons and of the keys 1 to 4 (Ari, 2026-09-30); the
# numbers are SM-2's quality, and what last_grade holds.
GRADES = {"bad": 1, "easy": 5, "good": 4, "hard": 3}
NEVER = date.max    # a card graded Easy: it stays in its deck and is never due again
FIRST = {3: 2, 4: 4}    # a first Hard or Good, in days


@dataclass(frozen=True)
class Card:
    ease: float = 2.5
    interval_days: int = 0
    repetitions: int = 0
    due_on: date = date.today()


def review(card: Card, grade: int, today: date) -> Card:
    """SM-2's ease, Ari's intervals (2026-09-30: every button on a new card
    said "tomorrow", SM-2's first interval being a day whatever the grade).
    Bad starts the card over, tomorrow. Easy is known: the card is never
    due again. Hard and Good come back in two and four days the first time;
    after that Good multiplies the interval by the card's ease and Hard by
    1.2, a day more at the least. Ease never drops below 1.3."""
    if grade < 3:
        return Card(ease=card.ease, interval_days=1, repetitions=0, due_on=today + timedelta(days=1))
    reps = card.repetitions + 1
    ease = round(max(1.3, card.ease + (0.1 - (5 - grade) * (0.08 + (5 - grade) * 0.02))), 3)
    if grade == 5:
        return Card(ease=ease, interval_days=card.interval_days, repetitions=reps, due_on=NEVER)
    if reps == 1:
        interval = FIRST[grade]
    else:
        interval = max(card.interval_days + 1, round(card.interval_days * (card.ease if grade == 4 else 1.2)))
    return Card(ease=ease, interval_days=interval, repetitions=reps, due_on=today + timedelta(days=interval))


def _hash(item_id: uuid.UUID, question: str) -> str:
    return hashlib.sha256(f"{item_id}:{' '.join(question.split()).lower()}".encode()).hexdigest()


# A card is read alone, weeks later, with no note beside it (decision
# 2026-09-30). A quiz question written to sit under its note ("in the worked
# example above", "what analogy did the lecturer use") is fine in the
# Quizzes tab and unanswerable as a flashcard, so it never becomes one; the
# connector refuses new ones with the same test.
LEANS_ON = re.compile(
    r"\b(?:example|diagram|figure|table|graph|chart|passage|scenario|case|equation|formula|data|notes?)"
    r"\s+(?:above|below)\b"
    r"|\b(?:in|from|using|according\s+to|shown\s+in|based\s+on|see|per)\s+(?:the|this|our|today's)\s+"
    r"(?:worked\s+)?(?:notes|diagram|figure|table|graph|chart|slides?|lecture|transcript|reading|example|"
    r"passage|video|recording)\b(?!\s+(?:of|where|in\s+which)\b)"
    r"|\b(?:the|your|our)\s+(?:professor|prof|lecturer|instructor)(?:'s)?\s+(?:say|said|says|mention|"
    r"mentioned|use|used|uses|give|gave|call|called|argue|argued|describe|described|frame|framed|stress|"
    r"stressed|emphasi[sz]e|emphasi[sz]ed|example|examples|analogy|point|view)\b"
    r"|\baccording\s+to\s+(?:the|your|our)\s+(?:professor|prof|lecturer|instructor|teacher)\b"
    r"|\bslides?\s*#?\d+|\b(?:figure|fig\.|table|exhibit)\s*\d+(?:\.\d+)?\b"
    r"|\bin\s+class\b|\bwe\s+(?:saw|discussed|covered|learned|did)\b"
    r"|\b(?:today's|last\s+week's|this\s+week's|last)\s+(?:lecture|class)\b",
    re.IGNORECASE)


def leans_on(question: str) -> str | None:
    """The phrase that makes a question depend on something the card does
    not carry, or None when it stands alone."""
    m = LEANS_ON.search(question or "")
    return m.group(0) if m else None


def front(q: dict) -> str:
    """The card's front: the question, then its choices lettered on their
    own lines. A multiple-choice card without its choices ("Which of the
    following...") cannot be answered."""
    question = (q.get("question") or "").strip()
    choices = [str(x).strip() for x in (q.get("choices") or []) if str(x).strip()]
    if not choices:
        return question
    return question + "\n" + "\n".join(f"{chr(65 + i)}) {c}" for i, c in enumerate(choices))


_CHOICE = re.compile(r"^[A-Z]\) ")


def split_front(front_: str) -> tuple[str, list[str]]:
    """front() undone for the page: the question, and its choices without
    their letters, so each is a row of its own."""
    lines = (front_ or "").split("\n")
    cut = len(lines)
    while cut > 1 and _CHOICE.match(lines[cut - 1]):
        cut -= 1
    return "\n".join(lines[:cut]), [line[3:] for line in lines[cut:]]


def build_cards(engine: Engine, sid: uuid.UUID, today: date) -> tuple[int, int]:
    """(new, retired): one card per question in each notes item's latest
    version, due on `today` (the caller's campus day, not the database's
    UTC CURRENT_DATE); a question the latest version no longer has, or one
    that leans on its note, is retired. A card's hash is its question alone,
    so the text on it is rewritten from the quiz each night: choices added
    to a card built before they were carried, an answer corrected. A card
    the student marked unanswerable stays retired (cant_answer)."""
    new = retired = 0
    with student_scope(engine, sid) as c:
        rows = c.execute(text(
            "SELECT s.item_id, s.meta FROM submissions s WHERE s.student_id = :s AND s.kind = 'notes' "
            "AND s.version = (SELECT max(version) FROM submissions x WHERE x.item_id = s.item_id)"),
            {"s": sid}).all()
        for r in rows:
            wanted = {}
            for q in (r.meta or {}).get("quiz") or []:
                if not isinstance(q, dict):
                    continue
                question, answer = (q.get("question") or "").strip(), (q.get("answer") or "").strip()
                if question and answer and not leans_on(question):
                    wanted[_hash(r.item_id, question)] = (front(q), answer)
            for h, (question, answer) in wanted.items():
                made = c.execute(text(
                    "INSERT INTO cards (student_id, item_id, card_hash, question, answer, due_on) "
                    "VALUES (:s, :i, :h, :q, :a, :d) "
                    "ON CONFLICT (student_id, card_hash) DO UPDATE SET retired = cards.unanswerable, "
                    "question = EXCLUDED.question, answer = EXCLUDED.answer RETURNING (xmax = 0) AS inserted"
                ), {"s": sid, "i": r.item_id, "h": h, "q": question, "a": answer, "d": today}).scalar_one()
                new += 1 if made else 0
            retired += c.execute(text(
                "UPDATE cards SET retired = true WHERE student_id = :s AND item_id = :i AND NOT retired "
                "AND NOT (card_hash = ANY(:keep))"), {"s": sid, "i": r.item_id, "keep": list(wanted)}).rowcount
        spread_new(c, sid, today)
    return new, retired


NEW_PER_DAY = 20


def spread_new(c, sid: uuid.UUID, today: date) -> int:
    """At most NEW_PER_DAY cards a day enter the queue (decision 2026-09-17:
    the first night over a term of notes put 504 cards due at once). The
    cards never yet reviewed are ranked recorded lectures first (Ari,
    2026-09-17: what was said in class is what gets examined), then oldest
    chapter first, by the week its note was first written, and the n-th is
    due today + n // 20; the
    ones already scheduled hold their order, so a day skipped keeps its
    twenty at the front and the rest move on. A miss ticked on a mock
    paper (ease 1.3) is exempt: the student asked for it today. Cards
    already reviewed follow SM-2 and are never touched."""
    return c.execute(text(
        "WITH ranked AS ("
        "  SELECT cd.id, row_number() OVER (ORDER BY first.live DESC NULLS LAST, first.at NULLS LAST, "
        "    cd.created_at, cd.id) - 1 AS n "
        "  FROM cards cd JOIN work_items w ON w.id = cd.item_id LEFT JOIN LATERAL ("
        "    SELECT min(created_at) AS at, bool_or(coalesce((meta->>'from_lecture')::boolean, false)) AS live "
        "    FROM submissions x WHERE x.item_id = cd.item_id) first ON true "
        # A hidden class's cards take none of the day's new-card slots (Codex, COAST-60); shown again, they rank anew.
        f"  WHERE cd.student_id = :s AND NOT cd.retired AND cd.reviewed_at IS NULL AND cd.ease >= 2.5 AND {SHOWN}) "
        "UPDATE cards SET due_on = CAST(:d AS date) + CAST(ranked.n / :per AS int) FROM ranked "
        "WHERE cards.id = ranked.id AND cards.due_on IS DISTINCT FROM CAST(:d AS date) + CAST(ranked.n / :per AS int)"),
        {"s": sid, "d": today, "per": NEW_PER_DAY}).rowcount


# A hidden class's cards stay, out of the queue (COAST-60): showing the class brings them back.
SHOWN = ("NOT EXISTS (SELECT 1 FROM enrolments e WHERE e.student_id = cd.student_id "
         "AND e.course_id = w.course_id AND e.dropped)")


def due_by_course(engine: Engine, sid: uuid.UUID, today: date) -> list[tuple[str, int]]:
    """(course code, cards due) for Review's Flashcards folder, most due
    first; the code is the item title's prefix, as the tabs read it, and
    a miss card whose paper carries no prefix falls under an empty code."""
    with student_scope(engine, sid) as c:
        rows = c.execute(text(
            "SELECT w.title, count(*) FROM cards cd JOIN work_items w ON w.id = cd.item_id "
            f"WHERE cd.student_id = :s AND NOT cd.retired AND cd.due_on <= :d AND {SHOWN} GROUP BY w.title"),
            {"s": sid, "d": today}).all()
    per: dict[str, int] = {}
    for title, n in rows:
        code = _code(title)
        per[code] = per.get(code, 0) + n
    return sorted(per.items(), key=lambda kv: (-kv[1], kv[0]))


def decks(engine: Engine, sid: uuid.UUID, today: date) -> list[tuple[uuid.UUID, str, str, int, int]]:
    """(item id, course code, lecture, cards, cards due) for Review's
    Flashcards folder, most due first: a row per lecture, not per class
    (Ari, 2026-09-23: "23 card(s) due" named neither), and every lecture
    with a card, due or not (Ari, 2026-09-30: a deck was gone from the tab
    the moment it was done)."""
    with student_scope(engine, sid) as c:
        rows = c.execute(text(
            "SELECT w.id, w.title, count(*), count(*) FILTER (WHERE cd.due_on <= :d) FROM cards cd "
            "JOIN work_items w ON w.id = cd.item_id "
            f"WHERE cd.student_id = :s AND NOT cd.retired AND {SHOWN} GROUP BY w.id, w.title"),
            {"s": sid, "d": today}).all()
    out = [(item, _code(title), _lecture(title), n, due_) for item, title, n, due_ in rows]
    return sorted(out, key=lambda r: (-r[4], r[1], r[2]))


def due_by_lecture(engine: Engine, sid: uuid.UUID, today: date) -> list[tuple[uuid.UUID, str, str, int]]:
    """(item id, course code, lecture, cards due): the decks with a card due, most due first."""
    return [(item, code, lecture, n) for item, code, lecture, _, n in decks(engine, sid, today) if n]


def _lecture(title: str | None) -> str:
    """The item title after its course code: 'PHY-1021: Chapter 2' -> 'Chapter 2'."""
    _, sep, rest = (title or "").partition(": ")
    return rest if sep else (title or "")


def cards_word(n: int) -> str:
    return f"{n} card" if n == 1 else f"{n} cards"


def _code(title: str | None) -> str:
    from studybuddy.deadlines import bare_code
    code, sep, _ = (title or "").partition(": ")
    return bare_code(code).upper() if sep else ""


def due(engine: Engine, sid: uuid.UUID, today: date, limit: int = 50, course: str | None = None,
        item: uuid.UUID | None = None, every: bool = False, skip: int = 0) -> list[dict]:
    """The due queue, oldest first; with a course, that class's cards
    only, matched on the code due_by_course files them under; with an
    item, that lecture's. With `every`, the cards not due as well, in the
    order they were made, from the `skip`-th: a deck gone through again."""
    with student_scope(engine, sid) as c:
        rows = [dict(r) for r in c.execute(text(
            "SELECT cd.id, cd.question, cd.answer, cd.due_on, cd.repetitions, cd.ease, cd.interval_days, w.title "
            "FROM cards cd JOIN work_items w ON w.id = cd.item_id "
            f"WHERE cd.student_id = :s AND NOT cd.retired AND {SHOWN} "
            + ("" if every else "AND cd.due_on <= :d ")
            + ("" if item is None else "AND cd.item_id = :i ")
            + ("ORDER BY cd.created_at, cd.id" if every else "ORDER BY cd.due_on, cd.created_at")
            + ("" if course is not None else " LIMIT :n OFFSET :o")),
            {"s": sid, "d": today, "n": limit, "o": skip, "i": item}).mappings()]
    if course is not None:
        rows = [r for r in rows if _code(r["title"]) == course.upper()][skip:skip + limit]
    return rows


def due_count(engine: Engine, sid: uuid.UUID, today: date, course: str | None = None,
              item: uuid.UUID | None = None, every: bool = False) -> int:
    """How many cards are due; with `every`, how many there are."""
    if every:
        return sum(n for i, code, _, n, _ in decks(engine, sid, today)
                   if (item is None or i == item) and (course is None or code == course.upper()))
    if item is not None:
        return next((n for i, _, _, n in due_by_lecture(engine, sid, today) if i == item), 0)
    if course is not None:
        return dict(due_by_course(engine, sid, today)).get(course.upper(), 0)
    with student_scope(engine, sid) as c:
        return c.execute(text("SELECT count(*) FROM cards cd JOIN work_items w ON w.id = cd.item_id "
                              f"WHERE cd.student_id = :s AND NOT cd.retired AND cd.due_on <= :d AND {SHOWN}"),
                         {"s": sid, "d": today}).scalar_one()


def grade(engine: Engine, sid: uuid.UUID, card_id: uuid.UUID, word: str, today: date) -> bool:
    if word not in GRADES:
        return False
    with student_scope(engine, sid) as c:
        row = c.execute(text("SELECT ease, interval_days, repetitions, due_on FROM cards WHERE id = :i AND NOT retired"),
                        {"i": card_id}).first()
        if row is None:
            return False
        after = review(Card(row.ease, row.interval_days, row.repetitions, row.due_on), GRADES[word], today)
        c.execute(text(
            "UPDATE cards SET ease = :e, interval_days = :iv, repetitions = :r, due_on = :d, last_grade = :g, "
            "reviewed_at = now() WHERE id = :i"),
            {"e": after.ease, "iv": after.interval_days, "r": after.repetitions, "d": after.due_on,
             "g": GRADES[word], "i": card_id})
    return True


def cant_answer(engine: Engine, sid: uuid.UUID, card_id: uuid.UUID) -> bool:
    """The student could not answer the card from the card alone: it leaves
    the queue and the nightly build does not bring it back."""
    with student_scope(engine, sid) as c:
        return c.execute(text("UPDATE cards SET retired = true, unanswerable = true WHERE id = :i"),
                         {"i": card_id}).rowcount == 1


def anki_tsv(engine: Engine, sid: uuid.UUID) -> str:
    """Question<TAB>Answer<TAB>Tag per line: Anki's plain import."""
    with student_scope(engine, sid) as c:
        rows = c.execute(text(
            "SELECT cd.question, cd.answer, w.title FROM cards cd JOIN work_items w ON w.id = cd.item_id "
            "WHERE cd.student_id = :s AND NOT cd.retired ORDER BY w.title, cd.created_at"), {"s": sid}).all()

    def clean(s: str) -> str:
        return " ".join(s.replace("\t", " ").split())
    return "".join(f"{clean(r.question)}\t{clean(r.answer)}\t{clean(r.title).replace(' ', '_')}\n" for r in rows)


def due_days(engine: Engine, sid: uuid.UUID, today: date, days: int = 14) -> list[tuple[date, int]]:
    """(day, cards due) for each of the next `days` days that has any, today's
    row carrying the backlog."""
    with student_scope(engine, sid) as c:
        return [(r[0], r[1]) for r in c.execute(text(
            "SELECT GREATEST(cd.due_on, :d) AS day, count(*) FROM cards cd JOIN work_items w ON w.id = cd.item_id "
            f"WHERE cd.student_id = :s AND NOT cd.retired AND {SHOWN} AND cd.due_on <= :until GROUP BY 1 ORDER BY 1"),
            {"s": sid, "d": today, "until": today + timedelta(days=days)}).all()]


def due_lectures(engine: Engine, sid: uuid.UUID, today: date, days: int = 14) -> dict[date, list[tuple[str, int]]]:
    """Day -> [("PHY-1021 Chapter 2", cards due)], most due first, over the
    same days and backlog rule as due_days: what a day's block names."""
    with student_scope(engine, sid) as c:
        rows = c.execute(text(
            "SELECT GREATEST(cd.due_on, :d) AS day, w.title, count(*) FROM cards cd "
            "JOIN work_items w ON w.id = cd.item_id WHERE cd.student_id = :s AND NOT cd.retired "
            f"AND {SHOWN} AND cd.due_on <= :until GROUP BY 1, w.id, w.title"),
            {"s": sid, "d": today, "until": today + timedelta(days=days)}).all()
    out: dict[date, list[tuple[str, int]]] = {}
    for day, title, n in rows:
        out.setdefault(day, []).append((" ".join(p for p in (_code(title), _lecture(title)) if p), n))
    return {day: sorted(v, key=lambda r: (-r[1], r[0])) for day, v in out.items()}


def dropped_reviews(due: list[tuple[date, int]], placed: list[CalendarEvent]) -> int:
    """How many days with cards due got no block. The counterpart to
    study.dropped_for_space: reported, never silent."""
    return len(due) - len(placed)


def review_events(engine: Engine, sid: uuid.UUID, today: date, start_hour: int,
                  days: int = 14, latest: int = EVENING_LATEST, busy=(),
                  study_on_shabbat: bool = True) -> tuple[list[CalendarEvent], list[date]]:
    """One fifteen-minute block per day with cards due, at the start of the
    study window, for the next `days` days. Today's block carries today's
    backlog; later days carry what falls due then.

    Review goes FIRST and study is laid behind it (decision 2026-09-19):
    fifteen minutes of recall belongs at the fresh end of the window, not the
    tired one. Until then this pinned the block to `start_hour` and nothing
    else was told about it, so on every evening with both a due card and a
    study block the calendar showed the two on top of each other.

    The block is searched for the same way a study block is -- past classes,
    past Shabbat, never beginning after `latest` -- and a day with no room is
    left without one. Those days come back as the second half of the return
    so the drop is never silent: under the default preferences candle
    lighting is before 20:00 all year, so a student who does not study on
    Shabbat loses the Friday block EVERY week, and saying nothing would read
    as a bug in the feed.

    Returns (blocks, days with cards due that got none).
    """
    due = due_days(engine, sid, today, days)
    lectures = due_lectures(engine, sid, today, days)
    length = timedelta(minutes=BLOCK_MINUTES)
    out, missed = [], []
    for day, n in due:
        opens = datetime.combine(day, datetime.min.time()).replace(hour=start_hour)
        start = free_from(opens, length, busy_blocks(busy, day, day), latest, study_on_shabbat)
        if start is None:
            missed.append(day)
            continue
        # Named by the lecture with most due, the rest counted (Ari, 2026-09-23).
        named = lectures.get(day) or [("", n)]
        more = f" (+{len(named) - 1} more)" if len(named) > 1 else ""
        lines = "".join(f"{label}: {cards_word(k)}\n" for label, k in named if label)
        out.append(CalendarEvent(uid=f"{REVIEW_UID_PREFIX}{day.isoformat()}",
                                 summary=f"Review: {named[0][0] or cards_word(n)}{more}",
                                 start=start, end=start + length,
                                 description=lines + "Spaced repetition on StudyBuddy. Created by StudyBuddy; edit or delete freely."))
    return out, missed


# ------------------------------------------------ misses on a mock paper

_NUMBERED = re.compile(r"^(?:\*\*)?(\d+)[.)](?:\*\*)?\s+(.*?)\s*$")
_BREAK = re.compile(r"^\s*(?:#|---+\s*$|\*\*\*+\s*$|___+\s*$|"
                    r"(?:\*\*)?(?:answers?|answer\s+key|solutions?|mark\s+scheme)\b\W*$)", re.IGNORECASE)


def numbered(text_: str) -> dict[int, str]:
    """Question number -> the whole question, from a paper or an answer key:
    its first line and every line under it up to the next question, heading
    or rule. Only the first line was kept until 2026-09-30, so a miss card
    read "A firm faces the demand curve below." with the curve, the numbers
    and the parts left on the paper. A number already seen starts no new
    question, and neither does an indented one: both are a list inside a
    question (steps, sub-parts)."""
    out: dict[int, list[str]] = {}
    current: int | None = None
    # A paper's graph is drawn on the paper, not on a card: its JSON would be read as text (Ari, 2026-11-12).
    from studybuddy_server import figures
    for line in figures.sub(text_ or "", figures.mention).splitlines():
        m = _NUMBERED.match(line)
        if m and int(m.group(1)) not in out:
            current = int(m.group(1))
            out[current] = [m.group(2)]
        elif _BREAK.match(line):
            current = None
        elif current is not None:
            out[current].append(line.rstrip())
    return {n: "\n".join(lines).strip() for n, lines in out.items()}


def add_misses(engine: Engine, sid: uuid.UUID, submission_id: uuid.UUID, numbers: list[int],
               today: date) -> int:
    """The ticked questions of a mock paper become cards due today, with
    the answer key's entry on the back. Returns how many were added."""
    with student_scope(engine, sid) as c:
        row = c.execute(text(
            "SELECT s.id, s.kind, s.item_id, s.content, s.meta FROM submissions s WHERE s.id = :i AND s.kind = 'mock_exam'"),
            {"i": submission_id}).first()
    if row is None:
        return 0
    # A LaTeX paper's questions are read from its PDF, as the student reads them (Ari, 2026-11-17).
    from studybuddy_server import documents
    try:
        paper, key = documents.paper_texts(engine, sid, dict(row._mapping))
    except documents.DocumentError:          # a version with no PDF kept: nothing to read the questions from
        return 0
    with student_scope(engine, sid) as c:
        questions = numbered(paper)
        answers = numbered(key)
        added = 0
        for n in numbers:
            if not questions.get(n):
                continue
            q, a = questions[n], answers.get(n, "See the answer key.")
            made = c.execute(text(
                "INSERT INTO cards (student_id, item_id, card_hash, question, answer, due_on, ease) "
                "VALUES (:s, :i, :h, :q, :a, :d, 1.3) ON CONFLICT (student_id, card_hash) DO UPDATE "
                "SET due_on = LEAST(cards.due_on, EXCLUDED.due_on), retired = false, repetitions = 0, "
                "interval_days = 0, ease = 1.3 RETURNING (xmax = 0) AS inserted"
            ), {"s": sid, "i": row.item_id, "h": _hash(row.item_id, q.splitlines()[0]), "q": q, "a": a,
                "d": today}).scalar_one()      # hashed on the first line, as before the whole question was kept
            added += 1 if made else 0
    return added
