"""Swap the stock phrases of model-written prose for plain ones, and say so.

    python -m studybuddy.rewrite draft.txt [--synonyms] [--course CODE] [--voice FILE]

The course's AI policy comes first (studybuddy.tells), from the brief or the
syllabus extract.
Prints the rewritten text, then every change numbered by line, so Ari judges
each one before anything is handed in, then suggestions it does not apply:
stock openers to consider deleting, connective swaps (furthermore to
also), dashes that may be a clause break, and, with --synonyms, WordNet
alternatives for overused words; then the sentence-shape tells and, with
--voice, the sentences least like Ari's own writing, each as an instruction
(studybuddy.tells). Synonyms are never applied: WordNet cannot read context, and
"statistically significant" -> "statistically important" is a wrong claim.
A dash is never applied either: a range, a compound and a quotation use
the same marks.
Every swap is written out in advance below; nothing is generated. The edits Turnitout makes and this never does --
added hedges and transitions, merged or reordered sentences, voice changes --
are the ones that put wrong claims into its output (2026-10-16 black-box test).

This makes prose plainer. It does not make model-written text pass a
detector: those score token predictability, not phrases (see the humanize
skill).
"""
from __future__ import annotations

import bisect
import difflib
import re
import sys

# (phrase, replacement), matched case-insensitively at word boundaries.
# Longer phrases first, so "plays a pivotal role in" wins over "pivotal".
# Only phrases with one reading and the same strength belong here. Dropped
# after review: "serves as" and "foster(s)" ("the waiter serves as many as he
# can", "she fosters children"), "leverage", "tapestry", "realm"; "paves the
# way for" and "sheds light on" (the plain verb claims more); "a plethora
# of" -> "many" ("many evidence"). Then everything with a literal or
# technical reading: "plays a key role in" (an actor), "at the end of the
# day" (evening), "seamless" (a pipe), "pivotal" (a statistic), "embark on"
# (a ship), "leveraging" (debt), "serves as a reminder that" (a reminder is
# not evidence), "multifaceted", "commendable", "in order to" ("finances in
# order"), "with regard to", "in the realm of", "a deep dive into", "in
# the ever-evolving landscape of" (a river).
# A trailing comma is not part of the phrase: it matches with or without
# one, and the comma stays where the writer put it. A curly apostrophe
# matches a straight one ("today's" / "today’s"). Inflections are listed,
# not generated ("utilized" as well as "utilizes"). Longer phrases are
# applied first.
PHRASES: list[tuple[str, str]] = [
    ("in today's rapidly evolving digital landscape", "today"),
    ("in today's fast-paced world", "today"),
    ("delving deeper into", "looking closer at"),
    ("delves deeper into", "looks closer at"),
    ("delved deeper into", "looked closer at"),
    ("delve deeper into", "look closer at"),
    ("in today's digital age", "today"),
    ("in light of the fact that", "because"),
    ("due to the fact that", "because"),
    ("the intricacies of", "the details of"),
    ("delved into", "looked at"),
    ("delves into", "looks at"),
    ("delving into", "looking at"),
    ("delve into", "look at"),
    ("meticulously", "carefully"),
    ("utilizing", "using"),
    ("utilized", "used"),
    ("utilizes", "uses"),
    ("meticulous", "careful"),
    ("utilize", "use"),
]

# Suggested, never applied. "also" is a different move from "furthermore",
# and no rule can tell which one the sentence wanted. Same matching as
# PHRASES: no required trailing comma, curly apostrophes count.
CONNECTIVES: list[tuple[str, str]] = [
    ("furthermore", "also"),
    ("moreover", "also"),
    ("additionally", "also"),
]

# Stock openers Ari may want gone. Suggested, never deleted: no rule tells
# "note that the data is small" from "note that date in your calendar", or a
# sentence start from a wrapped line.
OPENERS = ["it is important to note that", "it is worth noting that",
           "it should be noted that", "it is crucial to recognize that",
           "needless to say,", "in conclusion,"]

# Overused words --synonyms suggests alternatives for, with their WordNet
# part of speech. Suggestions only: the first WordNet sense is often not the
# sense in the sentence ("enhances learning" -> "raises learning").
WATCHLIST: dict[str, str] = {
    "enhance": "v", "underscore": "v", "emphasize": "v", "showcase": "v",
    "facilitate": "v", "bolster": "v", "streamline": "v", "garner": "v",
    "robust": "a", "comprehensive": "a", "significant": "a", "crucial": "a",
    "innovative": "a", "notable": "a",
}

# Spans left exactly as written: fenced code, inline code, LaTeX maths, and
# LaTeX commands with their optional and braced arguments. Code and command
# arguments are scanned, not regex-matched: a backreference over backtick
# runs took 34 s on 16,000 backticks, and a regex counts braces only so deep.
_MATHS = re.compile(r"\$\$.*?\$\$|\$[^$\n]*\$", re.S)
_COMMAND = re.compile(r"\\[A-Za-z]+\*?")


def _latex_spans(text: str) -> list[tuple[int, int]]:
    """$maths$ and each \\command with its [optional] and {braced}
    arguments, braces counted to any depth (an escaped brace is literal)."""
    spans = [(m.start(), m.end()) for m in _MATHS.finditer(text)]
    covered = 0
    for m in _COMMAND.finditer(text):
        if m.start() < covered:
            continue  # inside the last command's arguments: already kept
        end = m.end()
        if text.startswith("[", end):
            close = text.find("]", end)
            end = close + 1 if close != -1 else end
        while text.startswith("{", end):
            depth, i = 0, end
            while i < len(text):
                if text[i] == "\\":
                    i += 2
                    continue
                depth += {"{": 1, "}": -1}.get(text[i], 0)
                i += 1
                if depth == 0:
                    break
            if depth:
                end = len(text)  # unbalanced: protect to the end
                break
            end = i
        spans.append((m.start(), end))
        covered = end
    return spans


_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
_TICKS = re.compile(r"`+")
_PARAGRAPH = re.compile(r"\n[ \t]*\n")


def _pair_ticks(text: str, start: int, end: int) -> list[tuple[int, int]]:
    """Inline code spans in TEXT[start:end]: each run pairs with the next
    run of the same length, everything between is code."""
    runs = [(m.start(), m.end()) for m in _TICKS.finditer(text, start, end)]
    by_length: dict[int, list[int]] = {}
    for i, (r0, r1) in enumerate(runs):
        by_length.setdefault(r1 - r0, []).append(i)
    found, i = [], 0
    while i < len(runs):
        # A backslash escapes an opener; inside code it is literal, so a
        # closer after one still closes.
        if runs[i][0] > start and text[runs[i][0] - 1] == "\\":
            i += 1
            continue
        same = by_length[runs[i][1] - runs[i][0]]
        k = bisect.bisect_right(same, i)
        if k < len(same):
            found.append((runs[i][0], runs[same[k]][1]))
            i = same[k] + 1
        else:
            i += 1
    return found


def _code_spans(text: str) -> list[tuple[int, int]]:
    """Fenced blocks and inline code spans, as (start, end), in order.

    A fence opens on a line of three or more backticks or tildes indented
    at most three spaces (a backtick fence's info string has no backticks)
    and closes on a line of at least as many of the same, or at the end of
    the file. Inline code pairs a run of backticks with the next run of the
    same length in the same paragraph; an escaped backtick or a run with no
    partner is plain text.
    """
    spans, pos, fence, start = [], 0, None, 0
    for line in text.splitlines(keepends=True):
        bare = line.rstrip("\n")
        m = _FENCE.fullmatch(bare)
        if fence is None and m and not (m.group(1)[0] == "`"
                                        and "`" in m.group(2)):
            fence, start = m.group(1), pos
        elif fence and m and m.group(1)[0] == fence[0] \
                and len(m.group(1)) >= len(fence) and not m.group(2).strip():
            spans.append((start, pos + len(bare)))
            fence = None
        pos += len(line)
    if fence:
        spans.append((start, len(text)))
    inline, after = [], 0
    blocks = [(m.start(), m.end()) for m in _PARAGRAPH.finditer(text)]
    for a, b in spans + [(len(text), len(text))]:
        # Pair runs paragraph by paragraph between fenced blocks.
        cuts = [after] + [e for s_, e in blocks if after < s_ and e <= a] + [a]
        for p0, p1 in zip(cuts, cuts[1:]):
            inline += _pair_ticks(text, p0, p1)
        after = b
    return sorted(spans + inline)


# A clause-break dash: em dash, en dash, or a typewriter "--" (not "---",
# and not a single hyphen, which is a compound: well-known, re-enter).
# The neighbour may be a letter, a digit, a quote or a parenthesis. A
# letter-only lookbehind missed sample—12, "stop"—she and grew—(see note).
# Suggested, never applied. What stays is decided in Dashes: a range
# (digits on both sides), an unspaced en dash between letters or digits
# (north–south, COVID–19) and a one-character dash (n – 1, A—Z).
_NEIGHBOR = r"""["“”‘’'()\[\]0-9A-Za-z]"""
_EM_DASH = re.compile(
    r"(?P<left>" + _NEIGHBOR + r")"
    r"(?P<sp1>[ \t]*)"
    r"(?P<dash>—|–|(?<!-)--(?!-))"
    r"(?P<sp2>[ \t]*)"
    r"(?P<right>" + _NEIGHBOR + r")"
)
_SUFFIXES = ("ing", "ed", "es", "s")
_APOSTROPHE = "'\u2018\u2019"


class Quotes:
    """Double-quoted spans. A single quote is also an apostrophe
    ("today's", "students'"), so pairing those would swallow the sentence.
    5" is an inch mark, not an opening quote: a word character precedes it."""

    _SPAN = re.compile(
        r"(?<![\w])“[^“”\n]*”|(?<![\w])\"[^\"\n]*\""
    )

    @staticmethod
    def spans(text: str) -> list[tuple[int, int]]:
        return [(m.start(), m.end()) for m in Quotes._SPAN.finditer(text)]

    @staticmethod
    def covers(spans: list[tuple[int, int]], index: int) -> bool:
        return any(start <= index < end for start, end in spans)


class PhraseBook:
    """Apply PHRASES. Leave CONNECTIVES and anything inside double quotes
    for the student: a quotation is not ours to reword."""

    @staticmethod
    def pattern(phrase: str) -> str:
        parts = []
        for ch in phrase:
            if ch in _APOSTROPHE:
                parts.append("[" + _APOSTROPHE + "]")
            else:
                parts.append(re.escape(ch))
        body = "".join(parts)
        edge = r"[\w" + _APOSTROPHE + r"]"
        return r"(?<!" + edge + r")" + body + r"(?!" + edge + r")"

    @staticmethod
    def cased(matched: str, new: str) -> str:
        if matched.isupper() and len(matched) > 1:
            return new.upper()
        if matched[:1].isupper():
            return new[:1].upper() + new[1:]
        return new

    @staticmethod
    def apply(text: str) -> str:
        spans = Quotes.spans(text)
        parts: list[str] = []
        pos = 0
        for start, end in spans:
            parts.append(PhraseBook._apply(text[pos:start]))
            parts.append(text[start:end])
            pos = end
        parts.append(PhraseBook._apply(text[pos:]))
        return "".join(parts)

    @staticmethod
    def _apply(text: str) -> str:
        ordered = sorted(PHRASES, key=lambda item: len(item[0]), reverse=True)
        for phrase, new in ordered:
            text = re.sub(
                PhraseBook.pattern(phrase),
                lambda m, new=new: PhraseBook.cased(m.group(0), new),
                text, flags=re.I)
        return text

    @staticmethod
    def suggestions(text: str, start: int, end: int,
                    quoted: list[tuple[int, int]]) -> list[str]:
        """Connective swaps, including a trailing comma when one is there."""
        found = []
        for phrase, new in CONNECTIVES:
            rx = re.compile(PhraseBook.pattern(phrase) + r",?", re.I)
            for m in rx.finditer(text, start, end):
                if Quotes.covers(quoted, m.start()):
                    continue
                shown = m.group(0)
                word = shown[:-1] if shown.endswith(",") else shown
                repl = PhraseBook.cased(word, new)
                if shown.endswith(","):
                    repl += ","
                line = text.count("\n", 0, m.start()) + 1
                found.append(f"line {line}: '{shown}' -> consider '{repl}'"
                             " or cutting it")
        return found


class Dashes:
    """Clause-break dashes as suggestions. Nothing here is written back.

    A range has a digit on both sides (2020—2023, 10--20, 12 – 15).
    A compound keeps a single hyphen, which `_EM_DASH` does not match,
    or an en dash with no spaces between letters or digits (north–south,
    COVID–19): that is how a compound is joined, and a pause is written
    with spaces. A dash between two one-character tokens is notation
    (n – 1, A—Z), not a clause. A dash inside double quotes belongs to
    the quotation. One dash is named, not rewritten. Two dashes around
    an aside (word—aside—word) are one suggestion, and that one may
    show the aside with commas."""

    _STOP = set(" \t\n.!?;:,—–")

    @staticmethod
    def legitimate(left: str, right: str, dash: str, sp1: str, sp2: str) -> bool:
        if left.isdigit() and right.isdigit():
            return True
        return (dash == "–" and not sp1 and not sp2
                and left.isalnum() and right.isalnum())

    @staticmethod
    def _blocked(text: str, i: int) -> bool:
        ch = text[i]
        if ch in Dashes._STOP:
            return True
        return ch == "-" and (
            text.startswith("--", i) or (i > 0 and text[i - 1] == "-"))

    @staticmethod
    def _word_right(text: str, i: int, end: int) -> int:
        j = i
        while j < end and not Dashes._blocked(text, j):
            j += 1
        return j

    @staticmethod
    def _word_left(text: str, i: int, start: int) -> int:
        j = i
        while j >= start and not Dashes._blocked(text, j):
            j -= 1
        return j + 1

    @staticmethod
    def _take_right(text: str, i: int, end: int) -> int:
        """End (exclusive) of the token starting at i: a word, or a
        quotation or parenthesis opened there, so the suggestion does not
        cut the quote in half."""
        if i >= end:
            return i
        ch = text[i]
        pairs = {"(": ")", "[": "]"}
        if ch in pairs:
            close, depth, j = pairs[ch], 0, i
            while j < end and text[j] != "\n" and j - i <= 160:
                if text[j] == ch:
                    depth += 1
                elif text[j] == close:
                    depth -= 1
                j += 1
                if depth == 0:
                    return j
            return Dashes._word_right(text, i, end)
        if ch in "\"“":
            close = "”" if ch == "“" else "\""
            j = text.find(close, i + 1, min(end, i + 161))
            if j != -1 and "\n" not in text[i:j]:
                return j + 1
        return Dashes._word_right(text, i, end)

    @staticmethod
    def _take_left(text: str, i: int, start: int) -> int:
        """Start of the token ending at i (inclusive)."""
        if i < start:
            return start
        ch = text[i]
        pairs = {")": "(", "]": "["}
        if ch in pairs:
            open_, depth, j = pairs[ch], 0, i
            while j >= start and text[j] != "\n" and i - j <= 160:
                if text[j] == ch:
                    depth += 1
                elif text[j] == open_:
                    depth -= 1
                if depth == 0:
                    return j
                j -= 1
            return Dashes._word_left(text, i, start)
        if ch in "\"”":
            open_ = "“" if ch == "”" else "\""
            j = text.rfind(open_, start, i)
            if j != -1 and i - j <= 160 and "\n" not in text[j:i + 1]:
                return j
        return Dashes._word_left(text, i, start)

    @staticmethod
    def _notation(left: str, right: str) -> bool:
        def core(word: str) -> str:
            return word.strip("\"“”‘’'()[]")

        a, b = core(left), core(right)
        return len(a) == 1 and len(b) == 1 and a.isalnum() and b.isalnum()

    @staticmethod
    def _aside(text: str, left: dict, right: dict) -> bool:
        """True when LEFT and RIGHT are the two dashes of one aside.

        The marks match, and the text between them is not a new sentence.
        """
        if left["dash"] != right["dash"] or right["dash_at"] <= left["dash_end"]:
            return False
        middle = text[left["dash_end"]:right["dash_at"]]
        if not middle.strip() or len(middle) > 160:
            return False
        return not any(ch in "\n.!?;" for ch in middle)

    @staticmethod
    def _with_commas(text: str, left: dict, right: dict) -> tuple[str, str]:
        original = text[left["token_start"]:right["token_end"]]
        middle = text[left["dash_end"]:right["dash_at"]].strip()
        suggested = f"{left['left_word']}, {middle}, {right['right_word']}"
        return original, suggested

    @staticmethod
    def suggestions(text: str, start: int, end: int,
                    quoted: list[tuple[int, int]]) -> list[str]:
        found = []
        candidates = []
        for m in _EM_DASH.finditer(text, start, end):
            dash_at = m.start("dash")
            if Quotes.covers(quoted, dash_at):
                continue
            if Dashes.legitimate(m.group("left"), m.group("right"),
                                 m.group("dash"), m.group("sp1"),
                                 m.group("sp2")):
                continue
            dash_end = dash_at + len(m.group("dash"))
            left_end = dash_at
            while left_end > start and text[left_end - 1] in " \t":
                left_end -= 1
            if left_end <= start:
                continue
            right = dash_end
            while right < end and text[right] in " \t":
                right += 1
            if right >= end:
                continue
            token_start = Dashes._take_left(text, left_end - 1, start)
            token_end = Dashes._take_right(text, right, end)
            left_word = text[token_start:left_end]
            right_word = text[right:token_end]
            if not left_word or not right_word:
                continue
            if Dashes._notation(left_word, right_word):
                continue
            candidates.append({
                "dash": m.group("dash"),
                "dash_at": dash_at,
                "dash_end": dash_end,
                "line": text.count("\n", 0, dash_at) + 1,
                "token_start": token_start,
                "token_end": token_end,
                "left_word": left_word,
                "right_word": right_word,
                "original": text[token_start:token_end],
            })
        i = 0
        while i < len(candidates):
            if (i + 1 < len(candidates)
                    and Dashes._aside(text, candidates[i], candidates[i + 1])):
                original, suggested = Dashes._with_commas(
                    text, candidates[i], candidates[i + 1])
                found.append(
                    f"line {candidates[i]['line']}: '{original}' -> consider "
                    f"'{suggested}'")
                i += 2
                continue
            found.append(
                f"line {candidates[i]['line']}: dash in "
                f"'{candidates[i]['original']}' -> "
                "try a comma, a colon or a new sentence")
            i += 1
        return found


def _inflect(base: str, suffix: str) -> str:
    if suffix == "ing":
        return (base[:-1] if base.endswith("e") and not base.endswith("ee")
                else base) + "ing"
    if suffix == "ed":
        return base + ("d" if base.endswith("e") else "ed")
    if suffix in ("s", "es"):
        return base + ("es" if base.endswith(("s", "sh", "ch", "x", "z"))
                       else "s")
    return base


def _options(word: str) -> list[str]:
    """WordNet alternatives for a watchlist word, inflected like WORD."""
    from nltk.corpus import wordnet as wn

    low = word.lower()
    for suffix in ("",) + _SUFFIXES:
        if not low.endswith(suffix):
            continue
        for pos in "va":
            base = wn.morphy(low, pos)
            if WATCHLIST.get(base) != pos:
                continue
            if (_inflect(base, suffix) if suffix else base) != low:
                continue
            names = [n for n in wn.synsets(base, pos)[0].lemma_names()
                     if n != base and n.isalpha()]
            return [_inflect(n, suffix) if suffix else n for n in names]
    return []


def _segments(text: str):
    """(start, end, protected) spans covering TEXT in order.

    Code and LaTeX are found over the whole text and merged, so a code span
    inside $maths$ or a \\command{} cannot cut the outer span short.
    """
    found = sorted(_code_spans(text)
                   + _latex_spans(text))
    kept: list[list[int]] = []
    for a, b in found:
        if kept and a < kept[-1][1]:
            kept[-1][1] = max(kept[-1][1], b)
        else:
            kept.append([a, b])
    pos = 0
    for a, b in kept:
        yield pos, a, False
        yield a, b, True
        pos = b
    yield pos, len(text), False


def _plain(text: str) -> str:
    return PhraseBook.apply(text)


def rewrite(text: str) -> str:
    """The text with stock phrases swapped. Same input, same output."""
    return "".join(text[a:b] if kept else _plain(text[a:b])
                   for a, b, kept in _segments(text))


def suggestions(text: str, synonyms: bool = False) -> list[str]:
    """One line per stock opener to consider deleting, per connective
    swap, per dash that may be a clause break and, with SYNONYMS, per
    watchlist word with WordNet alternatives. Nothing is applied."""
    found = []
    quoted = Quotes.spans(text)
    for a, b, kept in _segments(text):
        if kept:
            continue
        for opener in OPENERS:
            for m in re.finditer(r"(?<![\w'])" + re.escape(opener)
                                 + r"(?![\w'])", text[a:b], re.I):
                line = text.count("\n", 0, a + m.start()) + 1
                found.append(f"line {line}: consider deleting "
                             f"'{m.group(0)}'")
        found.extend(PhraseBook.suggestions(text, a, b, quoted))
        found.extend(Dashes.suggestions(text, a, b, quoted))
        if not synonyms:
            continue
        for m in re.finditer(r"[A-Za-z]+", text[a:b]):
            options = _options(m.group(0))
            if options:
                line = text.count("\n", 0, a + m.start()) + 1
                found.append(f"line {line}: '{m.group(0)}' -> consider "
                             + " / ".join(options))
    return sorted(found, key=lambda f: int(f.split(":")[0][5:]))


def changes(before: str, after: str) -> list[str]:
    """One line per edit, numbered by its line in BEFORE.

    Compared line by line, not as one stream: a rewrite never adds or
    removes a line, and a whole-text diff pairs a repeated sentence with the
    wrong copy of itself.
    """
    found = []
    for line, (old_line, new_line) in enumerate(
            zip(before.split("\n"), after.split("\n")), 1):
        a, b = old_line.split(), new_line.split()
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(
                None, a, b, autojunk=False).get_opcodes():
            if op != "equal":
                found.append(f"line {line}: '{' '.join(a[i1:i2])}' -> "
                             f"'{' '.join(b[j1:j2])}'")
    return found


def main(argv: list[str]) -> int:
    import argparse

    from .tells import policy, tells, unlike_you

    ap = argparse.ArgumentParser(prog="python -m studybuddy.rewrite")
    ap.add_argument("file")
    ap.add_argument("--synonyms", action="store_true")
    ap.add_argument("--course", help="course code, e.g. FYWR-1020")
    ap.add_argument("--voice", help="a file of your own writing")
    args = ap.parse_args(argv)
    with open(args.file, encoding="utf-8") as f:
        before = f.read()
    banner = policy(before, course=args.course)
    if banner:
        print("\n".join(banner) + "\n")
    after = rewrite(before)
    print(after, end="" if after.endswith("\n") else "\n")
    sections = [("change(s)", [f"{n}. {e}" for n, e in
                               enumerate(changes(before, after), 1)]),
                ("suggestion(s), not applied",
                 suggestions(after, synonyms=args.synonyms)),
                ("tell(s) to rewrite yourself", tells(before))]
    if args.voice:
        with open(args.voice, encoding="utf-8") as f:
            sections.append(("sentence(s) least like you",
                             unlike_you(before, f.read())))
    for name, lines in sections:
        print(f"\n--- {len(lines)} {name} ---")
        for line in lines:
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
