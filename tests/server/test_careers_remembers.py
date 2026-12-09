"""Careers remembers past applications (decision 2026-10-20): a new application's brief carries what the student
already sent the same company, and the Jobs page says they applied there before."""
from sqlalchemy import text

from studybuddy_server import careers, careers_mcp
from studybuddy_server.db import student_scope
from tests.server.test_careers import _admin
from tests.server.test_careers_pack import POSTING, FakeModel, _fit, _items, _ready
from tests.server.test_connector import _tool


def _sorted_by_studybuddy(app_engine, sid) -> None:
    """StudyBuddy's own first sort, as the pack tests have it, not the student's agent's."""
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE preferences SET agent_path = false"))


def _paste(app_engine, sid, title: str, company: str, link: str) -> str:
    careers.paste(app_engine, sid, POSTING.replace("Summer Analyst, Investment Banking", title, 1), link)
    with student_scope(app_engine, sid) as c:
        return c.execute(text("UPDATE job_leads SET company = :c WHERE title = :t RETURNING lead_key"),
                         {"c": company, "t": title}).scalar_one()


def test_a_new_application_is_written_against_what_was_sent_to_the_same_company(owner_engine, app_engine,
                                                                                billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    _sorted_by_studybuddy(app_engine, sid)
    first = _paste(app_engine, sid, "Summer Analyst", "Acme Capital", "https://acme.example/jobs/1")
    assert careers.score_new(app_engine, sid, FakeModel()) == 1 and _fit(boss, tok, app_engine, sid) == 1
    answers = next(i for i in _items(app_engine, sid) if i.kind == "application_answers")
    assert "history" not in answers.brief and "`history`" not in answers.brief["rule"]     # nothing sent yet
    out, err = _tool(boss, tok, "submit_draft", {"id": str(answers.id), "kind": "doc", "content": "Why this role: models."})
    assert not err, out
    careers.sent(app_engine, sid, first, True)
    careers_mcp._mark(app_engine, sid, {"lead_key": first, "mark": "interview"})                 # the agent read an invite
    careers_mcp._mark(app_engine, sid, {"lead_key": first, "mark": "rejected", "by": "student"})  # theirs wins

    # The same company spelt with its suffix, and another company.
    again = _paste(app_engine, sid, "Risk Intern", "Acme Capital Inc.", "https://acme.example/jobs/2")
    other = _paste(app_engine, sid, "Markets Intern", "Beta Bank", "https://beta.example/jobs/3")
    assert careers.score_new(app_engine, sid, FakeModel()) == 2 and _fit(boss, tok, app_engine, sid) == 2
    briefs = {(i.source_hash, i.kind): i.brief for i in _items(app_engine, sid)}
    with student_scope(app_engine, sid) as c:
        sent = c.execute(text("SELECT sent_at FROM job_leads WHERE lead_key = :k"), {"k": first}).scalar_one()
    for kind in ("tailored_resume", "application_answers"):
        b = briefs[(again, kind)]
        assert b["history"] == [{"title": "Summer Analyst", "sent": f"{sent:%Y-%m-%d}", "status": "rejected",
                                 "answers": "Why this role: models."}]
        assert careers.HISTORY_RULE in b["rule"]
        assert "history" not in briefs[(other, kind)] and careers.HISTORY_RULE not in briefs[(other, kind)]["rule"]
    assert "history" not in briefs[(first, "application_answers")]                       # never a job's own

    page = boss.get("/careers?s=apply").text                     # staged, it is under Apply
    assert page.count("Applied here before: Summer Analyst, ") == 1 and ", rejected</p>" in page


def test_history_keeps_the_newest_three_and_only_the_newest_carries_its_answers(owner_engine, app_engine,
                                                                               billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, _ = _ready(boss, app_engine)
    keys = [_paste(app_engine, sid, f"Analyst {i}", "Acme", f"https://acme.example/jobs/{i}") for i in range(5)]
    with student_scope(app_engine, sid) as c:
        for i, k in enumerate(keys[:4]):               # four sent, a day apart; the fifth is the new one
            c.execute(text("UPDATE job_leads SET sent_at = now() - make_interval(days => :d) WHERE lead_key = :k"),
                      {"d": 10 - i, "k": k})
        past = careers.history(c, sid)
    assert [h["title"] for h in past["acme"]] == ["Analyst 3", "Analyst 2", "Analyst 1"]
    got = careers._history_for(past, keys[4], "ACME, Inc.")
    assert [h["title"] for h in got] == ["Analyst 3", "Analyst 2", "Analyst 1"]
    assert "answers" in got[0] and not any("answers" in h for h in got[1:])
    assert [h["title"] for h in careers._history_for(past, keys[3], "Acme")] == ["Analyst 2", "Analyst 1"]
    assert careers._history_for(past, keys[4], "") == [] and careers._history_for(past, keys[4], "Acme Bank") == []


# Careers watches postings (decision 2026-10-20): the agent is handed the strong new matches the student has not been
# told of, tells a student who is present, and marks each told; the Jobs page shows them until Got it.
import json  # noqa: E402

from studybuddy_server import resume, scorer  # noqa: E402
from tests.server.test_careers import PROFILE  # noqa: E402
from tests.server.test_careers_mcp import _call  # noqa: E402
from tests.server.test_careers_outcomes import _student as _muse_student  # noqa: E402
from tests.server.test_careers_pack import FIT  # noqa: E402
from tests.server.test_careers_resume import RESUME  # noqa: E402
from tests.server.test_connector import _csrf, client  # noqa: E402,F401  (client is a fixture)


def _searching(app_engine, sid, profile: dict | None = None) -> None:
    """A search and a resume: the present question a cut must have answered to be a new match."""
    careers.save_profile(app_engine, sid, scorer.Profile(**(profile or PROFILE)))
    with student_scope(app_engine, sid) as c:
        has = c.execute(text("SELECT count(*) FROM resumes")).scalar_one()
    if not has:
        assert resume.take(app_engine, sid, "resume.txt", RESUME.encode()) == "ok"


FIRST_CUT = {"role": "internship", "role_confidence": 0.95, "in_field": 0.95, "place_ok": 0.95}


def _cut(app_engine, sid, key: str, cut: dict, ago: str = "1 hour") -> None:
    """The job read against the present search and resume, with `cut`, `ago`."""
    with student_scope(app_engine, sid) as c:
        p = careers._profile(c.execute(text("SELECT careers_profile FROM preferences")).scalar_one())
        rh = c.execute(text("SELECT content_hash FROM resumes")).scalar_one()
        ph = c.execute(text("SELECT md5(posting) FROM job_leads WHERE lead_key = :k"), {"k": key}).scalar_one()
        c.execute(text("UPDATE job_leads SET cut = CAST(:c AS jsonb), cut_version = :cv, score_version = :sv, "
                       "score = coalesce(score, CAST(:sc AS jsonb)), received_at = now() - CAST(:a AS interval) "
                       "WHERE lead_key = :k"),
                  {"c": json.dumps(cut), "cv": careers._cut_version(p, rh, ph), "sv": p.version(), "a": ago, "k": key,
                   "sc": json.dumps(FIRST_CUT)})


def _whoami(client, token) -> dict:
    got, err = _call(client, token, "careers_whoami", {})
    assert not err, got
    return got


def _new_line(page: str) -> str:
    return page.split("New since you last looked:</b>")[1].split("</form>")[0] if "New since you last looked:" in page else ""


def test_the_agent_is_handed_new_matches_until_it_says_it_told_the_student(client, app_engine):
    token, sid, analyst, risk = _muse_student(client, app_engine)
    _searching(app_engine, sid)
    assert "new_matches" not in _whoami(client, token)                            # nothing read against the resume yet
    _cut(app_engine, sid, analyst, FIT)
    _cut(app_engine, sid, risk, {**FIT, "grad_ok": 0.05})                         # hidden: another graduation year
    me = _whoami(client, token)
    assert me["new_matches"] == [{"lead_key": analyst, "title": "Summer Analyst", "company": "Acme Capital"}]
    assert "If the student is in this conversation" in me["new_matches_rule"]
    got, err = _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "told"})
    assert not err and got == {"lead_key": analyst, "mark": "told"}, got
    assert "new_matches" not in _whoami(client, token)
    # A job that comes later is new; telling the student of one job tells them of no other.
    _cut(app_engine, sid, risk, FIT, ago="1 minute")
    assert [j["lead_key"] for j in _whoami(client, token)["new_matches"]] == [risk]
    assert not _call(client, token, "careers_mark", {"lead_key": risk, "mark": "told"})[1]
    assert "new_matches" not in _whoami(client, token)
    out, err = _call(client, token, "careers_mark", {"lead_key": "p:" + "0" * 40, "mark": "told"})
    assert err and "no such job" in out


def test_a_cut_of_an_old_search_or_resume_is_no_new_match(client, app_engine):
    """Codex, 2026-10-20: the rule staging writes by (careers.passed), so a stale pass is never announced."""
    token, sid, analyst, _ = _muse_student(client, app_engine)
    _searching(app_engine, sid)
    _cut(app_engine, sid, analyst, FIT)
    assert _whoami(client, token)["new_matches"]
    _searching(app_engine, sid, {**PROFILE, "places": "Chicago"})                 # a new search: a new question
    assert "new_matches" not in _whoami(client, token)
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT told_at FROM job_leads WHERE lead_key = :k"), {"k": analyst}).scalar() is None


def test_an_older_pass_behind_many_newer_misses_is_still_found(client, app_engine):
    """Codex, 2026-10-20: the pass is judged before any cut of the list."""
    token, sid, analyst, _ = _muse_student(client, app_engine)
    _searching(app_engine, sid)
    _cut(app_engine, sid, analyst, FIT, ago="3 days")
    for i in range(35):
        careers.paste(app_engine, sid, f"Weak Intern {i}\nOther Co\n\nWords {i}.", f"https://other.example/{i}")
        with student_scope(app_engine, sid) as c:
            k = c.execute(text("SELECT lead_key FROM job_leads WHERE title = :t"), {"t": f"Weak Intern {i}"}).scalar_one()
        _cut(app_engine, sid, k, {**FIT, "fit": "weak"}, ago=f"{i + 1} minutes")
    assert [j["lead_key"] for j in _whoami(client, token)["new_matches"]] == [analyst]


def test_a_match_past_the_five_shown_is_still_new_once_they_are_told(owner_engine, app_engine, billing_engine,
                                                                       migrated_db):
    """Codex, 2026-10-20: told is kept per job, so the sixth match is not swallowed by telling of the five."""
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, _ = _ready(boss, app_engine)
    keys = [_paste(app_engine, sid, f"Analyst {i}", "Acme", f"https://acme.example/jobs/{i}") for i in range(6)]
    for i, k in enumerate(keys):
        _cut(app_engine, sid, k, FIT, ago=f"{10 - i} minutes")                      # Analyst 5 the newest
    first = _new_line(boss.get("/careers").text)
    assert [f"Analyst {i} at Acme<" in first for i in range(6)] == [False, True, True, True, True, True]
    assert _new_line(boss.get("/careers").text) == first                          # fetched again: nothing told
    shown = [k for k in keys[1:]]
    assert boss.post("/careers/told", data={"csrf": _csrf(boss), "key": shown}).status_code == 303
    again = _new_line(boss.get("/careers").text)
    assert "Analyst 0 at Acme</a>" in again and "—" not in again and "Analyst 5" not in again
    assert boss.post("/careers/told", data={"csrf": "wrong", "key": keys[:1]}).status_code == 403
    assert boss.post("/careers/told", data={"csrf": _csrf(boss), "key": keys[:1]}).status_code == 303
    assert "New since you last looked:" not in boss.get("/careers").text


def test_a_job_the_employer_answered_is_new_to_neither_the_page_nor_the_agent(client, app_engine):
    """Codex, 2026-10-20: one rule for both. `none` leaves a job unsent, and it is still not new."""
    token, sid, analyst, risk = _muse_student(client, app_engine)
    _searching(app_engine, sid)
    _cut(app_engine, sid, analyst, FIT)
    assert not _call(client, token, "careers_mark", {"lead_key": analyst, "mark": "none", "by": "student"})[1]
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT sent_at FROM job_leads WHERE lead_key = :k"), {"k": analyst}).scalar() is None
        rh = c.execute(text("SELECT content_hash FROM resumes")).scalar_one()
    assert "new_matches" not in _whoami(client, token)
    _, rows, _, profile = careers.leads(app_engine, sid)
    assert careers.page_new(rows, profile, rh) == []


def test_a_new_match_is_never_one_sent_said_no_to_closed_or_old(client, app_engine):
    token, sid, analyst, risk = _muse_student(client, app_engine)
    _searching(app_engine, sid)
    _cut(app_engine, sid, analyst, FIT)
    _cut(app_engine, sid, risk, FIT, ago="8 days")                                # a week back at most
    assert [j["lead_key"] for j in _whoami(client, token)["new_matches"]] == [analyst]
    for mark in ("applied", "not_a_fit", "closed"):
        with student_scope(app_engine, sid) as c:
            c.execute(text("UPDATE job_leads SET sent_at = NULL, label = NULL, closed_at = NULL"))
        assert not _call(client, token, "careers_mark", {"lead_key": analyst, "mark": mark})[1]
        assert "new_matches" not in _whoami(client, token), mark


def test_the_companies_the_student_named_come_first_and_at_most_five(owner_engine, app_engine):
    profile = scorer.Profile(**{**PROFILE, "companies": "Zeta Bank"})
    v = lambda ph: careers._cut_version(profile, "r1", ph)                        # noqa: E731
    raw = [{"lead_key": f"k{i}", "title": f"Intern {i}", "company": "Alpha" if i else "Zeta Bank", "cut": FIT,
            "score_version": profile.version(), "posting_hash": f"h{i}", "cut_version": v(f"h{i}"), "score": FIRST_CUT,
            "source": "paste"} for i in range(7)][::-1]
    raw.append({**raw[0], "lead_key": "weak", "company": "Zeta Bank", "cut": {**FIT, "fit": "weak"}})
    got = careers.new_matches(raw, profile, "r1")
    assert [j["lead_key"] for j in got] == ["k0", "k6", "k5", "k4", "k3"]        # the named one first, then newest
    assert careers.new_matches(raw, profile, "r2") == []                          # another resume: another question
    assert careers.new_matches(raw, None, "r1") == [] and careers.new_matches(None, profile, None) == []


def _listing(app_engine, sid, title: str, company: str, place: str, n: int, source: str = "alert") -> str:
    """A job email's listing (not a paste: listings of one job are one job), with a posting and a passing first cut."""
    key = f"a:verify{n:04d}"
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, place, link, source, posting, "
                       "received_at, score) VALUES (:s, :k, :t, :c, :p, :l, :src, :x, now(), CAST(:sc AS jsonb))"),
                  {"s": sid, "k": key, "t": title, "c": company, "p": place, "l": f"https://jobs.example/{n}",
                   "src": source, "x": f"{title} at {company}. Excel.",
                   "sc": json.dumps(FIRST_CUT)})
    return key


def test_a_job_the_first_cut_hides_is_no_new_match(client, app_engine):
    """Codex pass 3: staging's first cut too (_to_cut): a rescore that hides the job outranks its old pass."""
    token, sid, _, _ = _muse_student(client, app_engine)
    _searching(app_engine, sid)
    key = _listing(app_engine, sid, "Analyst Intern", "Delta Bank", "New York", 1)
    _cut(app_engine, sid, key, FIT)
    assert [j["lead_key"] for j in _whoami(client, token)["new_matches"]] == [key]
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET score = jsonb_set(score, '{place_ok}', '0.01') WHERE lead_key = :k"),
                  {"k": key})
    assert "new_matches" not in _whoami(client, token)


def test_listings_of_one_job_are_one_match_and_none_once_any_is_sent(client, app_engine):
    """Codex pass 3: same_job and done_jobs, as staging has them."""
    token, sid, _, _ = _muse_student(client, app_engine)
    _searching(app_engine, sid)
    keys = [_listing(app_engine, sid, "Analyst Intern", "Delta Bank", "New York", n) for n in range(5)]
    other = _listing(app_engine, sid, "Risk Intern", "Delta Bank", "New York", 9)
    for i, k in enumerate(keys + [other]):
        _cut(app_engine, sid, k, FIT, ago=f"{10 - i} minutes")
    got = [j["lead_key"] for j in _whoami(client, token)["new_matches"]]
    assert got == [other, keys[-1]]                                              # one slot for the five listings
    with student_scope(app_engine, sid) as c:                                    # another listing of it was sent
        c.execute(text("UPDATE job_leads SET sent_at = now() - interval '20 days', received_at = now() - interval "
                       "'30 days' WHERE lead_key = :k"), {"k": keys[0]})
    assert [j["lead_key"] for j in _whoami(client, token)["new_matches"]] == [other]


def test_applied_here_before_reaches_past_the_newest_leads_the_page_draws(owner_engine, app_engine, billing_engine,
                                                                          migrated_db):
    """Codex pass 3: the page's Applied here before reads every sent job, not only the SHOWN it draws."""
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, _ = _ready(boss, app_engine)
    old = _paste(app_engine, sid, "Summer Analyst", "Acme Capital", "https://acme.example/jobs/old")
    new = _paste(app_engine, sid, "Risk Intern", "Acme Capital", "https://acme.example/jobs/new")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET sent_at = now() - interval '60 days', received_at = now() - interval "
                       "'70 days' WHERE lead_key = :k"), {"k": old})
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, place, source, received_at) "
                       "SELECT :s, 'a:filler' || g, 'Filler ' || g, 'Other', '', 'alert', now() - interval '1 day' "
                       "FROM generate_series(1, :n) g"), {"s": sid, "n": careers.SHOWN + 5})
        c.execute(text("UPDATE job_leads SET received_at = now() WHERE lead_key = :k"), {"k": new})
    page = boss.get("/careers").text
    assert "Applied here before: Summer Analyst, " in page and "Summer Analyst</a>" not in page   # not drawn itself


def test_a_job_told_of_by_one_listing_is_not_told_again_by_another(client, app_engine):
    """Codex pass 4: told holds for the job, every listing of it; an unrelated match stays new."""
    token, sid, _, _ = _muse_student(client, app_engine)
    _searching(app_engine, sid)
    older = _listing(app_engine, sid, "Analyst Intern", "Delta Bank", "New York", 1)
    newer = _listing(app_engine, sid, "Analyst Intern", "Delta Bank", "New York", 2)
    other = _listing(app_engine, sid, "Risk Intern", "Delta Bank", "New York", 3)
    for k, ago in ((older, "30 minutes"), (newer, "20 minutes"), (other, "40 minutes")):
        _cut(app_engine, sid, k, FIT, ago=ago)
    assert [j["lead_key"] for j in _whoami(client, token)["new_matches"]] == [newer, other]
    assert not _call(client, token, "careers_mark", {"lead_key": newer, "mark": "told"})[1]
    assert [j["lead_key"] for j in _whoami(client, token)["new_matches"]] == [other]


def test_careers_off_hands_the_agent_no_new_matches(client, app_engine):
    """Codex pass 4: off keeps the search and resume, and announces nothing."""
    token, sid, analyst, _ = _muse_student(client, app_engine)
    _searching(app_engine, sid)
    _cut(app_engine, sid, analyst, FIT)
    assert _whoami(client, token)["new_matches"]
    careers.switch(app_engine, sid, False)
    assert "new_matches" not in _whoami(client, token)
    careers.switch(app_engine, sid, True)
    assert _whoami(client, token)["new_matches"]


def test_the_page_reads_the_history_once_not_once_a_job(owner_engine, app_engine, billing_engine, migrated_db):
    """Codex pass 4: the whole history rides on the first row only, as the resume does."""
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, _ = _ready(boss, app_engine)
    for n in range(4):
        _paste(app_engine, sid, f"Analyst {n}", "Acme", f"https://acme.example/jobs/{n}")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET sent_at = now() WHERE title = 'Analyst 0'"))
    rows = careers.load(app_engine, sid)[1]
    assert len(rows) == 4 and [r.done is not None for r in rows] == [True, False, False, False]
    assert [d["title"] for d in rows[0].done] == ["Analyst 0"]
