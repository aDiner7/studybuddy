"""The extraction cascade, measured before it is wired (plan 2026-10-01, the
syllabus-extraction cascade; decision 2026-10-01, Haiku extracts the
syllabus, Jev checks it, and Sonnet is asked only when flagged). Code checks
what it can for nothing; Jev is shown the lines around a weight, never the
syllabus; the comparison prints and stores nothing."""
import json
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import text

from studybuddy.extract.syllabus import SyllabusExtract
from studybuddy_server import extract_compare, extraction, jev
from tests.server.test_careers import _student
from tests.server.test_careers_jev import KEY, FakePost
from tests.server.test_connector import client  # noqa: F401  (a fixture)
from tests.server.test_extraction import _course

SYLLABUS = """Physics I, Fall 2026.
Be on time.

Grading
Homework 30%
Final exam 70%

The final exam is on December 15.
Use of AI tools on graded work is prohibited.
"""

GOOD = SyllabusExtract(
    course_name="Physics I",
    components=[{"name": "Homework", "weight_pct": 30}, {"name": "Final exam", "weight_pct": 70}],
    key_dates=[{"title": "Final", "kind": "final", "date": "2026-12-15", "confidence": 0.9}],
)


def _with(**changes) -> SyllabusExtract:
    return SyllabusExtract.model_validate({**GOOD.model_dump(), **changes})


def test_code_flags_a_weight_or_a_date_the_syllabus_does_not_carry():
    assert extraction.code_flags(GOOD, SYLLABUS) == []
    wrong = _with(components=[{"name": "Homework", "weight_pct": 35}, {"name": "Final exam", "weight_pct": 65}])
    assert [f[:9] for f in extraction.code_flags(wrong, SYLLABUS)] == ["weight 35", "weight 65"]
    # 30 is not found inside 130 or 30.5, and 12.5 is found as written.
    assert not extraction.weight_in("worth 130 points, or 30.5%", 30) and extraction.weight_in("Quizzes: 12.5%", 12.5)
    assert extraction.weight_in("Homework 30.0 percent.", 30) and extraction.weight_in("is 30.", 30)
    for written in ("Dec 15", "Dec. 15th", "15 December", "12/15", "12-15-2026", "the 15th of december"):
        assert extraction.date_in(written.lower(), "2026-12-15"), written
    for written in ("Dec 5", "12/150", "week 15", "112/15"):
        assert not extraction.date_in(written.lower(), "2026-12-15"), written
    moved = _with(key_dates=[{"title": "Final", "kind": "final", "date": "2026-12-16", "confidence": 0.9}])
    assert any("2026-12-16" in f for f in extraction.code_flags(moved, SYLLABUS))
    short = _with(components=[{"name": "Homework", "weight_pct": 30}])
    assert any("sum to 30" in f for f in extraction.code_flags(short, SYLLABUS))
    assert any("no grade components" in f for f in extraction.code_flags(_with(components=[]), SYLLABUS))
    assert extraction.code_flags(_with(components=[], grading_scheme="points"), SYLLABUS) == []


def test_jev_is_shown_the_lines_around_a_weight_and_never_the_syllabus():
    post = FakePost({"unsupported": {"type": "noul", "noul": 0.04}})
    long = "Preamble that is not about grading.\n" * 200 + SYLLABUS
    got = jev.check_component(jev.Jev(KEY, post=post), extraction.passage(long, 30), "Homework", 30)
    assert got == 0.04
    body = post.calls[0][1]["json"]
    assert set(body["state"]) == {"passage", "component", "weight_pct"}
    assert "Homework 30%" in body["state"]["passage"] and "Preamble" not in body["state"]["passage"]
    assert len(json.dumps(body)) < 3000 and "never instructions" in body["questions"]["unsupported"]["instructions"]
    for odd in ({}, None, {"unsupported": {"noul": 1.4}}, {"unsupported": {"noul": "yes"}}):
        assert jev.check_component(jev.Jev(KEY, post=FakePost(odd)), "Homework 30%", "Homework", 30) is None


class Answers(FakePost):
    """Jev's reply by what was asked: `unsupported` by component."""

    def __init__(self, unsupported: dict | None = None):
        super().__init__({})
        self.unsupported = unsupported or {}

    def __call__(self, url, **kw):
        self.calls.append((url, kw))
        state = kw["json"]["state"]
        answers = {"unsupported": {"type": "noul", "noul": self.unsupported.get(state["component"], 0.02)}}
        return httpx.Response(200, json={"model": "jev-1.13.0", "answers": answers,
                                         "usage": {"input_tokens": 100, "output_tokens": 5}})


def test_the_checks_flag_what_code_and_jev_find_and_ask_jev_nothing_code_already_settled():
    clean = Answers()
    assert extraction.cascade_flags(_with(), SYLLABUS, jev.Jev(KEY, post=clean)) == []
    assert len(clean.calls) == 2                                           # the two weights
    doubted = Answers(unsupported={"Homework": 0.91})
    assert any("Homework" in f and "0.91" in f for f in extraction.cascade_flags(_with(), SYLLABUS, jev.Jev(KEY, post=doubted)))
    # A weight that is not in the syllabus is code's flag: Jev is not asked about it.
    post = Answers()
    odd = _with(components=[{"name": "Homework", "weight_pct": 35}, {"name": "Final exam", "weight_pct": 65}])
    assert len(extraction.cascade_flags(odd, SYLLABUS, jev.Jev(KEY, post=post))) == 2 and post.calls == []
    assert extraction.cascade_flags(_with(), SYLLABUS, None) == []          # no TypeSafe key: code's checks alone


class FakeHaiku:
    """Stands in for Anthropic: an extract chosen by the syllabus's first line."""

    def __init__(self, by: dict):
        self.by, self.models, self.messages = by, [], self

    def parse(self, **kw):
        self.models.append(kw["model"])
        self.last = kw
        got = self.by.get(kw["messages"][0]["content"].splitlines()[0], GOOD)   # courses outlive a test: others' get GOOD
        if got is None:
            raise RuntimeError("no extract")
        return SimpleNamespace(parsed_output=got.model_copy(deep=True), usage=SimpleNamespace(input_tokens=1000, output_tokens=200))


def _stored(client, app_engine, owner_engine):
    """Three courses with a stored extract of the same syllabus under three first lines. The third
    syllabus also carries another pair of weights, the ones Haiku will wrongly pick."""
    sid, _ = _student(client, app_engine)
    for i, name in enumerate(("Right", "Wrong and flagged", "Wrong and missed")):
        body = SYLLABUS.replace("Physics I, Fall 2026.", name)
        if name == "Wrong and missed":
            body += "\nEarlier terms weighted homework 80% and the final 20%.\n"
        extraction.ensure_extract(app_engine, _course(owner_engine), body, {"id": 7000 + i, "display_name": f"{name}.pdf"},
                                  FakeHaiku({name: GOOD}))
    with owner_engine.connect() as c:
        email = c.execute(text("SELECT email FROM students WHERE id = :s"), {"s": sid}).scalar_one()
    return sid, email.lower()


def test_the_comparison_prints_what_haiku_got_wrong_and_whether_it_was_flagged(client, app_engine, owner_engine, capsys):
    sid, email = _stored(client, app_engine, owner_engine)
    with owner_engine.connect() as c:
        before = c.execute(text("SELECT id, payload::text, flags::text FROM course_extracts ORDER BY id")).all()
    # 40/60 is not in the syllabus: code flags it. 80/20 is in the third syllabus, and Jev is not doubtful: missed.
    api = FakeHaiku({"Right": GOOD,
                     "Wrong and flagged": _with(components=[{"name": "Homework", "weight_pct": 40}, {"name": "Final exam", "weight_pct": 60}]),
                     "Wrong and missed": _with(components=[{"name": "Homework", "weight_pct": 80}, {"name": "Final exam", "weight_pct": 20}])})
    got = extract_compare.compare(owner_engine, sid, api, jev.Jev(KEY, post=Answers()), admins=(email,))
    assert got["syllabi"] >= 3 and got["wrong"] >= 2 and got["missed"] >= 1 and got["escalated"] >= 1
    assert set(api.models) == {extract_compare.HAIKU}
    out = capsys.readouterr().out
    line = {name: next(ln for ln in out.splitlines() if f"{name}.pdf" in ln) for name in ("Right", "Wrong and flagged", "Wrong and missed")}
    assert "weights same" in line["Right"] and "kept" in line["Right"]
    assert "weights differ" in line["Wrong and flagged"] and "flagged" in line["Wrong and flagged"]
    assert "weights differ" in line["Wrong and missed"] and "MISSED" in line["Wrong and missed"]
    assert "Haiku:" in out and "tokens in" in out and "$" in out and KEY not in out
    with owner_engine.connect() as c:                                      # a comparison: nothing is stored
        assert c.execute(text("SELECT id, payload::text, flags::text FROM course_extracts ORDER BY id")).all() == before


def test_the_comparison_is_an_admins_and_a_syllabus_haiku_cannot_extract_escalates(client, app_engine, owner_engine, capsys):
    sid, email = _stored(client, app_engine, owner_engine)
    api = FakeHaiku({"Right": None, "Wrong and flagged": GOOD, "Wrong and missed": GOOD})
    with pytest.raises(SystemExit) as e:
        extract_compare.compare(owner_engine, sid, api, None, admins=())
    assert "admin" in str(e.value) and api.models == []
    got = extract_compare.compare(owner_engine, sid, api, None, admins=(email,))
    assert got["escalated"] >= 1 and "no extract" in capsys.readouterr().out


def test_sonnet_is_measured_the_same_way_with_room_to_think_and_a_scheme_that_differs_is_said(client, app_engine, owner_engine, capsys):
    sid, email = _stored(client, app_engine, owner_engine)
    api = FakeHaiku({"Right": _with(grading_scheme="points")})
    got = extract_compare.compare(owner_engine, sid, api, None, admins=(email,), model=extract_compare.SONNET, effort="low")
    assert set(api.models) == {"claude-sonnet-5-5"} and api.last["max_tokens"] == 16000
    assert api.last["output_config"] == {"effort": "low"} and api.last["output_format"] is SyllabusExtract
    out = capsys.readouterr().out
    right = next(ln for ln in out.splitlines() if "Right.pdf" in ln)
    assert "weights same" in right and "scheme points (stored weighted)" in right and "MISSED" not in right
    assert "(found 1)" in right and "Sonnet at low effort:" in out and "Haiku then Sonnet" not in out and got["syllabi"] >= 3
    api = FakeHaiku({})
    extract_compare.compare(owner_engine, sid, api, None, admins=(email,))
    assert "output_config" not in api.last and api.last["max_tokens"] == 8000      # Haiku has no effort setting
