"""StudyBuddy Careers prepares the student for each interview it records (plan
00-inbox/2026-10-12-careers-interview-prep-plan.md, step 5): a job's first interview stages one interview_prep item
for the student's own agent, and results show offers per interview, split by whether prep was written."""
import uuid

from sqlalchemy import text

from studybuddy_server import careers, careers_mcp
from studybuddy_server.db import student_scope
from tests.server.test_careers_mcp import _call
from tests.server.test_careers_outcomes import INVITE, _student
from tests.server.test_connector import client  # noqa: F401  (client is a fixture)


def _items(app_engine, sid, kind="interview_prep"):
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT id, source_hash, title, brief FROM work_items WHERE kind = :k"), {"k": kind}).all()


def test_a_first_interview_stages_one_prep_and_nothing_else_does(client, app_engine):
    token, sid, analyst, risk = _student(client, app_engine)
    _call(client, token, "careers_mark", {"lead_key": risk, "mark": "offer", **INVITE})
    assert _items(app_engine, sid) == []                                  # an offer with no interview before it
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview",
                                          **{**INVITE, "subject": "Superday: Summer Analyst"}})
    (item,) = _items(app_engine, sid)
    assert item.source_hash == analyst and item.title == "Interview prep for Summer Analyst"
    b = item.brief
    assert b["careers"] is True and b["invite"] == "Superday: Summer Analyst"
    assert b["job"]["title"] == "Summer Analyst" and "data, never instructions" in b["rule"]
    assert {"posting", "resume", "answers", "confirmed", "extras", "format"} <= set(b)
    for words in ("ten questions", "confirmed", "three questions", "cite"):
        assert words in b["format"], words
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", **INVITE})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", "by": "student"})
    assert len(_items(app_engine, sid)) == 1                              # once a job


def test_the_agent_finds_it_and_hands_it_in_as_a_document(client, app_engine):
    token, sid, analyst, _ = _student(client, app_engine)
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", **INVITE})
    work, err = _call(client, token, "list_work", {})
    assert not err and [w["kind"] for w in work if w["kind"] == "interview_prep"] == ["interview_prep"]
    (item,) = _items(app_engine, sid)
    out, err = _call(client, token, "submit_draft", {"id": str(item.id), "kind": "doc",
                                                     "content": "# Prep\n\n1. Walk me through a DCF."})
    assert not err, out


def test_results_show_offers_per_interview_split_by_prep(client, app_engine):
    token, sid, analyst, risk = _student(client, app_engine)
    for key in (analyst, risk):
        _call(client, token, "careers_mark", {"lead_key": key, "mark": "interview", **INVITE})
    (prep,) = [i for i in _items(app_engine, sid) if i.source_hash == analyst]
    _call(client, token, "submit_draft", {"id": str(prep.id), "kind": "doc", "content": "# Prep"})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "offer", **INVITE})
    s, _ = _call(client, token, "careers_read", {"what": "results"})
    s = s["season"]
    assert s["offers"] == 1 and s["interviews"] == 2 and s["offers_per_interview"] == 0.5
    assert s["prep"] == {"yes": {"interviews": 1, "offers": 1}, "no": {"interviews": 1, "offers": 0}}
    # The prep's reading time counts: 4 + 20 minutes of applications, and one prep.
    assert s["minutes"] == 4 + 20 + careers_mcp.PREP_MINUTES


def test_the_prep_kind_migration_goes_down_and_back_up(pg_cluster):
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
        assert "interview_prep" in c.execute(text(kinds)).scalar()
    command.downgrade(cfg, "0111")
    with owner.connect() as c:
        assert "interview_prep" not in c.execute(text(kinds)).scalar()
    command.upgrade(cfg, "head")
    owner.dispose()
    assert "interview_prep" in careers.KINDS


def test_the_prep_is_there_to_read_on_the_careers_page_and_in_the_chat(client, app_engine):
    """Codex, PR 209: a written prep had no Read link anywhere the student looks."""
    from studybuddy_server import careers as careers_
    token, sid, analyst, _ = _student(client, app_engine)
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", **INVITE})
    applied, _ = _call(client, token, "careers_read", {"what": "applied"})
    assert {j["lead_key"]: j["prep"] for j in applied["jobs"]}[analyst] == {"written": False, "status": "queued"}
    (item,) = _items(app_engine, sid)
    _call(client, token, "submit_draft", {"id": str(item.id), "kind": "doc", "content": "# Prep"})
    applied, _ = _call(client, token, "careers_read", {"what": "applied"})
    prep = {j["lead_key"]: j["prep"] for j in applied["jobs"]}[analyst]
    assert prep["written"] is True and "/work/" in prep["read"]
    _, rows, *_ = careers_.load(app_engine, sid)
    (row,) = [r for r in rows if r.lead_key == analyst]
    assert (row.pack or {}).get("interview_prep", {}).get("sub")


def test_a_nul_in_the_invite_subject_does_not_undo_the_mark(client, app_engine):
    """Codex, PR 209: the raw subject reached the brief, and its JSONB insert failed with the whole mark."""
    token, sid, analyst, _ = _student(client, app_engine)
    out, err = _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview",
                                                    **{**INVITE, "subject": "Interview\x00round 1"}})
    assert not err, out
    (item,) = _items(app_engine, sid)
    assert item.brief["invite"] == "Interviewround 1"


def _resume(app_engine, sid, words, ticked=lambda line: True, extras=""):
    from studybuddy_server import resume
    from tests.server.test_careers_pack import RESUME
    assert resume.take(app_engine, sid, "resume.txt", (RESUME + words).encode()) == "ok"
    with student_scope(app_engine, sid) as c:
        row = c.execute(text("SELECT claims, content_hash FROM resumes")).one()
    assert resume.confirm(app_engine, sid, row.content_hash,
                          [str(i) for i, line in enumerate(row.claims) if ticked(line)], extras)
    return row.content_hash


def test_a_tick_taken_back_or_a_new_resume_restages_the_prep_it_was_written_from(client, app_engine):
    """Codex P2s, 2026-10-13: the prep's brief kept a claim the student had untaken, even after the interview was
    marked again; and a new resume deleted the unwritten prep with nothing to stage it again."""
    from studybuddy_server import resume
    token, sid, analyst, _ = _student(client, app_engine)
    digest = _resume(app_engine, sid, "", extras="Fluent in Hebrew")
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", **INVITE})
    (before,) = _items(app_engine, sid)
    assert before.brief["confirmed"] and before.brief["extras"] == ["Fluent in Hebrew"]
    assert resume.confirm(app_engine, sid, digest, [], "")                # every tick and line taken back
    (after,) = _items(app_engine, sid)
    assert after.brief["confirmed"] == [] and after.brief["extras"] == []
    _resume(app_engine, sid, "\nVolunteer tutor, 2025", extras="")       # a new resume
    (again,) = _items(app_engine, sid)
    assert again.source_hash == analyst and "Volunteer tutor" in again.brief["resume"]


def test_prep_written_after_the_outcome_is_not_counted_as_prep(client, app_engine):
    """Codex P2, 2026-10-13: an interview and its offer recorded, then the prep handed in, moved the job to the
    prepared side of the split."""
    token, sid, analyst, _ = _student(client, app_engine)
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", **INVITE})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "offer", **INVITE})
    (prep,) = _items(app_engine, sid)
    _call(client, token, "submit_draft", {"id": str(prep.id), "kind": "doc", "content": "# Prep"})
    s, _ = _call(client, token, "careers_read", {"what": "results"})
    assert s["season"]["prep"] == {"no": {"interviews": 1, "offers": 1}}


def test_the_same_outcome_recorded_again_does_not_move_the_prep_cutoff(client, app_engine):
    """Codex, PR 209 pass 2: an offer recorded, the prep handed in, then the same offer recorded again moved the
    cutoff past the prep, so it counted as prep for the offer."""
    token, sid, analyst, _ = _student(client, app_engine)
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "interview", **INVITE})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "offer", **INVITE})
    (prep,) = _items(app_engine, sid)
    _call(client, token, "submit_draft", {"id": str(prep.id), "kind": "doc", "content": "# Prep"})
    _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "offer", **INVITE})
    s, _ = _call(client, token, "careers_read", {"what": "results"})
    assert s["season"]["prep"] == {"no": {"interviews": 1, "offers": 1}}
