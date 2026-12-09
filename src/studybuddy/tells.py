"""Point at what makes a draft read as machine-written; write nothing.

Three things, each line-numbered and phrased as an instruction, so the
rewrite stays Ari's: the course's AI policy, quoted from the brief or the
syllabus extract; the sentence-shape tells from the humanize skill (Tier 1
and 2); and, given a sample of his own writing, the sentences furthest from
it. Like the Harper proofreader, a checker that writes nothing applies even
in a course whose policy forbids AI drafts.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from .rewrite import _segments

EXTRACTS = Path(__file__).resolve().parents[2] / "data" / "extracts"

MEANING = {
    "FULL": "AI use is allowed here: disclose it the way the syllabus asks.",
    "ASSIST": "AI may help here, but the writing handed in must be yours.",
    "UNKNOWN": ("StudyBuddy could not find this course's AI policy: check the "
                "syllabus. Until you do, treat it as barring AI and hand in "
                "your own sentences."),
    "CHECK": ("This course bars an app from writing any part of the work: hand "
              "in your own sentences, and use the notes below as notes, not "
              "as text to edit."),
}

# Within one paragraph, newlines included: a sentence wrapped across lines
# is one sentence. Every match reaches punctuation or the paragraph's end,
# so a long unpunctuated line costs one pass, not a backtrack per start.
_SENTENCE = re.compile(r"[^.!?]+(?:[.!?]+[\"'”’*)]*)?")
_WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*")
# Gerunds that are nouns, so ", every morning." is no trailing clause.
_ING_NOUNS = {"morning", "evening", "nothing", "something", "anything",
              "everything", "thing", "during", "ceiling", "building",
              "wedding", "spring", "string", "king", "ring", "sibling",
              # prepositions, not clauses
              "including", "regarding", "according", "concerning",
              "following", "considering", "excluding"}
_RETRACT = ("however,", "that said,", "even so,", "still,")
_EXPLAIN = ("this meant", "that meant", "in other words", "i realized",
            "it was then", "this is why", "that is why", "what this shows")
# "crucial" and "nuanced" are ordinary academic words. A bare
# "landscape" is a place; the stock metaphor is matched on its own.
_INFLATED = {"pivotal", "testament", "tapestry", "enduring", "vibrant",
             "profound", "profoundly", "delve", "underscore", "underscores",
             "showcase", "showcases", "foster", "fosters", "transformative",
             "realm", "intricate", "multifaceted", "invaluable", "unwavering",
             "resonate", "resonates"}
_LANDSCAPE = re.compile(
    r"\b(?:digital|political|economic|competitive|evolving|ever-evolving|"
    r"ever-changing|regulatory|technological|educational|academic|media|"
    r"business|global)\s+(landscape)\b"
    r"|\b(landscape) of (?:higher education|innovation|technology|"
    r"artificial intelligence|healthcare|finance|the industry)\b", re.I)
_COPULA = re.compile(r"\b(serves as|stands as|functions as|boasts)\b", re.I)
# Bare "rather than" and bare "not only" are ordinary English. The tell
# is the reversal, "not X, but Y".
_NOT_BUT = re.compile(r"\bnot (?:just |only |merely )?[^,.;]{1,40}, but\b",
                      re.I)
# A short left-hand side that is still a punchline, not a term.
_DRAMATIC = frozenset("""catch truth result problem issue twist reality point
answer kicker upshot secret trick difference takeaway thing key verdict
outcome surprise revelation irony punchline fact news rub snag hitch clincher
gist crux lesson insight story reason question""".split())
_PUNCH = frozenset("""key real hard simple plain actual bigger main only end
net""".split())
_ALWAYS_DRAMATIC = frozenset("""catch kicker upshot takeaway punchline
clincher""".split())
_LEADING = frozenset("""in on at by for with from as if when while because
although and but or so then here there this that to into over under about
after before during without within across among between upon of""".split())
_PRONOUNS = frozenset("""i we he she they it you me us them him her my our
your his their""".split())
_FINITE = frozenset("""is are was were be been being has have had do does did
here's here’s that's that’s it's it’s there's there’s what's what’s she's
he's they're i'm seems seemed appears appeared becomes became remains
remained says said tells told asks asked writes wrote goes went comes came
gets got makes made takes took gives gave finds found feels felt looks
looked knows knew thinks thought wants wanted tries tried starts started
happens happened fails failed works worked shows showed reveals revealed
keeps kept leaves sees saw runs ran calls called uses used needs
needed helps helped begins began ends ended turns turned follows followed
includes included provides provided requires required suggests suggested
explains explained describes described argues argued claims claimed
""".split())
_STOP = set("""a an the and or but if of to in on at by for with from as is was
were be been am are it its this that these those i me my we our you your he
him his she her they them their not no so than then there here what which who
when where why how all any some very just only also too into out up down over
had has have do did does would could should will can may might must""".split())

# Everyday words a short sample of someone's writing will not happen to
# contain. They weigh nothing: "because" is not a voice mismatch.
_COMMON = frozenset("""
about above across after again against ago almost along already also although
always among another any anyone anything around away back because before
behind being below beside besides between both came cannot come coming could
day days did does doing done down during each early enough even ever every
everyone everything few find first five four from further get getting give
given go going gone good got great half hand having here home hour hours into
just keep kept kind knew know known last late later least leave left less let
like liked little long look looked lot made make many might more most much
must near never new next night nothing now off often old once one only onto
other others our out over own part people person place put quite rather
really right said same say says see seemed seen should since small some
someone something still such take taken tell than them then there these they
thing things think this those though through time today together too took two
under until upon very want wanted way went were what when where which while
who why will with within without would yes yet your able act add added asked
available became become began begin believe best better bit bring brought
build called car care certain change child children city close closed company
country couple decided different door easy end ended face far feel feeling
felt field fine free friend friends full fun game gave general girl group
grow happened hard head heard help high hold hope house job kid kids large
learn learned life light line live lived local lost love loved lower man
maybe mean men mind moment money month months morning move moved name need
needed number office open opened order outside party past pay per phone plan
play played present probably quick ready real rest room run school second
set several short show showed side six soon sorry sound sounds speak spend
spent start started stay stayed stop stopped strong student stuff sure talk
talked third thought true try turn turned understand use used using usually
wait waited walk walked watch watched water week weeks well whether whole
whose wife window wish word words work worked working world write wrote wrong
year years young yourself afternoon rain read happens inside
class classes cold really actually bus train lab
""".split())

# Ordinary school words. They count a little toward the score and are never
# listed as words the student does not use.
_FAMILIAR = frozenset("""
analysis argument author book case chapter character claim concept context
course crucial data definition discussion economic education effect emotional
environment evidence example expectations experience factor function history
idea important individual information intellectual interest issue landscape
language level literature major meaning method model nuanced paper period
policy political position power practical process program public question
reading reason relationship research response result role science section
semester sense significant similar social structure student students study
subject support system technology term text theory throughout tradition
university value various view writing area community culture development
family government human member movement nature population production
specific standard state
""".split())
_NOTABLE = 0.75
# Count nouns for a repeated tell. A single hit keeps the singular label
# above; these are only for "4 inflated words" and its siblings. The two
# pattern names that are not nouns ("not X but Y", "is/has avoided") take
# a real plural instead of a trailing s.
_PLURAL = {
    "list of three": "lists of three",
    "trailing -ing clause": "trailing -ing clauses",
    "not X but Y": "not X but Y reversals",
    "colon reveal": "colon reveals",
    "hedge-then-retract": "hedge-then-retracts",
    "explains the scene": "explanations of the scene",
    "inflated word": "inflated words",
    "is/has avoided": "is/has avoidances",
    "same-length run": "same-length runs",
}


class HumanTell:
    """Sentence-shape tells, with the ordinary sentences taken out.

    A paragraph that opens with "However," is a new point, not a
    retraction. "Note:" and a term being defined are not punchlines.
    "rather than" and a bare "not only" are ordinary English. The same
    kind of tell is counted once per paragraph.
    """

    @staticmethod
    def is_claim(sentence: str) -> bool:
        """A statement a later "However," could take back.

        A question does not assert the thing the next sentence retracts.
        """
        return not sentence.rstrip().endswith("?")

    @staticmethod
    def retracts(low: str, follows_claim: bool) -> bool:
        """Sentence-initial "However," counts only after a claim in the
        same paragraph. The other hedges still count on their own."""
        if low.startswith("however,"):
            return follows_claim
        return low.startswith(_RETRACT)

    @staticmethod
    def is_note(words: list[str]) -> bool:
        """'Note:' is a label, whatever words introduce it."""
        return bool(words) and words[-1].lower() in {"note", "notes", "nb"}

    @staticmethod
    def is_dramatic(lows: list[str]) -> bool:
        """'The catch' and 'key insight' set up a punchline. 'Boiling
        point' does not: the dramatic noun there is the term itself."""
        if any(word in _ALWAYS_DRAMATIC for word in lows):
            return True
        if lows[:2] == ["bottom", "line"]:
            return True
        if len(lows) >= 2 and lows[0] in {"the", "this", "that", "our"} \
                and any(word in _DRAMATIC for word in lows[1:]):
            return True
        return len(lows) >= 2 and lows[0] in _PUNCH and lows[1] in _DRAMATIC

    @staticmethod
    def is_definition(words: list[str]) -> bool:
        """A term being glossed: a short noun phrase, not a clause and
        not a punchline. 'Osmosis: plants ...' is one; 'The catch:
        nobody came' is the other."""
        if not 1 <= len(words) <= 4:
            return False
        lows = [word.lower() for word in words]
        if HumanTell.is_dramatic(lows):
            return False
        if lows[0] in _LEADING or any(word in _PRONOUNS for word in lows):
            return False
        if any(word in _FINITE for word in lows):
            return False
        return True

    @staticmethod
    def colon_snippet(sentence: str) -> str | None:
        """The left-hand side when the colon is a reveal."""
        if ":" not in sentence or re.search(r"\d:\d", sentence):
            return None
        left = sentence.split(":", 1)[0]
        words = _words(left)
        if not 1 <= len(words) <= 6:
            return None
        if HumanTell.is_note(words) or HumanTell.is_definition(words):
            return None
        return left + ":"

    @staticmethod
    def not_but(sentence: str) -> str | None:
        found = _NOT_BUT.search(sentence)
        return found.group(0) if found else None

    @staticmethod
    def inflated(sentence: str) -> list[str]:
        found = [word for word in _words(sentence)
                 if word.lower() in _INFLATED]
        for match in _LANDSCAPE.finditer(sentence):
            found.append(match.group(1) or match.group(2))
        return found

    @staticmethod
    def plural(kind: str) -> str:
        """The kind as a count noun. Missing kinds fail loudly."""
        return _PLURAL[kind]

    @staticmethod
    def format(lines: list[int], kind: str, snippets: list[str],
               fix: str) -> str:
        """'line N: kind: 'snippet'' for one hit. Several read
        'line N: 4 inflated words: ...' or, across lines, 'lines N-M: ...'."""
        count = len(snippets)
        first, last = min(lines), max(lines)
        where = f"line {first}" if first == last else f"lines {first}-{last}"
        label = kind if count == 1 else f"{count} {HumanTell.plural(kind)}"
        shown = ", ".join(f"'{snippet}'" for snippet in snippets[:4])
        return f"{where}: {label}: {shown} -> {fix}"

    @staticmethod
    def collapse(hits: list[tuple[int, int, str, str, str]]) -> list[str]:
        """One line per kind per paragraph.

        A same-length run keeps its own line: the instruction names that
        run's lengths, and folding a second run would hide them.
        """
        groups: dict[tuple, list] = {}
        order: list[tuple] = []
        for para, line, kind, snippet, fix in hits:
            key: tuple = (para, kind, len(order)) if kind == "same-length run" \
                else (para, kind)
            if key not in groups:
                groups[key] = [kind, fix, [], []]
                order.append(key)
            groups[key][2].append(snippet)
            groups[key][3].append(line)
        found = []
        for key in order:
            kind, fix, snippets, lines = groups[key]
            found.append((min(lines),
                          HumanTell.format(lines, kind, snippets, fix)))
        return [text for _, text in sorted(found, key=lambda item: item[0])]

    @staticmethod
    def find(text: str) -> list[str]:
        """One line per tell: 'line N: kind: 'snippet' -> instruction'.

        Several of one kind in a paragraph share a line, counted in words.
        """
        hits: list[tuple[int, int, str, str, str]] = []
        sentences = _sentences(text)
        follows_claim = False
        prev_para = -1

        def add(para: int, line: int, kind: str, snippet: str, fix: str) -> None:
            hits.append((para, line, kind, snippet, fix))

        for line, sentence, para in sentences:
            low = sentence.lower()
            if _three(sentence):
                add(para, line, "list of three", sentence[:60],
                    "cut one item, or make one of them specific")
            match = re.search(r",\s+([A-Za-z]+ing)\b[^,;:]*[.!?][\"'”’*)]*$",
                              sentence)
            if match and match.group(1).lower() not in _ING_NOUNS:
                add(para, line, "trailing -ing clause", match.group(0)[2:42],
                    "make it its own sentence, or cut it")
            found = HumanTell.not_but(sentence)
            if found:
                add(para, line, "not X but Y", found,
                    "say the positive thing plainly")
            snippet = HumanTell.colon_snippet(sentence)
            if snippet:
                add(para, line, "colon reveal", snippet,
                    "write it as one plain sentence")
            if HumanTell.retracts(low, follows_claim and prev_para == para):
                add(para, line, "hedge-then-retract", sentence[:40],
                    "keep the claim or drop it; don't take it half back")
            if low.startswith(_EXPLAIN):
                add(para, line, "explains the scene", sentence[:40],
                    "cut it if the scene already shows this")
            for word in HumanTell.inflated(sentence):
                add(para, line, "inflated word", word, "say the plain thing")
            copula = _COPULA.search(sentence)
            if copula:
                add(para, line, "is/has avoided", copula.group(0),
                    "use 'is' or 'has'")
            follows_claim = HumanTell.is_claim(sentence)
            prev_para = para

        # Three or more sentences in a row, each at least 8 words, within 5
        # words of one another: the rhythm a model settles into.
        lengths = [len(_words(sentence)) for _, sentence, _ in sentences]
        index = 0
        while index < len(sentences):
            end, lo, hi = index, lengths[index], lengths[index]
            while end + 1 < len(sentences) \
                    and sentences[end + 1][2] == sentences[index][2]:
                lo = min(lo, lengths[end + 1])
                hi = max(hi, lengths[end + 1])
                if lo < 8 or hi - lo > 5:
                    break
                end += 1
            if end - index >= 2:
                run = lengths[index:end + 1]
                add(sentences[index][2], sentences[index][0], "same-length run",
                    sentences[index][1][:40],
                    f"{end - index + 1} sentences of {min(run)}-{max(run)} "
                    "words: merge two or cut one short")
                index = end + 1
            else:
                index += 1
        return HumanTell.collapse(hits)


class Voice:
    """How far a draft sentence sits from the student's own writing.

    A word everyone uses weighs nothing, so a short sample does not make
    "because" look alien. A word the assignment brief already uses is the
    course's term, not a voice mismatch.
    """

    @staticmethod
    def commonness(word: str) -> float:
        """0 is a word everyone writes. 1 is worth naming if it is not theirs."""
        lowered = word.lower()
        if lowered in _STOP or lowered in _COMMON:
            return 0.0
        if lowered in _FAMILIAR:
            return 0.25
        return 1.0

    @staticmethod
    def brief_terms(text: str) -> set[str]:
        """Words above the Draft heading, lowercased.

        A file with no Draft heading is all draft: nothing in it is a
        brief term, or every word would excuse itself.
        """
        draft = re.search(r"^## Draft[ \t]*\r?$", text, re.M)
        if not draft:
            return set()
        return {word.lower() for word in _words(text[:draft.start()])
                if len(word) > 3}

    @staticmethod
    def known(word: str, vocab: set[str]) -> bool:
        """True when WORD, or an obvious plural of it, is already in play."""
        lowered = word.lower()
        if lowered in vocab:
            return True
        if len(lowered) <= 4:
            return False
        forms = [lowered + "s", lowered + "es"]
        if lowered.endswith("y"):
            forms.append(lowered[:-1] + "ies")
        if lowered.endswith("ies") and len(lowered) > 5:
            forms.append(lowered[:-3] + "y")
        if lowered.endswith("es") and len(lowered) > 4:
            forms.append(lowered[:-2])
        if lowered.endswith("s"):
            forms.append(lowered[:-1])
        return any(form in vocab for form in forms)

    @staticmethod
    def unlike(text: str, sample: str, n: int = 10) -> list[str]:
        """The N draft sentences furthest from SAMPLE. Most unlike first."""
        lengths = [len(_words(sentence)) for _, sentence, _ in _sentences(sample)] \
            or [1]
        mean = sum(lengths) / len(lengths)
        sd = max(1.0, math.sqrt(sum((length - mean) ** 2 for length in lengths)
                                / len(lengths)))
        vocab = {word.lower() for word in _words(sample)}
        vocab |= Voice.brief_terms(text)
        scored = []
        for line, sentence, _ in _sentences(text):
            words = _words(sentence)
            content = [word for word in words
                       if len(word) > 3 and word.lower() not in _STOP]
            new = [word for word in content if not Voice.known(word, vocab)]
            notable = [word for word in new if Voice.commonness(word) >= _NOTABLE]
            z = abs(len(words) - mean) / sd
            distinct = sum(Voice.commonness(word) for word in new) \
                / max(1, len(content))
            reasons = []
            if z >= 1.5:
                reasons.append(f"{len(words)} words; yours average {mean:.0f}")
            if notable:
                shown = list(dict.fromkeys(word.lower() for word in notable))[:4]
                reasons.append("words you don't use: " + ", ".join(shown))
            if reasons:
                scored.append((-(z + 3 * distinct), line,
                               f"line {line}: '{sentence[:50]}' -> "
                               + "; ".join(reasons)))
        return [line for _, _, line in sorted(scored)[:n]]


def _prose(text: str) -> str:
    """TEXT with code, LaTeX, [bracketed notes to self] and a brief's
    non-draft sections blanked out, newlines kept so line numbers still
    match the file."""
    keep = list(text)
    # Markdown headings: structure, not prose, and a boundary for the
    # sentence after them.
    for m in re.finditer(r"^[ \t]{0,3}#{1,6}[ \t].*$", text, re.M):
        for i in range(m.start(), m.end()):
            if keep[i] not in "\r\n":
                keep[i] = " "
    for m in re.finditer(r"\[[^\]]{0,2000}\]", text):
        for i in range(m.start(), m.end()):
            if keep[i] != "\n":
                keep[i] = " "
    draft = re.search(r"^## Draft[ \t]*\r?$", text, re.M)
    if draft:
        for i in range(draft.end()):
            if keep[i] != "\n":
                keep[i] = " "
    for a, b, kept in _segments(text):
        if kept:
            for i in range(a, b):
                if keep[i] != "\n":
                    keep[i] = " "
    return "".join(keep)


def _sentences(text: str) -> list[tuple[int, str, int]]:
    """(line, sentence, paragraph index) for each sentence in the prose."""
    found, prose = [], _prose(text)
    seen_at, line = 0, 1
    for p, para in enumerate(re.finditer(r"(?:[^\n]|\n(?![ \t\r]*\n))+",
                                         prose)):
        for m in _SENTENCE.finditer(para.group(0)):
            s = " ".join(m.group(0).split())
            if _WORD.search(s):
                at = para.start() + m.start() + (len(m.group(0))
                                                 - len(m.group(0).lstrip()))
                # Offsets only grow, so count newlines since the last one.
                line += text.count("\n", seen_at, at)
                seen_at = at
                found.append((line, s, p))
    return found


def _words(s: str) -> list[str]:
    return _WORD.findall(s)


def _three(s: str) -> bool:
    """Exactly three comma-separated items: two commas, a short middle item,
    and a last item that opens with 'and'/'or' or with the same word as the
    middle ('the team, the city, the chance'). Four items is a real list;
    'Then, after class, I left' is not one."""
    chunks = re.split(r",\s+", s.rstrip(".!?\"'”’*)"))
    if len(chunks) != 3 or len(_words(chunks[1])) > 6:
        return False
    mid, last = _words(chunks[1]), _words(chunks[2])
    return bool(last) and (last[0].lower() in ("and", "or")
                           or (bool(mid) and mid[0].lower() == last[0].lower()))


def tells(text: str) -> list[str]:
    """One line per tell: 'line N: kind: 'snippet' -> instruction'.

    Several of one kind in a paragraph share a line: 'line N: 4 inflated
    words: ...' or, when they are not all on that line, 'lines N-M: ...'.
    """
    return HumanTell.find(text)


def policy(text: str, course: str | None = None,
           extracts: Path | None = None) -> list[str]:
    """The banner: the course's AI mode, its syllabus sentence, and what the
    mode asks of the draft. From the brief if TEXT is one, else from
    COURSE's syllabus extract. Empty when neither says."""
    mode, quote, note = None, [], ""
    m = re.search(r"^## AI policy for this course\s*$(.*?)(?=^## |\Z)",
                  text, re.M | re.S)
    if m:
        section = m.group(1)
        found = re.search(r"\*\*Mode: (\w+)\*\*", section)
        mode = found.group(1) if found else "UNKNOWN"
        quote = [line.strip() for line in section.splitlines()
                 if line.strip().startswith(">")]
    elif course:
        path = Path(extracts or EXTRACTS) / f"{course}.json"
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            mode = data.get("ai_policy_mode") or "UNKNOWN"
            if data.get("ai_policy_quote"):
                quote = ["> " + data["ai_policy_quote"]]
        else:
            mode, note = "UNKNOWN", f" (no extract for {course})"
    if mode is None:
        return []
    return [f"AI policy: {mode}{note}", *quote,
            MEANING.get(mode, MEANING["UNKNOWN"])]


def unlike_you(text: str, sample: str, n: int = 10) -> list[str]:
    """The N draft sentences furthest from SAMPLE, the student's own writing.

    Sentence length still counts. A common word weighs nothing, and a term
    the assignment brief already uses is not a mismatch. Most unlike first.
    """
    return Voice.unlike(text, sample, n)
