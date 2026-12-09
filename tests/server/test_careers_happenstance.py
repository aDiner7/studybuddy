"""StudyBuddy Careers uses the student's own Happenstance, through their own agent (plan
00-inbox/2026-10-24-careers-uses-the-students-happenstance-plan.md, H1): people come in by submit_people, a known
person's own address as given, a mutual as the person to write to, credits on this week's companies only."""
from sqlalchemy import text

from studybuddy_server import careers_mcp, careers_people, legal
from studybuddy_server.db import student_scope
from tests.server.test_careers_followup import _sent
from tests.server.test_careers_mcp import _call, _cite, _found, _people_student, _person
from tests.server.test_careers_warm import _job, _student, _week
from tests.server.test_connector import client  # noqa: F401  (client is a fixture)


def test_the_agent_is_told_how_to_use_happenstance():
    rules = careers_mcp.RULES
    for words in ("Happenstance", "submit_people, never submit_connections", "email_basis given",
                  "this week's", "one search a company", "never chat", "never buy credits",
                  "cannot cover a search, stop and tell the student once", "broker true"):
        assert words in rules, words
    tool = next(t for t in careers_mcp.TOOLS if t["name"] == "submit_people")
    assert "source_url https://happenstance.ai" in tool["description"] and "`broker` true" in tool["description"]
    person = tool["inputSchema"]["properties"]["people"]["items"]["properties"]
    assert person["broker"]["type"] == "boolean" and "Happenstance" in person["linkedin_url"]["description"]


def test_the_playbook_offers_happenstance_and_says_how_to_use_it():
    playbook = careers_mcp.PLAYBOOK.read_text()
    for words in ("Happenstance", "https://happenstance.ai/mcp", "## People from Happenstance", "the mutual",
                  "`broker` true", "ask: introduction", "never for a referral", "cannot cover",
                  "their own credits", "get-credits", "Offer it once",
                  careers_people.HAPPENSTANCE_SOURCE):
        assert words in playbook, words


def test_the_privacy_wording_names_the_students_own_happenstance():
    page = legal.privacy_html()
    assert "your own Happenstance account" in page
    assert "your own Apollo, your own Happenstance or a public page gives one" in " ".join(page.split())


def test_a_person_happenstance_found_with_no_page_is_kept_and_written_to_first_by_their_own_address(client, app_engine):
    # Plan H-D2/H-D3 and open question 1: someone the student knows through their own Gmail has no public page. They
    # come in with Happenstance as the source and the student's own address as given, which ranks first.
    token, sid = _people_student(client, app_engine)
    _found(client, token, _person("Printed Pat", "Engineer", email="pat@clay.com", basis="published"))
    _found(client, token, {"name": "Known Kim", "title": "Engineer", "source_url": careers_people.HAPPENSTANCE_SOURCE,
                           "email": "kim@gmail.com", "email_basis": "given", "why": "Roommate's sister"},
           {"name": "Mutual Max", "title": "Founder", "source_url": careers_people.HAPPENSTANCE_SOURCE,
            "linkedin_url": "https://www.linkedin.com/in/maxmutual", "why": "Knows Ana Lee, Recruiter here"})
    with student_scope(app_engine, sid) as c:
        rows = dict(c.execute(text("SELECT name, source_url FROM people WHERE student_id = :s"), {"s": sid}).all())
        got = careers_people.new_messages(c, sid, ["clay"], 10)
    assert rows["Known Kim"] == rows["Mutual Max"] == careers_people.HAPPENSTANCE_SOURCE
    names = [m["name"] for m in got]
    # given and published rank equal (both 0): the student's own address is never behind a guess or a LinkedIn link.
    assert set(names[:2]) == {"Printed Pat", "Known Kim"} and names[2] == "Mutual Max"
    assert {m["name"]: m["channel"] for m in got}["Mutual Max"] == "linkedin"


def test_a_re_check_says_the_students_happenstance_is_where_to_look():
    assert "Happenstance" in careers_people.VERIFY_RULE


def test_a_mutual_is_paired_with_the_job_asked_for_an_introduction_and_re_checked_by_who_they_know(client, app_engine):
    # Plan H-D4 (Codex, H1 pass 1): the mutual works elsewhere. The week must keep that, ask them for an introduction
    # and never a referral, and a re-check asks whether they still know the person, never whether they work there.
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    (max_,) = _found(client, token, {"name": "Mutual Max", "title": "Founder", "broker": True,
                                     "source_url": careers_people.HAPPENSTANCE_SOURCE,
                                     "email": "max@gmail.com", "email_basis": "given",
                                     "why": "Knows Ana Lee, Recruiter here"})
    _cite(app_engine, sid, max_)
    w = _week(client, token)
    (m,) = [m for m in w["messages"] if m.get("for_job")]
    assert (m["ref"], m["archetype"], m["ask"]) == (max_, "broker", "introduction")
    assert m["why"] == "Knows Ana Lee, Recruiter here" and "introduc" in m["how"]
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE people SET verified_at = now() - interval '60 days' WHERE person_key = :k"), {"k": max_})
    (m,) = [m for m in _week(client, token)["messages"] if m.get("for_job")]
    assert m["verify_person"] == careers_people.BROKER_VERIFY_RULE and "work there" not in m["verify_person"]
    # Sent again without the flag, as a re-check may be, they stay a mutual.
    _found(client, token, {"name": "Mutual Max", "title": "Founder", "source_url": careers_people.HAPPENSTANCE_SOURCE})
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT archetype FROM people WHERE person_key = :k"), {"k": max_}).scalar_one() == "broker"


def test_an_ordinary_person_still_gets_a_referral_ask_and_the_plain_re_check(client, app_engine):
    token, sid = _student(client, app_engine)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    (ana,) = _found(client, token, _person("Ana Lee", "Engineer", email="ana@clay.com", basis="published"))
    (m,) = [m for m in _week(client, token)["messages"] if m.get("for_job")]
    assert (m["ref"], m["ask"]) == (ana, "referral") and m["archetype"] != "broker"


def _broker(client, token, **extra):
    return _found(client, token, {"name": "Mutual Max", "title": "Founder", "broker": True,
                                  "source_url": careers_people.HAPPENSTANCE_SOURCE, "email": "max@gmail.com",
                                  "email_basis": "given", "why": "Knows Ana Lee, Recruiter here", **extra})[0]


def test_a_stale_mutual_in_the_contacts_list_is_re_checked_by_who_they_know(client, app_engine):
    # Codex, H1 pass 2: the rule comes from the stored person, whichever list hands them out.
    token, sid = _people_student(client, app_engine)
    max_ = _broker(client, token)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE people SET verified_at = now() - interval '60 days' WHERE person_key = :k"), {"k": max_})
    got, _ = _call(client, token, "careers_read", {"what": "contacts"})
    (p,) = [p for g in got["companies"] for p in g["contacts"] if p["ref"] == max_]
    assert p["verify_person"] == careers_people.BROKER_VERIFY_RULE


def test_a_quiet_application_s_follow_up_to_a_mutual_asks_again_for_the_introduction(client, app_engine):
    token, sid = _student(client, app_engine, apps=1, messages=5)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    max_ = _broker(client, token)
    _week(client, token)                                   # paired with the mutual (W1)
    _call(client, token, "submit_outreach", {"ref": max_, "channel": "email", "status": "sent", "send": 1})
    _sent(app_engine, sid, "p:clay", 8)
    (n,) = [m for m in _week(client, token)["messages"] if m["do"] == "follow_up_application"]
    assert (n["ref"], n["archetype"], n["why"]) == (max_, "broker", "Knows Ana Lee, Recruiter here")
    assert n["how"] == careers_mcp.FOLLOW_UP_BROKER and "flag it" not in n["how"]


def test_broker_false_undoes_a_mutual_and_leaving_it_out_keeps_one(client, app_engine):
    token, sid = _people_student(client, app_engine)
    max_ = _broker(client, token)

    def archetype():
        with student_scope(app_engine, sid) as c:
            return c.execute(text("SELECT archetype FROM people WHERE person_key = :k"), {"k": max_}).scalar_one()
    _found(client, token, {"name": "Mutual Max", "title": "Founder", "source_url": careers_people.HAPPENSTANCE_SOURCE})
    assert archetype() == "broker"
    _found(client, token, {"name": "Mutual Max", "title": "Founder", "broker": False,
                           "source_url": careers_people.HAPPENSTANCE_SOURCE})
    assert archetype() == "founder"


def test_a_mutual_s_day_five_follow_up_keeps_who_they_introduce(client, app_engine):
    # Codex, H1 pass 3: the outreach follow-ups (day 5, day 12) carry the broker too.
    token, sid = _people_student(client, app_engine)
    max_ = _broker(client, token)
    _call(client, token, "submit_outreach", {"ref": max_, "channel": "email", "status": "sent", "send": 1})
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE outreach SET next_due = CURRENT_DATE - 1 WHERE ref = :k"), {"k": max_})
        (f,), _ = careers_people.due(c, sid)
    assert (f["ref"], f["archetype"], f["why"]) == (max_, "broker", "Knows Ana Lee, Recruiter here")
    assert f["how"] == careers_people.BROKER_FOLLOW_UP


def test_one_call_naming_a_person_twice_keeps_the_last_broker_said(client, app_engine):
    token, sid = _people_student(client, app_engine)
    plain = {"name": "Mutual Max", "title": "Founder", "source_url": careers_people.HAPPENSTANCE_SOURCE}

    def archetype():
        with student_scope(app_engine, sid) as c:
            return c.execute(text("SELECT archetype FROM people WHERE name = 'Mutual Max'")).scalar_one()
    _found(client, token, {**plain, "broker": True, "why": "Knows Ana Lee, Recruiter here", "email": "max@gmail.com",
                           "email_basis": "given"}, plain)              # new: true, then left out
    assert archetype() == "broker"
    with student_scope(app_engine, sid) as c:                          # nor does the later row lose who they introduce
        assert c.execute(text("SELECT why, email FROM people WHERE name = 'Mutual Max'")).one() == \
            ("Knows Ana Lee, Recruiter here", "max@gmail.com")
    _found(client, token, {**plain, "broker": False}, plain)            # existing broker: false, then left out
    assert archetype() == "founder"


def test_a_mutual_never_written_to_is_asked_for_the_introduction_not_asked_again(client, app_engine):
    token, sid = _student(client, app_engine, apps=0, messages=5)
    _job(app_engine, sid, "p:clay", "SWE Intern", "Clay")
    max_ = _broker(client, token)
    _sent(app_engine, sid, "p:clay", 8)
    for _ in range(2):                                  # offered once, then read again: still a first ask
        (n,) = [m for m in _week(client, token)["messages"] if m["do"] == "follow_up_application"]
        assert (n["ref"], n["how"]) == (max_, careers_mcp.FIRST_ASK_BROKER) and "again" not in n["how"]
