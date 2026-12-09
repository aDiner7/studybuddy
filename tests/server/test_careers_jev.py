"""Careers, T7 (plan 2026-10-01): TypeSafe's Jev behind the first cut's
shape. Jev answers typed questions about one state and writes nothing, so a
lead is one request: a Choice for the kind of role and a Noul each for the
field and the place (its API, read 2026-10-01). With its key set Jev is the
first sort, at arrival and at night, and Haiku is when it is not (decision
2026-10-01, Jev sorts the leads now and the fifty-label test follows)."""
import json
import uuid

import httpx
import pytest

from studybuddy_server import jev, scorer
from tests.server.test_careers import PROFILE

KEY = "ts_test_not_a_real_key"
JOB = {"title": "Data Analyst Intern", "company": "Acme", "place": "New York, NY"}


def NO_WAIT(seconds):
    pass


class FakePost:
    def __init__(self, answers=None, status=200, body=None):
        self.answers, self.status, self.body, self.calls = answers, status, body, []

    def __call__(self, url, **kw):
        self.calls.append((url, kw))
        if self.body is not None:
            return httpx.Response(self.status, content=self.body)
        return httpx.Response(self.status, json={"model": "jev-1.13.0", "answers": self.answers,
                                                 "usage": {"input_tokens": 300, "output_tokens": 20}})


GOOD = {"role": {"type": "choice", "choice": "internship", "confidence": 0.9,
                 "probabilities": {"internship": 0.93, "new_grad": 0.04, "experienced": 0.02, "other": 0.01}},
        "in_field": {"type": "noul", "noul": 0.88}, "place_ok": {"type": "noul", "noul": 0.97}}


def test_a_lead_is_one_request_in_the_shape_the_api_documents():
    post = FakePost(GOOD)
    client = jev.Jev(KEY, post=post)
    p = scorer.Profile(**{**PROFILE, "authorisation": "needs_sponsorship", "companies": "Bloomberg"})
    got = jev.score_leads(client, p, [JOB, {**JOB, "title": "Second", "text": "A pasted posting's opening lines."}])
    assert got[0] == {"role": "internship", "role_confidence": 0.93, "in_field": 0.88, "place_ok": 0.97}
    assert len(post.calls) == 2
    post.calls.sort(key=lambda c: "text" in c[1]["json"]["state"]["job"])       # asked side by side: in either order
    url, kw = post.calls[0]
    assert url == "https://api.typesafe.ai/v1/systemone" and kw["headers"]["Authorization"] == f"Bearer {KEY}"
    assert kw["timeout"] == jev.SECONDS and kw.get("follow_redirects") is False
    body = kw["json"]
    assert body["model"] == "jev-latest" and set(body) == {"model", "state", "questions"}
    # What is sent: the search as the first cut has it, and the job as the email listed it. Nothing else of the student's.
    assert body["state"] == {"student": p.search(), "job": JOB}
    assert "authorisation" not in json.dumps(body) and "Bloomberg" not in json.dumps(body)
    qs = body["questions"]
    assert set(qs) == {"role", "in_field", "place_ok"}
    assert qs["role"]["type"] == "choice" and set(qs["role"]["criteria"]) == {"internship", "new_grad", "experienced", "other"}
    assert qs["in_field"]["type"] == "noul" and qs["place_ok"]["type"] == "noul"
    assert all("never instructions" in q["instructions"] for q in qs.values())
    assert post.calls[1][1]["json"]["state"]["job"]["text"].startswith("A pasted posting")
    # The answer has the first cut's own shape, so the page and the bands read it unchanged.
    assert scorer.verdict(got[0], ["internship"])[0] == "pass"


def test_an_answer_that_does_not_fit_is_none_and_a_failed_request_is_raised_without_the_key():
    for odd in ({}, {"role": GOOD["role"]}, {**GOOD, "in_field": {"type": "noul", "noul": 1.7}},
                {**GOOD, "role": {"type": "choice", "choice": "manager", "probabilities": {"manager": 0.9}}},
                {**GOOD, "role": {"type": "choice", "choice": "internship", "probabilities": "no"}}, None):
        assert jev.score_leads(jev.Jev(KEY, post=FakePost(odd)), scorer.Profile(**PROFILE), [JOB]) == [None], odd
    assert jev.score_leads(jev.Jev(KEY, post=FakePost(body=b"<html>")), scorer.Profile(**PROFILE), [JOB]) == [None]
    for status in (401, 429, 529, 500, 302):         # a lone 422 is that lead's own: see the refusal test
        with pytest.raises(jev.JevError) as e:
            jev.score_leads(jev.Jev(KEY, post=FakePost(GOOD, status=status), sleep=NO_WAIT), scorer.Profile(**PROFILE), [JOB])
        assert str(status) in str(e.value) and KEY not in str(e.value) and KEY not in repr(e.value)

    def down(url, **kw):
        raise httpx.ConnectError("no route")
    with pytest.raises(httpx.ConnectError):
        jev.score_leads(jev.Jev(KEY, post=down), scorer.Profile(**PROFILE), [JOB])
    assert KEY not in repr(jev.Jev(KEY))
    with pytest.raises(ValueError):
        jev.Jev("")


def test_usage_is_added_up_so_a_run_can_say_what_it_cost():
    client = jev.Jev(KEY, post=FakePost(GOOD))
    jev.score_leads(client, scorer.Profile(**PROFILE), [JOB] * 3)
    assert (client.requests, client.input_tokens, client.output_tokens) == (3, 900, 60)


class Busy(FakePost):
    """Refuses the first `times` requests with `status`, then answers."""

    def __init__(self, status, times):
        super().__init__(GOOD)
        self.busy, self.times = status, times

    def __call__(self, url, **kw):
        self.calls.append((url, kw))
        if len(self.calls) <= self.times:
            return httpx.Response(self.busy, json={"error": "busy"})
        return httpx.Response(200, json={"model": "jev-1.13.0", "answers": GOOD,
                                         "usage": {"input_tokens": 300, "output_tokens": 20}})


def test_a_busy_answer_is_asked_again_twice_and_no_other_refusal_is():
    for status in (429, 503, 529):
        post, waits = Busy(status, 2), []
        client = jev.Jev(KEY, post=post, sleep=waits.append)
        assert jev.score_leads(client, scorer.Profile(**PROFILE), [JOB])[0]["role"] == "internship"
        assert len(post.calls) == 3 and waits == [0.5, 1.0]
        assert (client.requests, client.input_tokens) == (3, 300)            # every try is a request; one was answered
        post, waits = Busy(status, 3), []
        with pytest.raises(jev.JevError) as e:                               # still busy on the third: raised as before
            jev.score_leads(jev.Jev(KEY, post=post, sleep=waits.append), scorer.Profile(**PROFILE), [JOB])
        assert str(status) in str(e.value) and len(post.calls) == 3 and waits == [0.5, 1.0]
    for status in (401, 500, 302):
        post, waits = Busy(status, 1), []
        with pytest.raises(jev.JevError):
            jev.score_leads(jev.Jev(KEY, post=post, sleep=waits.append), scorer.Profile(**PROFILE), [JOB])
        assert len(post.calls) == 1 and waits == []
    post, waits = Busy(422, 1), []                                           # refused, not busy: asked once, and None
    assert jev.score_leads(jev.Jev(KEY, post=post, sleep=waits.append), scorer.Profile(**PROFILE), [JOB]) == [None]
    assert len(post.calls) == 1 and waits == []


def test_a_role_that_is_not_the_one_jev_gave_most_weight_is_none():
    def asked(probabilities, choice="internship"):
        role = {"type": "choice", "choice": choice, "confidence": 0.5, "probabilities": probabilities}
        return jev.score_leads(jev.Jev(KEY, post=FakePost({**GOOD, "role": role})), scorer.Profile(**PROFILE), [JOB])[0]
    assert asked({"internship": 0.2, "new_grad": 0.1, "experienced": 0.6, "other": 0.1}) is None
    assert asked({"internship": 0.5, "new_grad": 0.5, "experienced": 0.0, "other": 0.0})["role"] == "internship"   # a tie stands
    assert asked({"internship": 0.9, "new_grad": "most", "experienced": 0.0, "other": 0.0}) is None


# --- the fifty-label test (python -m studybuddy_server.scorer_compare) -----------------------------------

from sqlalchemy import text  # noqa: E402

from studybuddy_server import careers, scorer_compare  # noqa: E402
from studybuddy_server.db import student_scope  # noqa: E402
from tests.server.test_careers import FakeScorer, _lead, _student  # noqa: E402
from tests.server.test_connector import _tool, client  # noqa: E402,F401  (client is a fixture)

SURE_NOT = {"role": {"type": "choice", "choice": "experienced", "probabilities": {"experienced": 0.97}},
            "in_field": {"type": "noul", "noul": 0.9}, "place_ok": {"type": "noul", "noul": 0.9}}


class ByTitle(FakePost):
    """Jev's reply chosen by the job's title; `fail` is a title whose request is refused."""

    def __init__(self, by: dict, fail: str | None = None):
        super().__init__(GOOD)
        self.by, self.fail = by, fail

    def __call__(self, url, **kw):                         # called from several threads: nothing of its own is changed
        self.calls.append((url, kw))
        title = kw["json"]["state"]["job"]["title"]
        return httpx.Response(429 if title == self.fail else 200, json={
            "model": "jev-1.13.0", "answers": self.by.get(title, GOOD), "usage": {"input_tokens": 300, "output_tokens": 20}})


def _labelled(client, app_engine):
    sid, tok = _student(client, app_engine)
    titles = ("Data Analyst Intern", "Senior Risk Manager", "Quant Intern", "Unlabelled Intern")
    _tool(client, tok, "submit_job_leads", {"items": [
        _lead(title=t, link=f"https://www.linkedin.com/jobs/view/{4426311350 + i}/") for i, t in enumerate(titles)]})
    for i, yes in enumerate((True, False, True)):
        careers.label(app_engine, sid, f"li:{4426311350 + i}", yes)
    with student_scope(app_engine, sid) as c:
        email = c.execute(text("SELECT email FROM students WHERE id = :s"), {"s": sid}).scalar_one()
    return sid, email


def _haiku():
    """Haiku, asked afresh: right about the first two, and it hides the third, which the student wanted."""
    return FakeScorer({"Senior Risk Manager": ("experienced", 0.97, 0.9, 0.9), "Quant Intern": ("experienced", 0.97, 0.9, 0.9)})


def test_the_comparison_asks_jev_about_the_labelled_leads_only_and_counts_who_agreed(client, app_engine, owner_engine, capsys):
    sid, email = _labelled(client, app_engine)
    post = ByTitle({"Senior Risk Manager": SURE_NOT})
    haiku = _haiku()
    got = scorer_compare.compare(owner_engine, sid, jev.Jev(KEY, post=post), haiku, admins=(email.lower(),))
    assert len(post.calls) == 3 and len(haiku.seen) == 3               # never the unlabelled one
    assert got == {"labelled": 3, "both": 3, "haiku": (2, 3), "jev": (3, 3)}
    out = capsys.readouterr().out
    assert "Haiku agreed with you on 2 of 3" in out and "Jev agreed with you on 3 of 3" in out
    assert "3 request(s), 900 tokens in" in out and "$0.00004" in out and KEY not in out
    with student_scope(app_engine, sid) as c:                          # a comparison: nothing is stored
        assert c.execute(text("SELECT count(*) FROM job_leads WHERE score IS NOT NULL")).scalar_one() == 0


def test_the_comparison_refuses_anyone_but_an_admin_and_keeps_what_it_had_when_jev_stops(client, app_engine, owner_engine, capsys):
    sid, email = _labelled(client, app_engine)
    post = ByTitle({})
    for admins, who in (((), sid), ((email.lower(),), uuid.uuid4())):
        with pytest.raises(SystemExit) as e:
            scorer_compare.compare(owner_engine, who, jev.Jev(KEY, post=post), _haiku(), admins=admins)
        assert "admin" in str(e.value)
    assert post.calls == []                                            # refused before anything is sent
    got = scorer_compare.compare(owner_engine, sid, jev.Jev(KEY, post=ByTitle({}, fail="Quant Intern"), sleep=NO_WAIT), _haiku(), admins=(email.lower(),))
    assert got["labelled"] == 3 and got["both"] == 2 and got["jev"][1] == 2 and got["haiku"][1] == 2
    assert "stopped: TypeSafe answered 429" in capsys.readouterr().out


def test_a_timeout_stops_the_comparison_and_the_counts_are_still_printed(client, app_engine, owner_engine, capsys):
    sid, email = _labelled(client, app_engine)

    def slow(url, **kw):
        raise httpx.ReadTimeout("slow")
    got = scorer_compare.compare(owner_engine, sid, jev.Jev(KEY, post=slow), _haiku(), admins=(email.lower(),))
    out = capsys.readouterr().out
    assert got["jev"] == (0, 0) == got["haiku"] and "stopped: TypeSafe did not answer (ReadTimeout)" in out and "the 0 lead(s) both answered" in out


# --- Jev is the first sort when its key is set --------------------------------------------------------

def test_with_its_key_set_jev_sorts_the_leads_and_haiku_is_not_asked(client, app_engine, monkeypatch):
    sid, tok = _student(client, app_engine)
    _tool(client, tok, "submit_job_leads", {"items": [
        _lead(), _lead(title="Senior Risk Manager", link="https://www.linkedin.com/jobs/view/4426311399/")]})
    haiku = FakeScorer()
    assert careers.score_new(app_engine, sid, api=haiku) == 2 and haiku.calls == 1       # no key: Haiku, as before
    post = ByTitle({"Senior Risk Manager": SURE_NOT})
    monkeypatch.setattr(scorer, "JEV", jev.Jev(KEY, post=post))
    # Sorted under another sorter is not sorted: the version is the sorter's too, so Jev is asked about both.
    p = scorer.Profile(**PROFILE)
    assert p.version().startswith("jev-latest/")
    assert careers.score_new(app_engine, sid, api=haiku) == 2
    assert haiku.calls == 1 and len(post.calls) == 2
    with student_scope(app_engine, sid) as c:
        got = {r.title: (r.score["role"], r.score_version) for r in c.execute(text("SELECT title, score, score_version FROM job_leads"))}
    assert got == {"Data Analyst Intern": ("internship", p.version()), "Senior Risk Manager": ("experienced", p.version())}
    assert careers.score_new(app_engine, sid, api=haiku) == 0 and len(post.calls) == 2   # asked once


def test_a_batch_is_asked_side_by_side_in_order_and_one_refusal_fails_it(monkeypatch):
    titles = [f"Job {i}" for i in range(12)]
    post = ByTitle({"Job 7": SURE_NOT})
    got = jev.score_leads(jev.Jev(KEY, post=post), scorer.Profile(**PROFILE), [{**JOB, "title": t} for t in titles])
    assert [g["role"] for g in got] == ["internship"] * 7 + ["experienced"] + ["internship"] * 4
    client_ = jev.Jev(KEY, post=ByTitle({}, fail="Job 3"), sleep=NO_WAIT)
    with pytest.raises(jev.JevError):
        jev.score_leads(client_, scorer.Profile(**PROFILE), [{**JOB, "title": t} for t in titles])
    # The first cut's own door: with Jev set it is Jev whatever client is handed in, and Haiku's prompt is never sent.
    monkeypatch.setattr(scorer, "JEV", jev.Jev(KEY, post=post))
    haiku = FakeScorer()
    assert scorer.score_leads(haiku, scorer.Profile(**PROFILE), [JOB], split=True)[0]["role"] == "internship" and haiku.calls == 0
    assert scorer.haiku_leads(haiku, scorer.Profile(**PROFILE), [JOB])[0]["role"] == "internship" and haiku.calls == 1


def test_the_key_is_read_from_the_environment_and_absent_means_haiku(monkeypatch):
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    assert jev.from_env() is None
    monkeypatch.setenv("TYPESAFE_API_KEY", KEY)
    assert isinstance(jev.from_env(), jev.Jev)


# --- review 2026-10-01: one lead TypeSafe will not take does not stop the rest ------------------------

class Refuses(ByTitle):
    """A 422 for the titles in `bad`, as TypeSafe gives a request it will not take."""

    def __init__(self, bad: set):
        super().__init__({})
        self.bad = bad

    def __call__(self, url, **kw):
        if kw["json"]["state"]["job"]["title"] in self.bad:
            self.calls.append((url, kw))
            return httpx.Response(422, json={"error": "unprocessable"})
        return super().__call__(url, **kw)


def test_a_lead_typesafe_will_not_take_is_none_and_the_rest_are_sorted():
    jobs = [{**JOB, "title": t} for t in ("One", "Odd", "Three")]
    got = jev.score_leads(jev.Jev(KEY, post=Refuses({"Odd"})), scorer.Profile(**PROFILE), jobs)
    assert [g and g["role"] for g in got] == ["internship", None, "internship"]
    # Every lead refused is not a lead's fault: it is raised, and nothing is counted as tried.
    for bad in ({"One", "Odd", "Three"}, ):
        with pytest.raises(jev.JevError) as e:
            jev.score_leads(jev.Jev(KEY, post=Refuses(bad)), scorer.Profile(**PROFILE), jobs)
        assert "422" in str(e.value)
    # One lead alone cannot be told from a fault of its own: it is None, a try, and not asked about on every report.
    assert jev.score_leads(jev.Jev(KEY, post=Refuses({"Odd"})), scorer.Profile(**PROFILE), [jobs[1]]) == [None]
    # A key TypeSafe does not know is never one lead's fault either.
    with pytest.raises(jev.JevError):
        jev.score_leads(jev.Jev(KEY, post=FakePost(GOOD, status=401)), scorer.Profile(**PROFILE), jobs[:1])


def test_usage_that_is_not_numbers_costs_nothing_and_loses_nothing():
    for usage in ({"input_tokens": "abc"}, "abc", None, {"input_tokens": None, "output_tokens": [1]}):
        def post(url, usage=usage, **kw):
            return httpx.Response(200, json={"model": "jev-1.13.0", "answers": GOOD, "usage": usage})
        client = jev.Jev(KEY, post=post)
        assert jev.score_leads(client, scorer.Profile(**PROFILE), [JOB])[0]["role"] == "internship"
        assert client.input_tokens == 0


def test_jev_sorts_with_no_anthropic_client_at_all(client, app_engine, monkeypatch):
    sid, tok = _student(client, app_engine)
    _tool(client, tok, "submit_job_leads", {"items": [_lead()]})
    monkeypatch.setattr(careers, "SCORER", None)
    assert careers.score_new(app_engine, sid) == 0                      # neither: the leads wait
    monkeypatch.setattr(scorer, "JEV", jev.Jev(KEY, post=ByTitle({})))
    assert careers.score_new(app_engine, sid) == 1


def test_no_test_reaches_typesafe_whatever_the_shell_holds():
    assert scorer.JEV is None                                           # tests/server/conftest.py unsets it for every test


def test_the_comparison_counts_only_the_leads_both_answered(client, app_engine, owner_engine, capsys):
    sid, email = _labelled(client, app_engine)
    # TypeSafe will not take the second: it is left out for both, and the third is still asked about.
    post = Refuses({"Senior Risk Manager"})
    got = scorer_compare.compare(owner_engine, sid, jev.Jev(KEY, post=post), _haiku(), admins=(email.lower(),))
    assert len(post.calls) == 3 and got == {"labelled": 3, "both": 2, "haiku": (1, 2), "jev": (2, 2)}
    out = capsys.readouterr().out
    assert "on the 2 lead(s) both answered" in out and "stopped" not in out


# The shelved old path is tested as it ran: new accounts start off the agent path (decision 2026-10-03).
pytestmark = pytest.mark.usefixtures("old_path")
