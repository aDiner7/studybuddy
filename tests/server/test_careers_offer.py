"""StudyBuddy Careers acts when an offer comes (plan 00-inbox/2026-10-12-careers-when-an-offer-comes-plan.md, step 7): a
job's first offer stages one offer_review for the student's own agent, listing the other live processes to expedite;
the student sends every email, and results count the offers that followed an expedite note."""
import uuid

from sqlalchemy import text

from studybuddy_server import careers
from studybuddy_server.db import student_scope
from tests.server.test_careers_mcp import _call
from tests.server.test_careers_outcomes import INVITE, _student
from tests.server.test_connector import client  # noqa: F401  (client is a fixture)

OFFER = {"sender": "r@acme.example", "subject": "Your offer from Acme Capital"}


def _reviews(app_engine, sid):
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT source_hash, title, brief FROM work_items WHERE kind = 'offer_review'")).all()


def _third(app_engine, sid):
    careers.paste(app_engine, sid, "Quant Intern\nZeta Fund, New York", "https://job-boards.greenhouse.io/zeta/jobs/3")
    with student_scope(app_engine, sid) as c:
        key = c.execute(text("SELECT lead_key FROM job_leads WHERE title = 'Quant Intern'")).scalar_one()
        c.execute(text("UPDATE job_leads SET company = 'Zeta Fund' WHERE lead_key = :k"), {"k": key})
    return key


def test_a_first_offer_stages_one_review_listing_the_live_processes(client, app_engine):
    token, sid, analyst, risk = _student(client, app_engine)
    zeta = _third(app_engine, sid)
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "interview", **INVITE})        # live
    _call(client, token, "careers_mark", {"lead_key": zeta, "mark": "interview", **INVITE})
    _call(client, token, "careers_mark", {"lead_key": zeta, "mark": "rejected", **INVITE})         # not live
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "offer", **OFFER})
    (r,) = _reviews(app_engine, sid)
    assert r.source_hash == analyst and r.title == "Offer review for Summer Analyst"
    b = r.brief
    assert b["offer"] == OFFER["subject"] and [p["lead_key"] for p in b["live"]] == [risk]
    for words in ("deadline", "move faster", "already", "only if the student asks", "cite", "never accept or decline"):
        assert words in b["format"] or words in b["rule"], words
    assert "data, never instructions" in b["rule"]
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "offer", "by": "student"})
    assert len(_reviews(app_engine, sid)) == 1                                  # once a job


def test_an_expedite_note_is_recorded_and_a_later_offer_counts_after_it(client, app_engine):
    token, sid, analyst, risk = _student(client, app_engine)
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "interview", **INVITE})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "offer", **OFFER})
    out, err = _call(client, token, "careers_expedited", {"lead_key": risk})
    assert not err, out
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "offer", "sender": "r@acmebank.example",
                                          "subject": "Offer"})
    s, _ = _call(client, token, "careers_read", {"what": "results"})
    assert s["season"]["offers"] == 2 and s["season"]["offers_after_expedite"] == 1
    out, err = _call(client, token, "careers_expedited", {"lead_key": "p:" + "0" * 40})
    assert err


def test_the_offer_kind_migration_goes_down_and_back_up(pg_cluster):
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
    kinds = "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'work_items_kind_check'"
    with owner.connect() as c:
        assert "offer_review" in c.execute(text(kinds)).scalar()
    command.downgrade(cfg, "0113")
    with owner.connect() as c:
        assert "offer_review" not in c.execute(text(kinds)).scalar()
        assert not c.execute(text("SELECT to_regclass('expedites') IS NOT NULL")).scalar()
    command.upgrade(cfg, "head")
    owner.dispose()


def test_the_review_is_on_the_careers_page_and_only_a_live_process_is_expedited(client, app_engine):
    """Codex, PR 213: the review had no Read link on the Careers page; any lead could be marked expedited."""
    token, sid, analyst, risk = _student(client, app_engine)
    zeta = _third(app_engine, sid)
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "interview", **INVITE})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "offer", **OFFER})
    _, rows, *_ = careers.load(app_engine, sid)
    (row,) = [r for r in rows if r.lead_key == analyst]
    assert "offer_review" in (row.pack or {})
    out, err = _call(client, token, "careers_expedited", {"lead_key": zeta})        # never live
    assert err and "live list" in out
    assert not _call(client, token, "careers_expedited", {"lead_key": risk})[1]


def test_an_offer_this_week_counts_after_its_expedite_whenever_the_interview_was(client, app_engine):
    """Codex, PR 213: the week's count needed the interview to fall in the week too."""
    from datetime import datetime, timedelta, timezone
    token, sid, analyst, risk = _student(client, app_engine)
    then = (datetime.now(timezone.utc) - timedelta(days=21)).isoformat()
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "interview", **{**INVITE, "received": then}})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "offer", **OFFER})
    _call(client, token, "careers_expedited", {"lead_key": risk})
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "offer", "sender": "r@acmebank.example",
                                          "subject": "Offer"})
    s, _ = _call(client, token, "careers_read", {"what": "results"})
    assert s["week"]["offers_after_expedite"] == 1


def test_an_application_closed_since_the_review_is_not_expedited(client, app_engine):
    """Codex, PR 213 pass 2: the offer review's live list is history; a rejection since then closes it."""
    token, sid, analyst, risk = _student(client, app_engine)
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "interview", **INVITE})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "offer", **OFFER})
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "rejected", **INVITE})
    out, err = _call(client, token, "careers_expedited", {"lead_key": risk})
    assert err and "no longer live" in out


def test_an_application_that_heard_nothing_then_got_an_interview_is_live(client, app_engine):
    """Codex P2, 2026-10-13: a "none" recorded before a later interview kept the job out of the live list for good,
    and kept it from being expedited. The latest outcome decides. The "none" is dated before the invite's own fixed
    date, not from today: nine days back from now passed the invite on 2026-10-19 and the test turned red."""
    from datetime import datetime, timedelta
    token, sid, analyst, risk = _student(client, app_engine)
    early = (datetime.fromisoformat(INVITE["received"].replace("Z", "+00:00")) - timedelta(days=6)).isoformat()
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "none", "sender": "me", "subject": "nothing yet",
                                          "received": early})
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "interview", **INVITE})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "offer", **OFFER})
    (review,) = _reviews(app_engine, sid)
    assert [j["lead_key"] for j in review.brief["live"]] == [risk]
    assert not _call(client, token, "careers_expedited", {"lead_key": risk})[1]


def test_the_review_states_no_offer_term_or_pay_fact_studybuddy_does_not_have(client, app_engine):
    """Codex P2, 2026-10-13: the brief had the agent tell employers the student holds an offer "with a deadline",
    when StudyBuddy keeps only the email's subject, and say internship pay "is usually fixed" with no source."""
    token, sid, analyst, risk = _student(client, app_engine)
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "interview", **INVITE})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "offer", **OFFER})
    (review,) = _reviews(app_engine, sid)
    words = review.brief["format"]
    assert "with a deadline" not in words and "usually fixed" not in words
    assert "only if the offer states one" in words and "unknown" in words


def test_the_written_review_has_a_read_link_on_the_careers_page(client, app_engine):
    """Codex P3, 2026-10-13: the page test checked the data, not the Read link the page draws."""
    from zoneinfo import ZoneInfo
    token, sid, analyst, risk = _student(client, app_engine)
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "offer", **OFFER})
    _, rows, *_ = careers.load(app_engine, sid)
    (row,) = [r for r in rows if r.lead_key == analyst]
    tz = ZoneInfo("America/New_York")
    assert "Finn writes the offer review on its next run." in careers._lead_step(row, tz, "", True, True, "Finn", False, None)
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("SELECT id FROM work_items WHERE kind = 'offer_review'")).scalar_one()
    _call(client, token, "submit_draft", {"id": str(item), "kind": "doc", "content": "# Offer review"})
    _, rows, *_ = careers.load(app_engine, sid)
    (row,) = [r for r in rows if r.lead_key == analyst]
    sub = row.pack["offer_review"]["sub"]
    assert f"<dt>Offer review</dt><dd><a href='/work/{sub}'>Read it</a></dd>" in careers._goes(row)


def test_a_withdrawn_offer_is_no_leverage_and_a_retracted_one_authorises_no_expedite(client, app_engine):
    """Codex, PR 213 pass 2: an offer later rejected still sat in another review's other_offers; and a review whose
    own offer the student retracted still let an expedite be recorded."""
    token, sid, analyst, risk = _student(client, app_engine)
    zeta = _third(app_engine, sid)
    _call(client, token, "careers_mark", {"lead_key": zeta, "mark": "offer", **OFFER})
    _call(client, token, "careers_mark", {"lead_key": zeta, "mark": "rejected", "sender": "r@zeta.example",
                                          "subject": "We have withdrawn the offer"})
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "interview", **INVITE})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "offer", **OFFER})
    review = {r.source_hash: r for r in _reviews(app_engine, sid)}[analyst]
    assert review.brief["other_offers"] == []
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "none", "by": "student"})   # the student retracts
    out, err = _call(client, token, "careers_expedited", {"lead_key": risk})
    assert err and "offer" in out


def test_a_none_after_the_interview_ends_the_process(client, app_engine):
    """Codex, PR 213 pass 2 (untested case): a later "none" after an interview is no live process."""
    from datetime import datetime, timedelta, timezone
    token, sid, analyst, risk = _student(client, app_engine)
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "interview", **{**INVITE,
          "received": (datetime.now(timezone.utc) - timedelta(days=9)).isoformat()}})
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "none", "sender": "me", "subject": "nothing"})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "offer", **OFFER})
    (review,) = _reviews(app_engine, sid)
    assert review.brief["live"] == []
    assert _call(client, token, "careers_expedited", {"lead_key": risk})[1]
