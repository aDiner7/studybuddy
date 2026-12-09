"""Hiring-manager messages (decision 2026-10-19): a person's LinkedIn profile link is kept for the student to open,
never by an agent; a LinkedIn message the agent wrote waits in the Outbox with Copy, Open LinkedIn and I sent it;
and every message carries the company's research and the student's voice."""
from sqlalchemy import text

from studybuddy_server import careers_people
from studybuddy_server.db import student_scope
from tests.server.test_careers_mcp import _call, _cite
from tests.server.test_careers_warm import _job, _student, _week
from tests.server.test_connector import _csrf
from tests.server.test_connector import client  # noqa: F401  (client is a fixture)

CLAY = "https://clay.com/team"


def _people(client, token, *people):
    got, err = _call(client, token, "submit_people", {"company": "Clay", "people": list(people)})
    assert not err, got
    return got["refs"]


def test_a_profile_link_is_kept_only_as_a_linkedin_profile(client, app_engine):
    token, sid = _student(client, app_engine)
    for bad in ("https://www.linkedin.com/company/clay", "http://www.linkedin.com/in/ana", "https://evil.example/in/ana",
                "https://www.linkedin.com/in/ana?trk=x", "https://www.linkedin.com./in/ana/extra"):
        msg, err = _call(client, token, "submit_people", {"company": "Clay", "people": [
            {"name": "Ana Lee", "title": "Engineering Manager", "source_url": CLAY, "linkedin_url": bad}]})
        assert err and "linkedin_url" in msg, bad
    (ana,) = _people(client, token, {"name": "Ana Lee", "title": "Engineering Manager", "source_url": CLAY,
                                     "linkedin_url": "https://linkedin.com/in/ana-lee-123/"})
    got, _ = _call(client, token, "careers_read", {"what": "contacts"})
    (person,) = got["companies"][0]["contacts"]
    assert person["linkedin_url"] == "https://www.linkedin.com/in/ana-lee-123"
    assert "never open" in got["write"] and "company_note" in got["write"]
    # Sent again without a link, it keeps the one it had.
    _people(client, token, {"name": "Ana Lee", "title": "Engineering Manager", "source_url": CLAY})
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT linkedin_url FROM people")).scalar_one() == "https://www.linkedin.com/in/ana-lee-123"


def test_someone_with_only_a_profile_link_is_offered_as_a_linkedin_message(client, app_engine):
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    (ana,) = _people(client, token, {"name": "Ana Lee", "title": "Engineering Manager", "source_url": CLAY,
                                     "linkedin_url": "https://www.linkedin.com/in/ana"})
    w = _week(client, token)
    (m,) = [m for m in w["messages"] if m["ref"] == ana]
    assert m["channel"] == "linkedin" and m["linkedin_url"] == "https://www.linkedin.com/in/ana"
    assert "research_first" in m and "learn_voice" in w and "never invented" in w["write"]


def test_a_linkedin_draft_carries_its_text_only_on_linkedin(client, app_engine):
    token, sid = _student(client, app_engine)
    (ana,) = _people(client, token, {"name": "Ana Lee", "title": "Engineering Manager", "source_url": CLAY,
                                     "linkedin_url": "https://www.linkedin.com/in/ana"})
    text_ = "Hi Ana, your team's post on Clay's waterfall enrichment was great. Could I ask you two questions?"
    msg, err = _call(client, token, "submit_outreach", {"ref": ana, "channel": "email", "status": "drafted",
                                                        "send": 1,
                                                        "facts": _cite(app_engine, sid, ana), "message": text_})
    assert err and "message" in msg                                       # only a LinkedIn draft carries text
    assert not _call(client, token, "submit_outreach", {"ref": ana, "channel": "linkedin", "status": "drafted",
                                                        "send": 1,
                                                        "facts": _cite(app_engine, sid, ana), "message": text_})[1]
    with student_scope(app_engine, sid) as c:
        (d,) = careers_people.linkedin_drafts(c, sid)
    assert d["message"] == text_ and d["linkedin_url"] == "https://www.linkedin.com/in/ana" and d["send"] == 1


def test_the_outbox_shows_the_draft_and_i_sent_it_records_it(owner_engine, app_engine, billing_engine, migrated_db,
                                                             monkeypatch):
    from tests.server.test_careers import _admin, _sid
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid = _sid(boss, app_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE preferences SET careers_on = true WHERE student_id = :s"), {"s": sid})
        c.execute(text("INSERT INTO people (student_id, person_key, name, title, company, company_key, archetype, "
                       "source_url, linkedin_url) VALUES (:s, 'p:ana', 'Ana Lee', 'Engineering Manager', 'Clay', 'clay', "
                       "'hiring_manager', :u, 'https://www.linkedin.com/in/ana')"), {"s": sid, "u": CLAY})
        c.execute(text("INSERT INTO outreach (student_id, ref, channel, status, drafted, message) VALUES "
                       "(:s, 'p:ana', 'linkedin', 'drafted', 1, 'Hi Ana, a question about your team.')"), {"s": sid})
    html = boss.get("/careers").text                    # Up next's Ready to send (decision 2026-10-26)
    assert "Message Ana Lee" in html and "Open LinkedIn" in html and "href='https://www.linkedin.com/in/ana'" in html
    assert "Hi Ana, a question about your team." in html and "action=/careers/outreach-sent" in html
    r = boss.post("/careers/outreach-sent", data={"csrf": _csrf(boss), "sent": "p:ana|1"})
    assert r.status_code == 303
    with student_scope(app_engine, sid) as c:
        row = c.execute(text("SELECT status, message FROM outreach WHERE ref = 'p:ana'")).one()
        assert row.status == "sent" and row.message is None
        assert careers_people.linkedin_drafts(c, sid) == []


def test_a_malformed_profile_link_is_refused_never_a_crash():
    """Codex, 2026-10-19: a port that is no number raised ValueError through the Outbox."""
    import pytest
    for bad in ("https://www.linkedin.com:abc/in/ana", "https://www.linkedin.com:99999/in/ana"):
        with pytest.raises(careers_people.Refused):
            careers_people.linkedin_profile(bad)
    assert careers_people._safe_profile("https://www.linkedin.com:abc/in/ana") is False


def test_a_draft_recorded_without_text_takes_it_later_and_is_shown_meanwhile(client, app_engine):
    """Codex, 2026-10-19: a LinkedIn draft saved with no text could never get it, and was hidden."""
    token, sid = _student(client, app_engine)
    (ana,) = _people(client, token, {"name": "Ana Lee", "title": "Engineering Manager", "source_url": CLAY,
                                     "linkedin_url": "https://www.linkedin.com/in/ana"})
    assert not _call(client, token, "submit_outreach", {"ref": ana, "channel": "linkedin", "status": "drafted",
                                                        "send": 1, "facts": _cite(app_engine, sid, ana)})[1]
    with student_scope(app_engine, sid) as c:
        (d,) = careers_people.linkedin_drafts(c, sid)
    assert d["message"] is None
    got, err = _call(client, token, "submit_outreach", {"ref": ana, "channel": "linkedin", "status": "drafted",
                                                        "send": 1,
                                                        "facts": _cite(app_engine, sid, ana), "message": "Hi Ana, one question."})
    assert not err and "kept" in got["note"]
    with student_scope(app_engine, sid) as c:
        (d,) = careers_people.linkedin_drafts(c, sid)
        row = c.execute(text("SELECT status, drafted, cardinality(sends) AS n FROM outreach")).one()
    assert d["message"] == "Hi Ana, one question." and (row.status, row.drafted, row.n) == ("drafted", 1, 0)


def test_linkedin_text_is_refused_on_an_email_draft(client, app_engine):
    """Codex, 2026-10-19: text sent for an email draft reported success, was kept, and was never shown."""
    token, sid = _student(client, app_engine)
    (ana,) = _people(client, token, {"name": "Ana Lee", "title": "Engineering Manager", "source_url": CLAY,
                                     "email": "ana@clay.com", "email_basis": "published"})
    assert not _call(client, token, "submit_outreach", {"ref": ana, "channel": "email", "status": "drafted", "send": 1,
                                                        "facts": _cite(app_engine, sid, ana)})[1]
    msg, err = _call(client, token, "submit_outreach", {"ref": ana, "channel": "linkedin", "status": "drafted",
                                                        "send": 1,
                                                        "facts": _cite(app_engine, sid, ana), "message": "Hi Ana."})
    assert err and "email" in msg
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT channel, message FROM outreach")).one() == ("email", None)


def test_linkedin_text_is_refused_on_any_follow_up_to_an_email(client, app_engine):
    """Codex, 2026-10-19: a follow-up's text skipped the check, after an email sent with or without its draft."""
    token, sid = _student(client, app_engine)
    for name, steps, follow in (("Ana Lee", [("sent", 1)], 2), ("Ben Ito", [("drafted", 1), ("sent", 1)], 2),
                                ("Cy Park", [("drafted", 1), ("sent", 1), ("drafted", 2), ("sent", 2)], 3)):
        (ref,) = _people(client, token, {"name": name, "title": "Engineer", "source_url": CLAY,
                                         "email": f"{name.split()[0].lower()}@clay.com", "email_basis": "published"})
        for status, send in steps:
            assert not _call(client, token, "submit_outreach", {"ref": ref, "channel": "email", "status": status,
                                                                "send": send, "facts": _cite(app_engine, sid, ref)})[1]
        msg, err = _call(client, token, "submit_outreach", {"ref": ref, "channel": "linkedin", "status": "drafted",
                                                            "send": follow,
                                                            "facts": _cite(app_engine, sid, ref), "message": "Hi again."})
        assert err and "email" in msg, name
        with student_scope(app_engine, sid) as c:
            assert c.execute(text("SELECT channel, message FROM outreach WHERE ref = :r"), {"r": ref}).one() == ("email", None)
    # A LinkedIn follow-up to a LinkedIn message keeps its text.
    (dee,) = _people(client, token, {"name": "Dee Roe", "title": "Engineer", "source_url": CLAY,
                                     "linkedin_url": "https://www.linkedin.com/in/dee"})
    for status, send, words in (("drafted", 1, "Hi Dee."), ("sent", 1, None), ("drafted", 2, "Following up, Dee.")):
        assert not _call(client, token, "submit_outreach", {"ref": dee, "channel": "linkedin", "status": status,
                                                            "send": send,
                                                            "facts": _cite(app_engine, sid, dee), **({"message": words} if words else {})})[1]
    with student_scope(app_engine, sid) as c:
        (d,) = [x for x in careers_people.linkedin_drafts(c, sid) if x["ref"] == dee]
    assert d["message"] == "Following up, Dee." and d["send"] == 2


def test_a_reply_or_a_stop_takes_a_drafted_follow_up_off_the_list(client, app_engine):
    """Code review, 2026-10-20: someone who replied after a follow-up was drafted stayed in the Outbox for good."""
    token, sid = _student(client, app_engine)
    for name, end in (("Ana Lee", "replied"), ("Ben Ito", "stopped")):
        (ref,) = _people(client, token, {"name": name, "title": "Engineer", "source_url": CLAY,
                                         "linkedin_url": f"https://www.linkedin.com/in/{name.split()[0].lower()}"})
        for status, send, words in (("drafted", 1, "Hi."), ("sent", 1, None), ("drafted", 2, "Following up.")):
            assert not _call(client, token, "submit_outreach", {"ref": ref, "channel": "linkedin", "status": status,
                                                                "send": send,
                                                                "facts": _cite(app_engine, sid, ref), **({"message": words} if words else {})})[1]
        assert not _call(client, token, "submit_outreach", {"ref": ref, "channel": "linkedin", "status": end})[1]
    with student_scope(app_engine, sid) as c:
        assert careers_people.linkedin_drafts(c, sid) == []


def test_a_follow_up_is_drafted_the_way_the_first_message_went(client, app_engine):
    """Code review, 2026-10-20: an email follow-up to a LinkedIn message waited as LinkedIn text that never came."""
    token, sid = _student(client, app_engine)
    (ref,) = _people(client, token, {"name": "Ana Lee", "title": "Engineer", "source_url": CLAY,
                                     "linkedin_url": "https://www.linkedin.com/in/ana"})
    assert not _call(client, token, "submit_outreach", {"ref": ref, "channel": "linkedin", "status": "drafted",
                                                        "send": 1,
                                                        "facts": _cite(app_engine, sid, ref), "message": "Hi."})[1]
    assert not _call(client, token, "submit_outreach", {"ref": ref, "channel": "linkedin", "status": "sent", "send": 1})[1]
    msg, err = _call(client, token, "submit_outreach", {"ref": ref, "channel": "email", "status": "drafted", "send": 2,
                                                        "facts": _cite(app_engine, sid, ref)})
    assert err and "by linkedin" in msg


def test_a_send_reported_the_other_way_is_refused(client, app_engine):
    """Codex, 2026-10-20: an email send after a LinkedIn follow-up was drafted moved the channel and dropped the text."""
    token, sid = _student(client, app_engine)
    (ref,) = _people(client, token, {"name": "Ana Lee", "title": "Engineer", "source_url": CLAY,
                                     "linkedin_url": "https://www.linkedin.com/in/ana"})
    for status, send, words in (("drafted", 1, "Hi."), ("sent", 1, None), ("drafted", 2, "Following up.")):
        assert not _call(client, token, "submit_outreach", {"ref": ref, "channel": "linkedin", "status": status,
                                                            "send": send,
                                                            "facts": _cite(app_engine, sid, ref), **({"message": words} if words else {})})[1]
    msg, err = _call(client, token, "submit_outreach", {"ref": ref, "channel": "email", "status": "sent", "send": 2})
    assert err and "LinkedIn message waits" in msg
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT channel, message FROM outreach WHERE ref = :r"), {"r": ref}).one() == \
            ("linkedin", "Following up.")


def test_i_sent_it_takes_only_a_send_number(owner_engine, app_engine, billing_engine, migrated_db):
    """Codex, 2026-10-20: a superscript digit passed isdigit() and crashed int()."""
    from tests.server.test_careers import _admin
    boss = _admin(migrated_db, app_engine, billing_engine)
    for bad in ("p:ana|\u00b2", "p:ana|4", "p:ana|", "p:ana|x"):
        r = boss.post("/careers/outreach-sent", data={"csrf": _csrf(boss), "sent": bad})
        assert r.status_code == 303, bad


def test_a_send_made_the_other_way_is_recorded_and_moves_the_channel(client, app_engine):
    """Code review, 2026-10-20: refusing a true send the other way left no true record, and the follow-ups went the
    old way, so the student could write the same person twice."""
    token, sid = _student(client, app_engine)
    (ana, ben) = _people(client, token,
                         {"name": "Ana Lee", "title": "Engineer", "source_url": CLAY, "email": "ana@clay.com",
                          "email_basis": "published", "linkedin_url": "https://www.linkedin.com/in/ana"},
                         {"name": "Ben Ito", "title": "Engineer", "source_url": CLAY, "email": "ben@clay.com",
                          "email_basis": "published", "linkedin_url": "https://www.linkedin.com/in/ben"})
    # Email drafted, then sent on LinkedIn.
    assert not _call(client, token, "submit_outreach", {"ref": ana, "channel": "email", "status": "drafted", "send": 1,
                                                        "facts": _cite(app_engine, sid, ana)})[1]
    assert not _call(client, token, "submit_outreach", {"ref": ana, "channel": "linkedin", "status": "sent", "send": 1})[1]
    # Email sent, then the follow-up sent on LinkedIn.
    assert not _call(client, token, "submit_outreach", {"ref": ben, "channel": "email", "status": "sent", "send": 1})[1]
    assert not _call(client, token, "submit_outreach", {"ref": ben, "channel": "linkedin", "status": "sent", "send": 2})[1]
    with student_scope(app_engine, sid) as c:
        rows = dict(c.execute(text("SELECT ref, channel || ':' || status || ':' || cardinality(sends) FROM outreach")).all())
        due, _ = careers_people.due(c, sid)
    assert rows == {ana: "linkedin:sent:1", ben: "linkedin:sent:2"}
    assert all(d["ref"] != ben or d["send"] == 3 for d in due)      # never the email follow-up again
