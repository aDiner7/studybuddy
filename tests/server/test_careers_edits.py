"""Careers: the critique is a list of edits the student accepts (decision
2026-10-01, the critique is edits the student accepts, and the agent writes
the accepted resume in LaTeX; slice 1). The agent hands StudyBuddy each change as
the line as it is and the line as it could be, with a blank in square
brackets where only the student knows the figure. The student takes or
skips each on the Careers page and fills its blanks. Nothing is rewritten
yet: that is slice 2."""
from sqlalchemy import event, text

from studybuddy_server import careers, resume
from studybuddy_server.db import student_scope
from tests.server.test_careers import CAREERS_PAGE_QUERIES, _admin, _on
from tests.server.test_careers_resume import GOOD, RESUME, _row, _upload
from tests.server.test_connector import _connect, _csrf, _sid, _sign_in, _tool, client  # noqa: F401  (client is a fixture)

EDITS = [
    {"was": "- Built a discounted cash flow model covering 14 portfolio companies",
     "now": "- Built a discounted cash flow model covering 14 portfolio companies, used by [who used it] to [what it decided]",
     "why": "It says what you built and not what it was for."},
    {"was": "Campus Investment Club — Treasurer, 2025 to present",
     "now": "Campus Investment Club — Treasurer, [month] 2025 to present",
     "why": "A month makes the role's length plain."},
    {"was": "Excel, Python, SQL, Bloomberg Terminal", "now": "Python, SQL, Excel, Bloomberg Terminal",
     "why": "Lead with what the roles you want ask for. <script>alert(1)</script>"},
    {"was": "GPA 3.71; Dean's List 2025", "now": "", "why": "Drop it if you would rather not show it."},
]


def _boss(migrated_db, app_engine, billing_engine):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid = _sid(boss, app_engine)
    _on(app_engine, sid)
    _, tok = _connect(boss)
    _upload(boss)
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("SELECT id, brief FROM work_items WHERE kind = 'resume_critique'")).one()
    return boss, sid, tok["access_token"], item


def _edits(app_engine, sid):
    return _row(app_engine, sid)["edits"]


def test_the_agent_hands_in_the_critique_as_edits_and_each_is_a_line_of_the_resume(owner_engine, app_engine, billing_engine,
                                                                                   migrated_db):
    boss, sid, tok, item = _boss(migrated_db, app_engine, billing_engine)
    assert "submit_resume_edits" in item.brief["format"] and "square brackets" in item.brief["format"]
    # A line that is not on the resume cannot be changed: refused by its words, and nothing is kept.
    out, err = _tool(boss, tok, "submit_resume_edits", {"id": str(item.id), "checklist": GOOD, "edits": [
        EDITS[0], {"was": "Led a team of 40 engineers", "now": "Led 40 engineers", "why": "Shorter."}]})
    assert err and "Led a team of 40 engineers" in out and "as the resume has it" in out
    assert _edits(app_engine, sid) is None
    out, err = _tool(boss, tok, "submit_resume_edits", {"id": str(item.id), "checklist": GOOD, "edits": EDITS, "notes_to_student": "Four changes."})
    assert not err, out
    kept = _edits(app_engine, sid)
    assert [(e["was"], e["now"], e["why"]) for e in kept] == [(e["was"], e["now"], e["why"]) for e in EDITS]
    assert all(e["take"] is None and e["fills"] == [] for e in kept)
    with student_scope(app_engine, sid) as c:      # the item is written, and what was handed in can still be read
        assert c.execute(text("SELECT status FROM work_items WHERE id = :i"), {"i": item.id}).scalar_one() == "done"
        sub = c.execute(text("SELECT kind, content, meta FROM submissions WHERE item_id = :i"), {"i": item.id}).one()
    assert sub.kind == "doc" and "Campus Investment Club" in sub.content and sub.meta["notes_to_student"] == "Four changes."
    # The same edits again are the same critique: the student's answers are not wiped by a retry.
    assert boss.post("/careers/edits", data={"csrf": _csrf(boss), "resume": _row(app_engine, sid)["content_hash"],
                                             "take2": "yes"}).status_code == 303
    out, err = _tool(boss, tok, "submit_resume_edits", {"id": str(item.id), "checklist": GOOD, "edits": EDITS, "notes_to_student": "Four changes."})
    assert not err and out["duplicate"] and _edits(app_engine, sid)[2]["take"] is True
    # Any other item is not a critique; a critique with nothing in it is not one either.
    for bad in ({"id": str(item.id), "checklist": GOOD, "edits": []}, {"id": "00000000-0000-0000-0000-000000000000", "checklist": GOOD, "edits": EDITS[:1]},
                {"id": str(item.id), "checklist": GOOD, "edits": [{**EDITS[0], "extra": 1}]}, {"id": str(item.id), "checklist": GOOD, "edits": [EDITS[0]] * 13},
                {"id": str(item.id), "checklist": GOOD, "edits": [{"was": "", "now": "A new line", "why": "Add it."}]}):
        assert _tool(boss, tok, "submit_resume_edits", bad)[1], bad


def test_the_student_takes_or_skips_each_edit_and_fills_its_blanks(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, item = _boss(migrated_db, app_engine, billing_engine)
    assert "Suggested edits" not in boss.get("/careers/info").text
    assert not _tool(boss, tok, "submit_resume_edits", {"id": str(item.id), "checklist": GOOD, "edits": EDITS})[1]
    page = boss.get("/careers/info").text
    part = page.split("<h2>Suggested edits</h2>")[1].split("<h2>")[0]
    for said in ("As it is", "As it could be", "covering 14 portfolio companies, used by [who used it] to [what it decided]",
                 "aria-label='who used it'", "aria-label='what it decided'", "aria-label='month'", "Remove this line",
                 "&lt;script&gt;alert(1)&lt;/script&gt;", "name=take0 value=yes", "name=take3 value=no"):
        assert said in part, said
    assert "<script>alert" not in page and part.count("type=radio") == 8 and part.count("type=text") == 3
    # The page says who sorts the jobs as it is since Jev (2026-10-01), and that a resume never goes there.
    assert "to TypeSafe's Jev model, or to Anthropic's Claude when Jev is not in use" in page and "never to TypeSafe" in page
    digest = _row(app_engine, sid)["content_hash"]
    # Taken with its blanks filled; taken with a blank left empty, which is not taken; skipped; left alone.
    r = boss.post("/careers/edits", data={"csrf": _csrf(boss), "resume": digest,
                                          "take0": "yes", "fill0_0": " the investment committee ", "fill0_1": "size two positions",
                                          "take1": "yes", "fill1_0": "", "take2": "no"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/careers/info?edits=fill#resume"
    kept = _edits(app_engine, sid)
    assert (kept[0]["take"], kept[0]["fills"]) == (True, ["the investment committee", "size two positions"])
    assert (kept[1]["take"], kept[2]["take"], kept[3]["take"]) == (None, False, None)
    assert resume.filled(kept[0]) == ("- Built a discounted cash flow model covering 14 portfolio companies, used by "
                                      "the investment committee to size two positions")
    page = boss.get("/careers/info?edits=fill").text
    assert "Fill every blank of an edit to take it" in page and "value='the investment committee'" in page
    assert "name=take0 value=yes checked" in page and "name=take2 value=no checked" in page
    assert "1 taken, 1 skipped, 2 to decide" in page
    # A filled blank is the student's own words: brackets and markup in it stay words.
    boss.post("/careers/edits", data={"csrf": _csrf(boss), "resume": digest, "take1": "yes", "fill1_0": "<b>March</b> [x]"})
    kept = _edits(app_engine, sid)
    assert kept[1]["take"] is True and kept[1]["fills"] == ["<b>March</b> [x]"] and kept[0]["take"] is None   # the form is the whole answer
    assert "&lt;b&gt;March&lt;/b&gt;" in boss.get("/careers/info").text
    # The page was of another resume, a wrong token, or not an admin: nothing is saved.
    assert boss.post("/careers/edits", data={"csrf": _csrf(boss), "resume": "0" * 64, "take2": "yes"},
                     follow_redirects=False).headers["location"] == "/careers/info?edits=0#resume"
    assert boss.post("/careers/edits", data={"csrf": "wrong", "resume": digest, "take2": "yes"}).status_code == 403
    assert _edits(app_engine, sid)[1]["take"] is True
    queries: list[str] = []
    count = lambda *a: queries.append(a[2])     # noqa: E731
    event.listen(app_engine, "before_cursor_execute", count)
    try:
        boss.get("/careers")
    finally:
        event.remove(app_engine, "before_cursor_execute", count)
    assert len(queries) == CAREERS_PAGE_QUERIES                               # the edits ride on the resume's own row


def test_edits_are_of_one_resume_and_go_when_it_does(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, item = _boss(migrated_db, app_engine, billing_engine)
    assert not _tool(boss, tok, "submit_resume_edits", {"id": str(item.id), "checklist": GOOD, "edits": EDITS})[1]
    _upload(boss)                                                              # the same words: the edits stay
    assert len(_edits(app_engine, sid)) == 4
    _upload(boss, body=RESUME.replace("14 portfolio", "15 portfolio"))         # other words: they were about the old ones
    assert _edits(app_engine, sid) is None and "Suggested edits" not in boss.get("/careers/info").text
    # The old critique's item is of the old resume: its edits are refused, not laid over the new one.
    out, err = _tool(boss, tok, "submit_resume_edits", {"id": str(item.id), "checklist": GOOD, "edits": EDITS[1:2]})
    assert err and _edits(app_engine, sid) is None


def test_a_student_who_is_not_an_admin_cannot_post_edits_and_the_tool_is_listed(client, app_engine):
    _sign_in(client)
    assert client.post("/careers/edits", data={"csrf": _csrf(client), "resume": "x"}).status_code == 403
    from studybuddy_server import mcp, tools
    assert "submit_resume_edits" in tools.REGISTRY and "submit_resume_edits" in mcp.CAREERS_STEP
    assert careers.KINDS[0] == "resume_critique"


def test_a_critique_written_the_old_way_is_asked_for_again_as_edits(owner_engine, app_engine, billing_engine, migrated_db):
    """Ari's own, 2026-10-01: his critique was one document, written before edits existed. The same resume
    uploaded again staged nothing, because its critique was done; so there were never edits to take."""
    boss, sid, tok, item = _boss(migrated_db, app_engine, billing_engine)
    assert not _tool(boss, tok, "submit_draft", {"id": str(item.id), "kind": "doc", "content": "Lead with the fund."})[1]

    def status():
        with student_scope(app_engine, sid) as c:
            return c.execute(text("SELECT id, status, brief->>'format' AS format FROM work_items WHERE kind = 'resume_critique'")).all()
    assert [r.status for r in status()] == ["done"] and _edits(app_engine, sid) is None
    _upload(boss)                                                    # the same words, and no edits yet: asked for again
    ((again, state, told),) = status()
    assert again == item.id and state == "queued" and "submit_resume_edits" in told
    # It waits from now, not from when it was first staged: the run that came before is not one that ignored it.
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT queued_at > created_at AND queued_at > now() - interval '1 minute' FROM work_items "
                              "WHERE id = :i"), {"i": item.id}).scalar_one()
    # Another resume before the agent runs: the item asked for again is of the old words, and nobody can answer
    # it. It goes back to written, so it is not offered every night.
    _upload(boss, body=RESUME.replace("14 portfolio", "15 portfolio"))
    assert sorted(r.status for r in status()) == ["done", "queued"] and [r.status for r in status() if r.id == item.id] == ["done"]
    _upload(boss)                                                    # the first words again: asked for once more
    assert [r.status for r in status() if r.id == item.id] == ["queued"]
    assert not _tool(boss, tok, "submit_resume_edits", {"id": str(item.id), "checklist": GOOD, "edits": EDITS})[1]
    _upload(boss)                                                    # with edits in hand it is not asked a third time
    assert [r.status for r in status()] == ["done"] and len(_edits(app_engine, sid)) == 4
