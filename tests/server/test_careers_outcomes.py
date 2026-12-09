"""Careers measures interviews per hour (plan 00-inbox/2026-10-12-careers-measures-interviews-plan.md, M1): the
student's own agent marks what an employer answered, from the student's mail, the student corrects it, and StudyBuddy
counts interviews against the minutes the applications and messages took."""
import uuid

from sqlalchemy import text

from studybuddy_server import auth, careers, careers_mcp
from studybuddy_server.db import student_scope
from tests.server.test_careers_mcp import _call, _connect_muse
from tests.server.test_connector import _sign_in, client  # noqa: F401  (client is a fixture)

GREENHOUSE = "https://job-boards.greenhouse.io/acme/jobs/1"
WORKDAY = "https://acme.wd1.myworkdayjobs.com/en-US/careers/job/2"
INVITE = {"sender": "recruiting@acme.example", "subject": "Interview: Summer Analyst", "received": "2026-10-10T14:00:00Z"}


def _student(client, app_engine):
    _sign_in(client)
    token = _connect_muse(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    careers.switch(app_engine, sid, True)
    careers.paste(app_engine, sid, "Summer Analyst\nAcme Capital, New York", GREENHOUSE)
    careers.paste(app_engine, sid, "Risk Intern\nAcme Bank, New York", WORKDAY)
    with student_scope(app_engine, sid) as c:
        keys = {r.title: r.lead_key for r in c.execute(text("SELECT title, lead_key FROM job_leads"))}
        c.execute(text("UPDATE job_leads SET company = CASE title WHEN 'Summer Analyst' THEN 'Acme Capital' "
                       "ELSE 'Acme Bank' END"))
    return token, sid, keys["Summer Analyst"], keys["Risk Intern"]


def _season(client, token) -> dict:
    got, err = _call(client, token, "careers_read", {"what": "results"})
    assert not err, got
    return got["season"]


def test_an_interview_is_counted_against_the_minutes_and_the_student_has_the_last_word(client, app_engine):
    token, sid, analyst, risk = _student(client, app_engine)
    assert _season(client, token) == {"applications": 0, "minutes": 0, "hours": 0.0, "interviews": 0,
                                      "interviews_per_hour": None,
                                      "by_source": {}, "cover_letter": {}, "warm": {}, "fit": {},
                                      "age_when_sent": {}, "nth_at_company": {}, "filled": {},
                                      "offers": 0, "offers_per_interview": None, "prep": {}, "thank_you": {}, "followed_up": {},
                                      "offers_after_expedite": 0, "by_host": {},
                                      "skill_gaps": {"postings": 0, "skills": []}}
    assert not _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "applied"})[1]
    got, err = _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", **INVITE})
    assert not err and got["mark"] == "interview", got
    s = _season(client, token)                                           # 4 minutes on Greenhouse
    assert (s["applications"], s["hours"], s["interviews"], s["interviews_per_hour"]) == (1, 0.07, 1, 15.0)
    assert s["by_source"] == {"paste": {"applications": 1, "interviews": 1}}
    # The agent's applied list carries what it marked, so it does not mark the same email twice.
    applied, _ = _call(client, token, "careers_read", {"what": "applied"})
    assert [(j["lead_key"], j["outcome"]) for j in applied["jobs"]] == [(analyst, "interview")]
    # The student says it was not an interview: their mark replaces the agent's for that job.
    assert not _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "rejected", "by": "student"})[1]
    assert _season(client, token)["interviews"] == 0
    # A later agent mark does not override the student.
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", **INVITE})
    assert _season(client, token)["interviews"] == 0
    # An interview on a job never marked sent marks it sent: 4 + 20 minutes on Workday.
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "interview", **INVITE})
    s = _season(client, token)
    assert (s["applications"], s["hours"], s["interviews"], s["interviews_per_hour"]) == (2, 0.4, 1, 2.5)
    # An offer counts as the interview it came from, once.
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "offer", **INVITE})
    assert _season(client, token)["interviews"] == 1


def test_a_mark_keeps_the_sender_and_subject_only_and_only_for_the_students_own_job(client, app_engine):
    token, sid, analyst, _ = _student(client, app_engine)
    out, err = _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", **INVITE,
                                                    "body": "Dear Dana, we would like to invite you..."})
    assert err and "body" in out
    out, err = _call(client, token, "careers_mark", {"lead_key": "p:" + "0" * 40, "mark": "interview", **INVITE})
    assert err and "no such job" in out
    out, err = _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", "by": "employer"})
    assert err
    assert not _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", **INVITE})[1]
    with student_scope(app_engine, sid) as c:
        rows = c.execute(text("SELECT * FROM job_outcomes")).mappings().all()
    assert len(rows) == 1 and rows[0]["sender"] == INVITE["sender"] and rows[0]["subject"] == INVITE["subject"]
    # Step 14 adds the slot and the interviewers' names as the invite gives them; never the body.
    assert set(rows[0]) == {"student_id", "lead_key", "outcome", "by_whom", "sender", "subject", "at", "last_at",
                            "recorded_at", "first_recorded_at", "interview_at", "interviewers"}
    with student_scope(app_engine, uuid.uuid4()) as c:                 # another student sees none of it
        assert c.execute(text("SELECT count(*) FROM job_outcomes")).scalar_one() == 0


def test_the_season_is_split_by_letter_and_by_a_message_before_the_application(client, app_engine):
    token, sid, analyst, risk = _student(client, app_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO people (student_id, person_key, name, company, company_key, archetype, source_url) "
                       "VALUES (:s, 'p:dana', 'Dana Cohen', 'Acme Capital', 'acmecapital', 'alum', 'https://acme.example/team')"),
                  {"s": sid})
        c.execute(text("INSERT INTO outreach (student_id, ref, channel, status, sends) "
                       "VALUES (:s, 'p:dana', 'email', 'sent', ARRAY[now() - interval '2 days'])"), {"s": sid})
    for key in (analyst, risk):
        _call(client, token, "careers_mark", {"lead_key": key, "mark": "applied"})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", **INVITE})
    s = _season(client, token)
    assert s["warm"] == {"yes": {"applications": 1, "interviews": 1}, "no": {"applications": 1, "interviews": 0}}
    assert s["cover_letter"] == {"no": {"applications": 2, "interviews": 1}}
    assert s["hours"] == round((4 + 20 + careers_mcp.MESSAGE_MINUTES) / 60, 2)     # the message's minute counts too


def test_the_admin_rollup_sums_counts_and_names_no_one(client, app_engine, owner_engine, capsys):
    from studybuddy_server import careers_results
    token, sid, analyst, _ = _student(client, app_engine)
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", **INVITE})
    careers_results.show(owner_engine)
    out = capsys.readouterr().out
    assert "interviews" in out and "Acme" not in out and str(sid) not in out and "recruiting@" not in out
    careers_results.show(owner_engine, only=[sid])
    out = capsys.readouterr().out
    assert "interviews" in out and "Acme" not in out and str(sid) not in out and "recruiting@" not in out
    # Summed from exact minutes, the total agrees with the student's own figure (Codex: not 14.29 from 0.07 h).
    assert "1 students, 1 applications, 0.1 hours, 1 interviews, 15.00 interviews per hour" in out


def test_the_outcomes_migration_goes_down_and_back_up(pg_cluster):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine
    from studybuddy_server import db
    sock = pg_cluster["sock"]
    name = "studybuddy_" + uuid.uuid4().hex[:8]
    with create_engine(f"postgresql+psycopg://postgres@/postgres?host={sock}", isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}" OWNER studybuddy_owner'))
    url = f"postgresql+psycopg://studybuddy_owner@/{name}?host={sock}"
    db.migrate(url, app_password="app-pw", billing_password="billing-pw")
    cfg = Config()
    cfg.set_main_option("script_location", str(db.MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", url)
    owner = create_engine(url)
    table = "SELECT to_regclass('job_outcomes') IS NOT NULL"
    with owner.connect() as c:
        assert c.execute(text(table)).scalar()
    command.downgrade(cfg, "0106")
    with owner.connect() as c:
        assert not c.execute(text(table)).scalar()
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        assert c.execute(text(table)).scalar()
    owner.dispose()


def _week(client, token) -> dict:
    got, err = _call(client, token, "careers_read", {"what": "results"})
    assert not err, got
    return got["week"]


def test_an_interview_is_counted_once_at_its_first_date(client, app_engine):
    """Codex, PR 202: a second-round invite moved the first interview's date, and a student's offer deleted their
    interview, so one job was counted again in a later week."""
    from datetime import datetime, timedelta, timezone
    token, sid, analyst, risk = _student(client, app_engine)
    then = (datetime.now(timezone.utc) - timedelta(days=21)).isoformat()
    now = datetime.now(timezone.utc).isoformat()
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", **{**INVITE, "received": then}})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview",
                                          **{**INVITE, "subject": "Second round", "received": now}})
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "interview", "by": "student", "received": then})
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "offer", "by": "student", "received": now})
    assert _week(client, token)["interviews"] == 0 and _season(client, token)["interviews"] == 2
    applied, _ = _call(client, token, "careers_read", {"what": "applied"})
    assert {j["lead_key"]: j["outcome"] for j in applied["jobs"]}[risk] == "offer"      # the latest word is shown
    # The student's "nothing came" takes back what they said.
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "none", "by": "student"})
    assert _season(client, token)["interviews"] == 1


def test_nothing_came_does_not_make_an_application(client, app_engine):
    """Codex, PR 202: `none` on a job never sent marked it sent, adding an application and its minutes."""
    token, sid, analyst, _ = _student(client, app_engine)
    assert not _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "none"})[1]
    assert _season(client, token)["applications"] == 0
    applied, _ = _call(client, token, "careers_read", {"what": "applied"})
    assert applied["jobs"] == []


def test_an_agent_interview_then_a_student_offer_is_one_interview_at_its_first_date(client, app_engine):
    """Codex, PR 202 pass 2: the student's offer replaced the agent's marks, and with them the interview's date."""
    from datetime import datetime, timedelta, timezone
    token, sid, analyst, _ = _student(client, app_engine)
    then = (datetime.now(timezone.utc) - timedelta(days=21)).isoformat()
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", **{**INVITE, "received": then}})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "offer", "by": "student"})
    assert _week(client, token)["interviews"] == 0 and _season(client, token)["interviews"] == 1


def test_an_older_email_read_again_does_not_become_the_answer(client, app_engine):
    """Codex, PR 202 pass 2: rereading the invitation after the offer showed interview."""
    from datetime import datetime, timedelta, timezone
    token, sid, analyst, _ = _student(client, app_engine)
    invite = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
    offer = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", **{**INVITE, "received": invite}})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "offer", **{**INVITE, "received": offer}})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", **{**INVITE, "received": invite}})
    applied, _ = _call(client, token, "careers_read", {"what": "applied"})
    assert {j["lead_key"]: j["outcome"] for j in applied["jobs"]}[analyst] == "offer"


def test_the_week_starts_on_monday_on_the_students_campus(client, app_engine, monkeypatch):
    """Codex, PR 202 pass 2: Sunday 9 p.m. in New York is already Monday in UTC; it belongs to the week before."""
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    token, sid, analyst, _ = _student(client, app_engine)
    sunday_night = datetime(2026, 10, 11, 21, 0, tzinfo=ZoneInfo("America/New_York"))       # Monday 01:00 UTC
    monkeypatch.setattr(careers_mcp.campus, "now", lambda engine, s, at=None: sunday_night)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET sent_at = :t WHERE lead_key = :k"),
                  {"t": datetime(2026, 10, 9, 15, 0, tzinfo=timezone.utc), "k": analyst})       # that Friday
    assert _week(client, token)["applications"] == 1                    # the campus week began Monday 2026-10-05



def test_a_send_with_no_time_counts_in_the_season_and_never_breaks_the_week(client, app_engine):
    """Codex, PR 220: outreach.sends may hold a NULL; the week compared it and crashed."""
    token, sid, analyst, _ = _student(client, app_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO outreach (student_id, ref, channel, status, sends) "
                       "VALUES (:s, 'p:x', 'email', 'sent', ARRAY[now(), NULL]::timestamptz[])"), {"s": sid})
    got, err = _call(client, token, "careers_read", {"what": "results"})
    assert not err, got
    assert got["season"]["minutes"] == 2 * careers_mcp.MESSAGE_MINUTES and got["week"]["minutes"] == careers_mcp.MESSAGE_MINUTES


def test_the_funnel_counts_students_at_each_step_and_names_no_one(client, app_engine, owner_engine, capsys):
    """Step 8 (plan 2026-10-12, getting students): where students drop off, counts only."""
    from studybuddy_server import careers, careers_results
    token, sid, analyst, risk = _student(client, app_engine)
    from tests.server.test_careers import PROFILE
    from studybuddy_server import scorer
    careers.save_profile(app_engine, sid, scorer.Profile(**PROFILE))
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO resumes (student_id, filename, text, content_hash) VALUES (:s, 'r.txt', 'w', 'h')"),
                  {"s": sid})
        item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                              "VALUES (:s, 'tailored_resume', :k, 't', '{}') RETURNING id"), {"s": sid, "k": analyst}).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content) "
                       "VALUES (:s, :i, 'doc', 1, 'h', 'x')"), {"s": sid, "i": item})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", **INVITE})
    got = careers_results.funnel(owner_engine, only=[sid])
    # The resume's lines are not confirmed here, so the student is not set up yet (Codex, PR 217).
    assert got == [("careers on", 1), ("set up (resume, search, lines confirmed)", 0), ("first application written", 1),
                   ("first application sent", 1), ("first interview", 1), ("first offer", 0)]
    careers_results.show_funnel(owner_engine, only=[sid])
    out = capsys.readouterr().out
    assert "first interview: 1" in out and "Acme" not in out and str(sid) not in out


# What StudyBuddy Careers takes from career-ops (plan 2026-10-19, T3, T4, T5): three more readings of the same counts.

def test_the_fit_split_counts_both_bands_with_both_counts(client, app_engine):
    """T3: whether StudyBuddy's fit call predicts interviews, read off the fit split the agent's cut already fills."""
    token, sid, analyst, risk = _student(client, app_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET cut = CAST(:j AS jsonb) WHERE lead_key = :k"),
                  [{"k": analyst, "j": '{"fit": "strong"}'}, {"k": risk, "j": '{"fit": "partial"}'}])
    for key in (analyst, risk):
        _call(client, token, "careers_mark", {"lead_key": key, "mark": "applied"})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", **INVITE})
    assert _season(client, token)["fit"] == {"strong": {"applications": 1, "interviews": 1},
                                             "partial": {"applications": 1, "interviews": 0}}


def test_the_season_is_split_by_where_the_application_was_sent(client, app_engine):
    """T5: Greenhouse, Lever, Ashby, Workday or other, as the minutes read the address."""
    token, sid, analyst, risk = _student(client, app_engine)
    careers.paste(app_engine, sid, "Ops Intern\nAcme Labs, Boston", "https://jobs.lever.co/acme/3")
    careers.paste(app_engine, sid, "Data Intern\nAcme Data, Boston", "https://jobs.ashbyhq.com/acme/4")
    careers.paste(app_engine, sid, "Sales Intern\nAcme Sales, Boston", "https://acme.example/careers/5")
    careers.paste(app_engine, sid, "Odd Intern\nAcme Odd, Boston", "http://[::1")         # no address urlsplit reads
    with student_scope(app_engine, sid) as c:
        keys = list(c.execute(text("SELECT lead_key FROM job_leads")).scalars())
    for key in keys:
        _call(client, token, "careers_mark", {"lead_key": key, "mark": "applied"})
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "interview", **INVITE})
    assert _season(client, token)["by_host"] == {
        "greenhouse": {"applications": 1, "interviews": 0}, "workday": {"applications": 1, "interviews": 1},
        "lever": {"applications": 1, "interviews": 0}, "ashby": {"applications": 1, "interviews": 0},
        "other": {"applications": 2, "interviews": 0}}


def test_the_skills_most_often_missing_are_counted_once_a_posting(client, app_engine):
    """T4: across the postings marked not a fit and the partial fits, the five things most often asked for that the
    resume does not show, each counted once a posting, with how many postings were read. Information only."""
    token, sid, analyst, risk = _student(client, app_engine)
    for n in range(4):
        careers.paste(app_engine, sid, f"Intern {n}\nAcme {n}, Boston", f"https://acme.example/careers/{n}")
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO resumes (student_id, filename, text, content_hash) "
                       "VALUES (:s, 'r.txt', 'Excel and Python; Power BI dashboards', 'h')"), {"s": sid})
        keys = {r.title: r.lead_key for r in c.execute(text("SELECT title, lead_key FROM job_leads"))}
        cuts = [(analyst, '{"fit": "partial", "missing": ["SQL", "sql", "Tableau"]}', None),     # once a posting
                (risk, '{"fit": "weak", "missing": ["SQL"]}', False),                           # marked not a fit
                # Jev's cut stores what the posting asks; what the resume does not name is missing.
                (keys["Intern 0"], '{"grad_ok": 1, "asks": ["Excel", "SQL", "Tableau", "R"]}', False),
                (keys["Intern 1"], '{"fit": "strong", "missing": ["Go"]}', None),               # a strong fit: not read
                # Python and Power BI are on the resume and Apache Kafka added since the cut: none is missing now (Codex).
                (keys["Intern 2"], '{"fit": "partial", "missing": ["Rust", "Scala", "Java", "R", "Python", "Kafka", '
                 '"Power BI", "machine learning", "Apache Kafka"]}',
                 None),
                (keys["Intern 3"], '{"fit": "weak", "missing": ["Kotlin"]}', None)]             # weak, not marked: not read
        c.execute(text("UPDATE job_leads SET cut = CAST(:j AS jsonb), label = :l WHERE lead_key = :k"),
                  [{"k": k, "j": j, "l": label} for k, j, label in cuts])
        c.execute(text("UPDATE resumes SET extras = CAST(:e AS jsonb)"), {"e": '["Built Apache Kafka pipelines"]'})
        # Eight things on the resume before a ninth that is not: the ninth is counted (Codex, pass 3).
        c.execute(text("UPDATE job_leads SET cut = jsonb_set(cut, '{asks}', CAST(:a AS jsonb)) WHERE lead_key = :k"),
                  {"k": keys["Intern 0"], "a": '["Excel", ' + '"Power BI", ' * 8 + '"SQL", "Tableau", "R"]'})
    gaps = _season(client, token)["skill_gaps"]
    assert gaps == {"postings": 4, "skills": [{"skill": "SQL", "postings": 3}, {"skill": "R", "postings": 2},
                                              {"skill": "Tableau", "postings": 2}, {"skill": "Java", "postings": 1},
                                              {"skill": "machine learning", "postings": 1}]}


def test_a_submit_never_confirmed_is_listed_and_a_confirmation_email_marks_it_sent_at_its_time(client, app_engine):
    """2026-10-20: Valon and Ramp went out on 17 Oct, the agent reported pressing Submit and never confirmed, so they
    were never marked sent, and the agent read mail only for jobs marked sent: their confirmation emails were never
    looked for. A job with Submit pressed and nothing sent is listed under `submitted`; the confirmation email marks it
    applied at the email's time."""
    token, sid, analyst, risk = _student(client, app_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET fill = CAST(:f AS jsonb) WHERE lead_key = :k"),
                  {"k": analyst, "f": '{"pressed_submit": true, "at": "2026-10-17T21:34:05+00:00"}'})
    got, err = _call(client, token, "careers_read", {"what": "applied"})
    assert not err and got["jobs"] == []
    assert got["submitted"] == [{"lead_key": analyst, "title": "Summer Analyst", "company": "Acme Capital",
                                 "pressed": "2026-10-17T21:34:05+00:00"}]
    assert "submitted" in careers_mcp.RULES and "confirm" in careers_mcp.RULES
    got, err = _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "applied", "sender": "no-reply@ashbyhq.com",
                                                     "subject": "Thanks for applying", "received": "2026-10-17T21:40:00Z"})
    assert not err, got
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT sent_at = '2026-10-17T21:40:00Z' FROM job_leads WHERE lead_key = :k"),
                         {"k": analyst}).scalar_one()
    got, _ = _call(client, token, "careers_read", {"what": "applied"})
    assert [j["lead_key"] for j in got["jobs"]] == [analyst] and got["submitted"] == []
    # A time that is no time is refused, never guessed; with none, the mark is the student's own at now (as before).
    assert _call(client, token, "careers_mark", {"lead_key": risk, "mark": "applied", "received": "yesterday"})[1]
    assert not _call(client, token, "careers_mark", {"lead_key": risk, "mark": "applied"})[1]
