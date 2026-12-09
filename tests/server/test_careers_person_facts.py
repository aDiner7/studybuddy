"""Accurate people and personal facts (decision 2026-10-24): a person is re-checked on their page within 30 days
before anyone writes to them, one the page no longer names is gone and never written to, and every message to a
person cites at least one dated fact about them from the last 12 months, kept with its page."""
from datetime import date, timedelta

from sqlalchemy import text

from studybuddy_server import careers_mcp
from studybuddy_server.db import student_scope
from tests.server.test_careers_mcp import _call
from tests.server.test_careers_warm import _job, _student, _week
from tests.server.test_connector import client  # noqa: F401  (client is a fixture)

CLAY = "https://clay.com/team"
TALK = "https://clay.com/blog/waterfall-enrichment"
ANA = {"name": "Ana Lee", "title": "Engineering Manager", "source_url": CLAY, "email": "ana@clay.com",
       "email_basis": "published"}


def _fact(when: date | None = None, fact: str = "Gave a talk on Clay's waterfall enrichment",
          source_url: str = TALK) -> dict:
    return {"fact": fact, "source_url": source_url, "date": (when or date.today() - timedelta(days=40)).isoformat()}


def _submit(client, token, *people):
    return _call(client, token, "submit_people", {"company": "Clay", "people": list(people)})


def _ana(client, token, **extra):
    got, err = _submit(client, token, {**ANA, **extra})
    assert not err, got
    return got


def _message(client, token, ref):
    (m,) = [m for m in _week(client, token)["messages"] if m["ref"] == ref]
    return m


def _draft(client, token, ref, facts, send=1):
    return _call(client, token, "submit_outreach", {"ref": ref, "channel": "email", "status": "drafted", "send": send,
                                                    "facts": facts})


def test_a_fact_is_dated_sourced_recent_and_never_from_linkedin(client, app_engine):
    token, _ = _student(client, app_engine)
    for bad, word in ((_fact(source_url="https://www.linkedin.com/posts/ana"), "LinkedIn"),
                      (_fact(when=date.today() + timedelta(days=3)), "date"),
                      (_fact(when=date.today() - timedelta(days=400)), "12 months"),
                      (_fact(fact="x" * 301), "300"),
                      ({"fact": "Spoke at a meetup", "source_url": TALK}, "date"),
                      ({"fact": "Spoke at a meetup", "source_url": TALK, "date": "last spring"}, "date")):
        msg, err = _submit(client, token, {**ANA, "facts": [bad]})
        assert err and word in msg, (bad, msg)
    got = _ana(client, token, facts=[_fact()])
    (ref,) = got["refs"]
    assert len(got["facts"][ref]) == 1


def test_the_week_hands_a_persons_facts_and_writes_from_them(client, app_engine):
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    (ref,) = _ana(client, token, facts=[_fact()])["refs"]
    m = _message(client, token, ref)
    (f,) = m["person_facts"]
    assert f["fact"].startswith("Gave a talk") and f["source_url"] == TALK and f["key"]
    assert "verify_person" not in m and "research_person" not in m
    assert "person_facts" in careers_mcp.WRITE


def test_someone_with_no_recent_fact_is_researched_first(client, app_engine):
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    (ref,) = _ana(client, token)["refs"]
    m = _message(client, token, ref)
    assert "research_person" in m and "person_facts" not in m


def test_someone_not_rechecked_in_30_days_is_verified_first_and_a_recheck_clears_it(client, app_engine):
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    (ref,) = _ana(client, token, facts=[_fact()])["refs"]
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE people SET verified_at = now() - interval '31 days'"))
    m = _message(client, token, ref)
    assert "verify_person" in m and m["source_url"] == CLAY and "person_facts" not in m
    key = _ana(client, token, facts=[_fact()])["facts"][ref][0]
    msg, err = _draft(client, token, ref, [key])
    assert not err, msg                                  # the re-check came first, so writing is allowed again
    # The re-check takes the title the page shows today.
    _ana(client, token, title="Director of Engineering")
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT title FROM people")).scalar_one() == "Director of Engineering"


def test_someone_gone_is_never_offered_and_their_follow_ups_stop(client, app_engine):
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    got = _ana(client, token, facts=[_fact()])
    (ref,) = got["refs"]
    assert not _draft(client, token, ref, got["facts"][ref])[1]
    assert not _call(client, token, "submit_outreach", {"ref": ref, "channel": "email", "status": "sent", "send": 1})[1]
    msg, err = _submit(client, token, {"name": "Nobody Here", "gone": True})
    assert err and "no such person" in msg
    _ana(client, token, gone=True)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE outreach SET next_due = CURRENT_DATE - 1"))
        assert c.execute(text("SELECT status FROM outreach")).scalar_one() == "stopped"
    assert ref not in {m["ref"] for m in _week(client, token)["messages"]}
    got2, err = _draft(client, token, ref, got["facts"][ref], send=2)
    assert not err and "nothing changed" in got2["note"]       # a stopped conversation takes no draft (Codex)


def test_a_draft_to_a_person_must_cite_their_own_recent_fact(client, app_engine):
    token, sid = _student(client, app_engine)
    got = _ana(client, token, facts=[_fact()])
    (ref,) = got["refs"]
    other = _call(client, token, "submit_people", {"company": "Clay", "people": [
        {"name": "Bo Park", "title": "Recruiter", "source_url": CLAY, "facts": [_fact(fact="Hiring for growth")]}]})[0]
    (bo,) = other["refs"]
    for facts in (None, [], [other["facts"][bo][0]], ["f:nope"]):
        msg, err = _call(client, token, "submit_outreach", {
            "ref": ref, "channel": "email", "status": "drafted", "send": 1, **({} if facts is None else {"facts": facts})})
        assert err and "fact" in msg, (facts, msg)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE person_facts SET fact_date = CURRENT_DATE - 400 WHERE person_key = :r"), {"r": ref})
    msg, err = _draft(client, token, ref, got["facts"][ref])
    assert err and "fact" in msg                         # the fact aged past 12 months since it was handed out
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE person_facts SET fact_date = CURRENT_DATE - 30 WHERE person_key = :r"), {"r": ref})
        c.execute(text("UPDATE people SET verified_at = now() - interval '31 days' WHERE person_key = :r"), {"r": ref})
    msg, err = _draft(client, token, ref, got["facts"][ref])
    assert err and "re-check" in msg                     # it went stale since the week was read
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE people SET verified_at = now()"))
    assert not _draft(client, token, ref, got["facts"][ref])[1]


def test_forgetting_a_person_forgets_their_facts(client, app_engine):
    token, sid = _student(client, app_engine)
    (ref,) = _ana(client, token, facts=[_fact()])["refs"]
    assert not _call(client, token, "careers_forget_people", {"refs": [ref]})[1]
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM person_facts")).scalar_one() == 0


def test_contacts_never_offer_someone_gone_and_say_who_needs_a_check_or_a_fact(client, app_engine):
    """Codex, 2026-10-24: contacts listed gone, stale and factless people as people to write to."""
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    got, err = _submit(client, token, {**ANA, "facts": [_fact()]},
                       {"name": "Bo Park", "title": "Recruiter", "source_url": CLAY},
                       {"name": "Cy Lim", "title": "Engineer", "source_url": CLAY, "facts": [_fact()]},
                       {"name": "Di Fox", "title": "Engineer", "source_url": CLAY})
    assert not err, got
    ana, bo, cy, di = got["refs"]
    _submit(client, token, {"name": "Di Fox", "gone": True})
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE people SET verified_at = now() - interval '31 days' WHERE person_key = :r"), {"r": cy})
    seen, _ = _call(client, token, "careers_read", {"what": "contacts"})
    people = {p["ref"]: p for g in seen["companies"] for p in g["contacts"]}
    assert di not in people
    assert people[ana]["person_facts"][0]["fact"].startswith("Gave a talk")
    assert "research_person" in people[bo] and "verify_person" in people[cy]


def test_a_person_keeps_their_five_newest_facts_and_none_past_12_months(client, app_engine, owner_engine):
    """Codex, 2026-10-24: facts piled up past five a person and past a year, beyond what the privacy page says."""
    from studybuddy_server import retention
    token, sid = _student(client, app_engine)
    today = date.today()
    _ana(client, token, facts=[_fact(today - timedelta(days=d), f"Old thing {d}") for d in range(300, 305)])
    (ref,) = _ana(client, token, facts=[_fact(today - timedelta(days=d), f"New thing {d}") for d in (1, 2)])["refs"]
    with student_scope(app_engine, sid) as c:
        kept = c.execute(text("SELECT fact FROM person_facts ORDER BY fact_date DESC")).scalars().all()
    assert kept == ["New thing 1", "New thing 2", "Old thing 300", "Old thing 301", "Old thing 302"]
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE person_facts SET fact_date = CURRENT_DATE - 366 WHERE fact LIKE 'Old%'"))
    assert retention.run(owner_engine)["person_facts"] == 3
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM person_facts WHERE person_key = :r"), {"r": ref}).scalar_one() == 2


def test_a_draft_report_retried_after_the_person_changed_is_still_a_no_op(client, app_engine):
    """Codex, 2026-10-24: a recorded draft, reported again once the person went stale, gone or factless, was refused."""
    token, sid = _student(client, app_engine)
    got = _ana(client, token, facts=[_fact()])
    (ref,) = got["refs"]
    keys = got["facts"][ref]
    assert not _draft(client, token, ref, keys)[1]
    for change in ("UPDATE people SET verified_at = now() - interval '31 days'",
                   "UPDATE person_facts SET fact_date = CURRENT_DATE - 400"):
        with student_scope(app_engine, sid) as c:
            c.execute(text(change))
        again, err = _draft(client, token, ref, keys)
        assert not err and "nothing changed" in again["note"], (change, again)
    # A new draft is still checked: the follow-up after the first went needs a fresh, cited person.
    assert not _call(client, token, "submit_outreach", {"ref": ref, "channel": "email", "status": "sent", "send": 1})[1]
    msg, err = _draft(client, token, ref, keys, send=2)
    assert err and "re-check" in msg


def test_a_linkedin_draft_retried_with_its_same_text_is_a_no_op_and_new_text_is_checked(client, app_engine):
    """Codex, 2026-10-24: a LinkedIn draft reported again with the text it already had was refused once the person
    went stale, since a report carrying text was always checked."""
    token, sid = _student(client, app_engine)
    got = _ana(client, token, linkedin_url="https://www.linkedin.com/in/ana", facts=[_fact()])
    (ref,) = got["refs"]
    draft = {"ref": ref, "channel": "linkedin", "status": "drafted", "send": 1, "facts": got["facts"][ref],
             "message": "Hi Ana, your waterfall talk was great. Could I ask two questions?"}
    assert not _call(client, token, "submit_outreach", draft)[1]
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE people SET verified_at = now() - interval '31 days'"))
    assert not _call(client, token, "submit_outreach", {**draft, "message": "  " + draft["message"] + " "})[1]
    msg, err = _call(client, token, "submit_outreach", {**draft, "message": "Hi Ana, new words."})
    assert err and "re-check" in msg
