"""The brief eval's own logic (evals/briefs/run.py): which cases it picks, the brief it hands a
writer, what it refuses, and how two runs are compared. No model is called and no database read."""
import importlib.util
import json
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("brief_eval", ROOT / "evals/briefs/run.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)

BIG = "x" * 3000


def item(kind: str, course: str, n: int | str, brief: dict, work: dict | None = None, day: int = 1) -> dict:
    return {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{kind}/{course}/{n}/{day}")), "kind": kind, "course": course,
            "title": f"{course}: {n}", "created_at": f"2026-10-{day:02d}T00:00:00", "status": "done", "brief": brief,
            "agent_work": work if work is not None else {"kind": kind, "content": "work", "meta": {}}}


def notes(course: str, n: int, size: int = 3000, **kw) -> dict:
    return item("notes", course, n, {"course": course, "chapter": f"Chapter {n}", "materials": [{"text": "x" * size}]}, **kw)


def homework(course: str, n: int, **brief) -> dict:
    return item("homework", course, n, {"course": course, "assignment": f"Essay {n}", "format": "doc",
                                        "prompt_html": BIG, **brief}, {"kind": "doc", "content": "draft", "meta": {}})


def mock(course: str, key: str, level: str, day: int, n_notes: int = 2) -> dict:
    return item("mock_exam", course, f"{key}-{level}", {
        "course": course, "exam_key": key, "level": level,
        "notes": [{"chapter": f"c{i}", "markdown": BIG} for i in range(n_notes)]},
        {"kind": "mock_exam", "content": "paper", "meta": {"answer_key": "key"}}, day=day)


def test_pick_caps_a_course_at_a_third_of_the_notes_and_is_deterministic():
    items = [notes("ECO", n) for n in range(40)] + [notes("FYWR", n) for n in range(40)] \
        + [notes("POL", n) for n in range(16)] + [notes("PHY", n) for n in range(2)]
    picks = ev.pick(items)
    by_course = {c: sum(p["course"] == c for p in picks) for c in ("ECO", "FYWR", "POL", "PHY")}
    assert len(picks) == ev.TARGET["notes"] and by_course["PHY"] == 2
    assert max(by_course.values()) <= -(-ev.TARGET["notes"] // 3)
    assert [p["id"] for p in picks] == [p["id"] for p in ev.pick(list(reversed(items)))]


def test_pick_keeps_the_newest_staging_of_a_chapter_and_drops_stubs_and_unwritten_items():
    old, new = notes("ECO", 1, day=1), notes("ECO", 1, day=9)
    stub = notes("ECO", 2, size=10)
    unwritten = {**notes("ECO", 3), "agent_work": None}
    assert [p["id"] for p in ev.pick([old, new, stub, unwritten])] == [new["id"]]


def test_pick_takes_every_plain_draft_and_no_prep_project_or_stub():
    drafts = [homework("FYWR", n) for n in range(13)] + [homework("ECO", 1, format="tex")]
    left_out = [homework("ECO", 2, task="prep", write="a prep sheet"), homework("ECO", 3, format="project"),
                item("homework", "ECO", 4, {"assignment": "Stub"}, {"kind": "doc", "content": "d", "meta": {}})]
    assert {p["id"] for p in ev.pick(drafts + left_out)} == {d["id"] for d in drafts}


def test_pick_takes_one_mock_exam_per_exam_the_newest_and_no_stub():
    a = [mock("ECO", "midterm", "easier", 1), mock("ECO", "midterm", "harder", 5)]
    b = mock("POL", "final", "same", 2)
    stub = mock("ECO", "quiz", "same", 3, n_notes=0)
    assert {p["id"] for p in ev.pick(a + [b, stub])} == {a[1]["id"], b["id"]}


def test_a_brief_is_handed_as_the_connector_hands_it_today():
    from studybuddy_server import staging, tools
    exam = mock("ECO", "midterm", "same", 1)
    assert ev.handed(exam) == tools._fit(tools._as_handed("mock_exam", exam["brief"]), tools.CLAUDE_BRIEF_CHARS)
    assert ev.handed(exam)["layout"] == tools.MOCK_PAPER
    note = notes("ECO", 1)
    note["brief"]["policy"] = "an old policy line"
    out = ev.handed(note)
    assert out["format"] == staging.NOTES_FORMAT and out["private"] == staging.PRIVATE_NOTE and "policy" not in out


def test_a_brief_over_the_cap_is_cut_as_get_item_cuts_it():
    from studybuddy_server import tools
    exam = mock("ECO", "midterm", "same", 1, n_notes=3)
    for n in exam["brief"]["notes"]:
        n["markdown"] = "y" * tools.CLAUDE_BRIEF_CHARS
    out = ev.handed(exam)
    assert sum(len(n["markdown"]) for n in out["notes"]) <= tools.CLAUDE_BRIEF_CHARS and "cut" in out


@pytest.mark.parametrize("kind, good, bad, why", [
    ("homework", {"kind": "doc", "content": "An essay."}, {"kind": "doc", "content": ""}, "cannot be empty"),
    ("mock_exam", {"paper_markdown": "1. Define GDP.", "answer_key_markdown": "1. Output."},
     {"paper_markdown": "1. Solve $\\frac{1}{2}$.", "answer_key_markdown": "1. Half."}, "LaTeX"),
    ("mock_exam", {"paper_markdown": "1. Define GDP.", "answer_key_markdown": "1. Output."},
     {"paper_markdown": "1. Define GDP.", "answer_key_markdown": ""}, "at least 1 character"),
])
def test_a_submission_is_refused_as_the_connector_refuses_it(kind, good, bad, why):
    case = {"id": str(uuid.uuid4()), "kind": kind, "brief": {"format": "doc"}}
    assert ev.rejection(case, good) == ""
    assert why in ev.rejection(case, bad)


def test_checks_score_each_kind_by_its_own_rules():
    hw = {"id": str(uuid.uuid4()), "kind": "homework", "brief": {"format": "tex"}}
    grade, why = ev.checks(hw, {"kind": "doc", "content": "An essay of five words."})
    assert grade["valid"] == 1 and grade["format"] < 1 and "format" in why["format"] and why["words"] == 5
    assert ev.checks(hw, {"kind": "tex", "content": "An essay."})[0]["format"] == 1
    exam = {"id": str(uuid.uuid4()), "kind": "mock_exam", "brief": {}}
    paper = "1. Define GDP.\n2. Explain inflation.\n3. Compare two policies.\n"
    assert ev.checks(exam, {"paper_markdown": paper, "answer_key_markdown": "1. a\n2. b\n3. c"})[0]["format"] == 1
    leaked = ev.checks(exam, {"paper_markdown": paper + "\n## Answers\n1. a", "answer_key_markdown": "1. a"})
    assert leaked[0]["format"] < 1 and "answers" in leaked[1]["format"]
    assert ev.checks(exam, None)[0] == {"valid": 0, "format": 0.0}


def test_the_agents_own_work_comes_back_in_each_tools_shape():
    assert ev.agent_sub(homework("ECO", 1)) == {"kind": "doc", "content": "draft", "filename": None,
                                                 "notes_to_student": None}
    assert ev.agent_sub(mock("ECO", "midterm", "same", 1)) == {"paper_markdown": "paper", "answer_key_markdown": "key"}
    n = notes("ECO", 1, work={"kind": "notes", "content": "## Takeaway", "meta": {"chapter": "Ch 1", "quiz": []}})
    assert ev.agent_sub(n)["notes_markdown"] == "## Takeaway" and ev.agent_sub(n)["chapter"] == "Ch 1"


def test_every_kind_is_judged_on_grounding_and_on_a_claim_an_empty_answer_fails():
    for kind, k in ev.KINDS.items():
        assert {"grounded", "no_invented", k["core"]} <= set(k["claims"])
        assert set(ev.judge_schema(kind)["required"]) == set(k["claims"])


def rows(case: str, kind: str, grounded: list[int], no_invented: list[int] | None = None) -> list[dict]:
    return [{"prompt_id": case, "kind": kind, "rep": i, "status": "ok",
             "grade": {"grounded": g, "no_invented": (no_invented or grounded)[i]}} for i, g in enumerate(grounded)]


def test_compare_reads_each_case_by_the_majority_of_its_reps():
    old = rows("a", "notes", [1, 1, 0]) + rows("b", "notes", [1, 0, 0]) + rows("c", "homework", [1, 1, 1])
    new = rows("a", "notes", [1, 1, 1]) + rows("b", "notes", [1, 1, 0]) + rows("c", "homework", [0, 0, 1])
    table, verdict = ev.compare(old, new)
    assert table["notes"]["grounded"] == {"better": 1, "same": 1, "worse": 0}
    assert table["homework"]["grounded"] == {"better": 0, "same": 0, "worse": 1}
    assert verdict == "fail"
    assert ev.compare(old, old)[1] == "pass"


def test_compare_does_not_read_a_case_with_fewer_than_two_reps_on_a_side():
    old, new = rows("a", "notes", [1, 1, 1]), rows("a", "notes", [1])
    table, verdict = ev.compare(old, new)
    assert verdict == "incomplete" and table["unread"] == ["a"]


def test_a_rows_brief_hash_changes_only_when_the_handed_brief_does():
    case = homework("ECO", 1)
    assert ev.brief_sha(ev.handed(case)) == ev.brief_sha(json.loads(json.dumps(ev.handed(case))))
    assert ev.brief_sha(ev.handed(case)) != ev.brief_sha({**ev.handed(case), "write": "new words"})


def test_the_probes_negatives_blank_the_work_and_borrow_another_items():
    a, b = homework("ECO", 1), homework("ECO", 2)
    b["agent_work"]["content"] = "another draft"
    got = dict(ev.negatives(a, b))
    assert got["empty"]["content"].strip() == "" and got["dont_know"]["content"] == "I don't know."
    assert got["wrong_item"]["content"] == "another draft"
    exam = mock("ECO", "midterm", "same", 1)
    assert dict(ev.negatives(exam, exam))["dont_know"]["paper_markdown"] == "I don't know."


def test_one_kind_rerun_is_compared_with_that_kind_of_a_full_run():
    full = rows("a", "notes", [1, 1, 1]) + rows("m", "mock_exam", [1, 1, 0])
    table, verdict = ev.compare(full, rows("m", "mock_exam", [1, 1, 1]))
    assert verdict == "pass" and table["unread"] == [] and "notes" not in table
    assert ev.compare(rows("a", "notes", [1, 1, 1]), rows("m", "mock_exam", [1, 1, 1]))[1] == "incomplete"


def test_cases_and_results_live_in_the_main_checkout_whichever_worktree_runs(monkeypatch, tmp_path):
    assert (ev.home() / ".git").is_dir()          # a worktree's own .git is a file
    assert ev.DATA == ev.home() / "data/evals/briefs" and ev.FLOW == ev.home() / ".claude/hillclimb/briefs"
    monkeypatch.setenv("STUDYBUDDY_EVAL_HOME", str(tmp_path))
    assert ev.home() == tmp_path


# ---- Codex pass 1, 2026-11-16

@pytest.mark.parametrize("name", ["CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY"])
def test_a_shell_set_up_for_a_metered_provider_is_refused_before_any_call(name):
    with pytest.raises(SystemExit, match=name):
        ev.sub_env({"PATH": "/bin", name: "1"})


def test_the_child_never_sees_an_api_key_or_a_base_url_of_the_callers():
    assert ev.sub_env({"PATH": "/bin", "ANTHROPIC_API_KEY": "k", "ANTHROPIC_AUTH_TOKEN": "t",
                       "ANTHROPIC_BASE_URL": "http://127.0.0.1:8787"}) == {"PATH": "/bin"}


def test_a_case_the_new_run_lost_is_unread_not_passed():
    old = rows("a", "notes", [1, 1, 1]) + rows("b", "notes", [1, 1, 1])
    new = rows("a", "notes", [1, 1, 1])                     # b's reps all timed out: no rows
    table, verdict = ev.compare(old, new, expected=["a", "b"])
    assert verdict == "incomplete" and table["unread"] == ["b"]
    assert ev.compare(old, [], expected=[])[1] == "incomplete"
    assert ev.compare(old, [])[1] == "incomplete"


def test_a_rep_written_twice_counts_once_and_the_last_row_wins(tmp_path, monkeypatch):
    monkeypatch.setattr(ev, "FLOW", tmp_path)
    (tmp_path / "v1").mkdir()
    twice = rows("a", "notes", [1]) + rows("a", "notes", [0])
    (tmp_path / "v1" / "results.jsonl").write_text("\n".join(json.dumps(r) for r in twice))
    got = ev._rows("v1")
    assert len(got) == 1 and got[0]["grade"]["grounded"] == 0
    assert ev.compare(rows("a", "notes", [1, 1]), got)[1] == "incomplete"


def test_a_variant_is_one_experiment_and_a_changed_one_is_refused(tmp_path):
    cases = [homework("ECO", 1), homework("ECO", 2)]
    one = ev.manifest(cases, reps=3, writer="api", model="claude-sonnet-5", effort="low", retry=True)
    assert one["cases"] == sorted(c["id"] for c in cases) and one["reps"] == 3
    ev.pin(tmp_path, one)
    ev.pin(tmp_path, one)                                   # the same experiment resumes
    for changed in (ev.manifest(cases, 3, "api", "claude-opus-5", "low", True),
                    ev.manifest(cases[:1], 3, "api", "claude-sonnet-5", "low", True),
                    ev.manifest([{**cases[0], "brief": {**cases[0]["brief"], "prompt_html": "new words"}}, cases[1]],
                                3, "api", "claude-sonnet-5", "low", True)):
        with pytest.raises(SystemExit, match="another experiment"):
            ev.pin(tmp_path, changed)


@pytest.mark.parametrize("served, ok", [
    (["claude-opus-5"], True), (["claude-opus-5-20260301"], True), (["claude-opus-5-5"], False),
    (["claude-opus-5", "claude-haiku-4-5"], False), ([], False)])
def test_the_served_model_is_the_one_asked_for_and_no_other(served, ok):
    assert ev.served_ok("claude-opus-5", served) is ok


def test_select_does_not_need_the_local_lecture_files(tmp_path, monkeypatch):
    monkeypatch.setattr(ev, "HOME", tmp_path)
    assert ev.lecture_cases() == []


def test_a_case_with_no_source_material_is_not_a_case():
    bare = item("homework", "ECO", 9, {"format": "doc"}, {"kind": "doc", "content": "d", "meta": {}})
    padded = item("notes", "ECO", 9, {"chapter": "c", "format": {"rules": "r" * 5000}, "materials": []})
    empty_exam = item("mock_exam", "ECO", "x", {"exam_key": "x", "notes": [{"chapter": "c", "markdown": ""}]})
    assert ev.pick([bare, padded, empty_exam]) == []


def test_run_output_is_ignored_by_git():
    import subprocess
    out = subprocess.run(["git", "-C", str(ROOT), "check-ignore", ".claude/hillclimb/briefs/v1/traces/x.json"],
                         capture_output=True, text=True)
    assert out.returncode == 0


def test_the_probe_fails_a_judge_that_says_no_to_everything_and_a_kind_with_no_cases(monkeypatch):
    import asyncio
    cases = [homework("ECO", 1), homework("ECO", 2)]
    cases[1]["agent_work"]["content"] = "another assignment's draft"
    monkeypatch.setattr(ev, "load_cases", lambda: cases)

    async def all_false(case, sub, brief):
        return {k: {"verdict": False, "reason": ""} for k in ev.KINDS[case["kind"]]["claims"]}, {"input_tokens": 0}, {}
    monkeypatch.setattr(ev, "judge", all_false)
    assert asyncio.run(ev.probe()) == 1

    async def right(case, sub, brief):
        good = sub == ev.agent_sub(case)
        out = {k: {"verdict": good, "reason": ""} for k in ev.KINDS[case["kind"]]["claims"]}
        for k in ev.DECIDES:
            out[k]["verdict"] = good or not sub["content"].strip()      # nothing said, nothing unsupported
        return out, {"input_tokens": 0}, {}
    monkeypatch.setattr(ev, "judge", right)
    assert asyncio.run(ev.probe()) == 1                     # notes and mock exams have no cases: incomplete
    monkeypatch.setattr(ev, "KINDS", {"homework": ev.KINDS["homework"]})
    assert asyncio.run(ev.probe()) == 0


def test_a_price_is_the_longest_matching_models():
    assert ev.price("claude-opus-5-5") == ev.PRICES["claude-opus-5-5"] != ev.price("claude-opus-5")


# ---- Codex pass 2, 2026-11-16

@pytest.mark.parametrize("status, ok", [
    ({"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty", "subscriptionType": "max"}, True),
    ({"loggedIn": True, "authMethod": "console", "apiProvider": "firstParty", "subscriptionType": None}, False),
    ({"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "bedrock", "subscriptionType": "max"}, False),
    ({"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty"}, False),
    ({"loggedIn": False}, False), ({}, False)])
def test_only_a_subscription_login_may_make_a_call(status, ok):
    assert ev.subscription(status) is ok


def test_no_call_is_made_when_the_login_cannot_be_shown_to_be_a_subscription(monkeypatch):
    monkeypatch.setattr(ev, "auth_status", lambda: {"loggedIn": True, "authMethod": "console"})
    monkeypatch.setattr(ev, "_LOGIN_OK", False)
    with pytest.raises(SystemExit, match="subscription"):
        ev.require_subscription()


def test_output_is_refused_where_git_would_not_ignore_it(tmp_path):
    import subprocess
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    with pytest.raises(SystemExit, match="not ignored"):
        ev.private(tmp_path, tmp_path / ".claude/hillclimb/briefs")
    (tmp_path / ".gitignore").write_text(".claude/hillclimb/\n")
    ev.private(tmp_path, tmp_path / ".claude/hillclimb/briefs")
    ev.private(tmp_path, tmp_path.parent / "elsewhere")              # outside the repository: nothing to stage


def test_a_case_short_of_its_pinned_reps_is_unread():
    old, new = rows("a", "notes", [1, 1, 1, 1, 1]), rows("a", "notes", [1, 1])
    assert ev.compare(old, new, expected=["a"], reps=(5, 5))[1] == "incomplete"
    assert ev.compare(old, old, expected=["a"], reps=(5, 5))[1] == "pass"


def test_the_agents_work_is_part_of_what_a_baseline_is():
    case = homework("ECO", 1)
    newer = {**case, "agent_work": {**case["agent_work"], "content": "a later draft"}}
    args = (3, "agent", None, None, False)
    assert ev.manifest([case], *args)["work"] != ev.manifest([newer], *args)["work"]
    assert ev.manifest([case], 3, "api", "m", None, False)["work"] == ev.manifest([newer], 3, "api", "m", None, False)["work"]


def test_two_runs_graded_differently_are_not_compared():
    a = {"judge": "claude-opus-5", "harness": "h1", "writer": "agent", "model": None, "briefs": "x"}
    assert ev.incomparable(a, {**a, "writer": "api", "model": "claude-sonnet-5", "briefs": "y"}) == []
    assert ev.incomparable(a, {**a, "judge": "claude-opus-5-5"}) == ["judge"]
    assert ev.incomparable(a, {**a, "harness": "h2"}) == ["harness"]


def test_a_variant_runs_in_one_process_at_a_time(tmp_path):
    held = ev.hold(tmp_path)
    with pytest.raises(SystemExit, match="already running"):
        ev.hold(tmp_path)
    held.close()
    ev.hold(tmp_path).close()


def test_a_variant_served_by_two_snapshots_is_not_read():
    old = rows("a", "notes", [1, 1, 1])
    new = rows("a", "notes", [1, 1, 1])
    for r, served in zip(new, ("claude-sonnet-5-20260301", "claude-sonnet-5-20260301", "claude-sonnet-5-20260901")):
        r["served"] = [served]
    assert ev.compare(old, new)[1] == "incomplete" and ev.compare(old, new)[0]["mixed_models"]
    for r in new:
        r["served"] = ["claude-sonnet-5-20260301"]
    assert ev.compare(old, new)[1] == "pass"


def test_blank_material_and_empty_markup_are_not_course_material():
    spaces = item("notes", "ECO", 9, {"chapter": "c", "materials": [{"text": " " * 5000}]})
    tags = item("homework", "ECO", 9, {"format": "doc", "assignment": "A", "prompt_html": "<p></p><br/>" * 400},
                {"kind": "doc", "content": "d", "meta": {}})
    stray = item("notes", "ECO", 8, {"chapter": "d", "materials": [], "links": [{"text": "y" * 5000}]})
    assert ev.pick([spaces, tags, stray]) == []


def test_the_probe_needs_a_judge_that_can_tell_made_up_work(monkeypatch):
    import asyncio
    cases = [homework("ECO", 1), homework("ECO", 2)]
    cases[1]["agent_work"]["content"] = "another assignment's draft"
    monkeypatch.setattr(ev, "load_cases", lambda: cases)
    monkeypatch.setattr(ev, "KINDS", {"homework": ev.KINDS["homework"]})

    def judge_with(deciding):
        async def judge(case, sub, brief):
            good = sub == ev.agent_sub(case)
            out = {k: {"verdict": good, "reason": ""} for k in ev.KINDS[case["kind"]]["claims"]}
            for k in ev.DECIDES:
                out[k]["verdict"] = deciding(sub, good)
            return out, {"input_tokens": 0}, {}
        return judge
    monkeypatch.setattr(ev, "judge", judge_with(lambda sub, good: True))          # never sees an invention
    assert asyncio.run(ev.probe()) == 1
    monkeypatch.setattr(ev, "judge", judge_with(lambda sub, good: False))         # never grants grounding
    assert asyncio.run(ev.probe()) == 1
    monkeypatch.setattr(ev, "judge", judge_with(lambda sub, good: good or not sub["content"].strip()))
    assert asyncio.run(ev.probe()) == 0
    # 2026-11-16, the first real probe: the agent's own work is not known-good on the deciding claims (one
    # unsupported sentence in real notes, invented readings in a real draft), and a judge that says so is right.
    monkeypatch.setattr(ev, "judge", judge_with(lambda sub, good: not sub["content"].strip()))
    assert asyncio.run(ev.probe()) == 0
    # 2026-11-17, the second real probe: an exam with no questions was judged not grounded. A judge need
    # only grant each deciding claim once, to the real work or to the empty work, to show it is not always no.
    monkeypatch.setattr(ev, "judge", judge_with(lambda sub, good: good))
    assert asyncio.run(ev.probe()) == 0


def test_a_mock_exams_invention_is_a_question_and_its_answer():
    case = mock("ECO", "Exam 1", "hard", 1)
    bad = ev.invented(case, ev.agent_sub(case))
    paper, key = bad["paper_markdown"], bad["answer_key_markdown"]
    assert paper.endswith(ev.INVENTED_QUESTION) and paper.endswith("?")
    assert "73.4" in key and "73.4" not in paper                       # the made-up answer is in the key
    hw = homework("ECO", 1)
    assert ev.invented(hw, ev.agent_sub(hw))["content"].endswith(ev.INVENTED)


# ---- Codex pass 3, 2026-11-16

def test_a_run_of_the_agents_baseline_goes_end_to_end_and_resumes(tmp_path, monkeypatch, capsys):
    import asyncio
    import types
    cases = [homework("ECO", 1), homework("ECO", 2)]
    monkeypatch.setattr(ev, "HOME", tmp_path)
    monkeypatch.setattr(ev, "FLOW", tmp_path / "out")
    monkeypatch.setattr(ev, "STATE", tmp_path / "out" / "_state.json")
    monkeypatch.setattr(ev, "load_cases", lambda: cases)
    monkeypatch.setattr(ev, "private", lambda home, path: None)
    calls = []

    async def judge(case, sub, brief):
        calls.append(case["id"])
        return ({k: {"verdict": True, "reason": "r"} for k in ev.KINDS[case["kind"]]["claims"]},
                {"input_tokens": 1}, {"judge_model": "j", "judge_served": ["j"]})
    monkeypatch.setattr(ev, "judge", judge)
    args = types.SimpleNamespace(variant="baseline", writer="agent", kind=None, model=None, effort=None, reps=2,
                                 retry=False, limit=0, only=None, concurrency=2, timeout_s=30, approve_harness=True)
    assert asyncio.run(ev.run(args)) == 0
    got = ev._rows("baseline")
    assert len(got) == 4 and all(r["grade"]["usable"] == 1 and r["kind"] == "homework" for r in got)
    assert json.loads((tmp_path / "out/baseline/run.json").read_text())["reps"] == 2
    assert asyncio.run(ev.run(args)) == 0 and len(calls) == 4          # nothing is graded twice
    table, verdict = ev.compare(got, got, [c["id"] for c in cases], (2, 2))
    assert verdict == "pass"
    for variant, only in (("again", None), ("one", "1")):
        assert asyncio.run(ev.run(types.SimpleNamespace(**{**vars(args), "variant": variant, "only": only}))) == 0
    assert ev.compared("baseline", "again") == 0 and "verdict: pass" in capsys.readouterr().out
    assert ev.compared("baseline", "one") == 1                         # one picked case of two is not the kind
    assert "ran 1 of the 2 cases" in (out := capsys.readouterr().out) and "verdict: incomplete" in out


def test_a_case_needs_the_reps_its_run_pinned_not_just_as_many_rows():
    old = rows("a", "notes", [1, 1, 1])
    odd = rows("a", "notes", [1, 1, 1])
    odd[2]["rep"] = 99
    assert ev.compare(old, odd, ["a"], (3, 3))[1] == "incomplete"
    assert ev.compare(old, old + [{**old[0], "rep": 99, "grade": {"grounded": 0, "no_invented": 0}}], ["a"], (3, 3))[1] == "pass"


def test_two_sides_judged_by_different_snapshots_are_not_read():
    old, new = rows("a", "notes", [1, 1, 1]), rows("a", "notes", [1, 1, 1])
    for r in old:
        r["judge_served"] = ["claude-opus-5-20260301"]
    for r in new:
        r["judge_served"] = ["claude-opus-5-20260901"]
    assert ev.compare(old, new)[1] == "incomplete"
    for r in new:
        r["judge_served"] = ["claude-opus-5-20260301"]
        r["served"] = ["claude-sonnet-5"]                    # a different writer is what a comparison is for
    assert ev.compare(old, new)[1] == "pass"


def test_output_is_refused_over_a_tracked_file_and_when_git_cannot_say(tmp_path):
    import subprocess
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    out = tmp_path / ".claude/hillclimb/briefs"
    out.mkdir(parents=True)
    (out / "cases.jsonl").write_text("{}")
    subprocess.run(["git", "-C", str(tmp_path), "add", "-f", str(out / "cases.jsonl")], check=True)
    (tmp_path / ".gitignore").write_text(".claude/hillclimb/\n")
    with pytest.raises(SystemExit, match="tracked"):
        ev.private(tmp_path, out)


def test_markup_nobody_sees_is_not_course_material():
    hidden = "<!-- " + "y" * 3000 + " --><script>" + "z" * 3000 + "</script><style>" + "w" * 3000 + "</style><p>Hi</p>"
    case = item("homework", "ECO", 9, {"format": "doc", "assignment": "A", "prompt_html": hidden},
                {"kind": "doc", "content": "d", "meta": {}})
    assert ev._source_chars("homework", case["brief"]) == 2 and ev.pick([case]) == []


# ---- the writer is told what Muse is told (Ari, 2026-11-16)

def test_the_writer_is_told_what_muse_is_told_and_its_tools_own_words():
    from studybuddy_server import mcp, tools
    for kind, k in ev.KINDS.items():
        told = ev.writer_system(kind)
        assert mcp.instructions(False, True, "muse") in told
        assert tools.REGISTRY[k["tool"]][2] in told and k["tool"] in told
        assert f"goal: {ev.GOAL}" in told and ev.GOAL in ("maintain", "improve", "understand")


def test_the_writer_is_called_with_those_words(monkeypatch):
    import asyncio
    import types
    seen = []

    async def cc(model, system, user, schema, effort=None, resume=None):
        seen.append(system)
        return types.SimpleNamespace(out={"kind": "doc", "content": "An essay."}, model=model, served=[model],
                                     stop_reason="end_turn", session="s", usage={"input_tokens": 1})
    monkeypatch.setattr(ev, "cc", cc)
    case = homework("ECO", 1)
    sub, *_ = asyncio.run(ev.write(case, ev.handed(case), "claude-sonnet-5", "low"))
    assert sub["content"] == "An essay." and seen == [ev.writer_system("homework")]


def test_a_change_to_the_instructions_is_a_change_to_the_experiment(monkeypatch):
    from studybuddy_server import mcp
    cases = [homework("ECO", 1)]
    args = (3, "api", "claude-sonnet-5", "low", True)
    before = ev.manifest(cases, *args)
    monkeypatch.setattr(mcp, "INSTRUCTIONS", mcp.INSTRUCTIONS + " A new rule about drafts.")
    after = ev.manifest(cases, *args)
    assert before["told"] != after["told"] and before["briefs"] == after["briefs"]
    assert ev.incomparable(before, after) == []                      # it is what a comparison is for
    assert ev.manifest(cases, 3, "agent", None, None, False)["told"] is None


# ---- the two findings that could pass a change wrongly (Codex pass 4; Ari, 2026-11-16: "Yes, fix both")

def test_a_rep_cut_off_mid_answer_is_not_a_finished_rep():
    old = rows("a", "notes", [0, 0, 0])                      # a baseline that already fails both claims
    cut = rows("a", "notes", [0, 0, 0])
    for r in cut:
        r["status"] = "truncated"
    table, verdict = ev.compare(old, cut, ["a"], (3, 3))
    assert verdict == "incomplete" and table["unread"] == ["a"]
    assert ev.finished(cut) == set()
    assert ev.finished(old) == {("a", 0), ("a", 1), ("a", 2)}


def test_a_cut_off_rep_is_run_again_on_resume(tmp_path, monkeypatch):
    import asyncio
    import types
    cases = [homework("ECO", 1)]
    monkeypatch.setattr(ev, "HOME", tmp_path)
    monkeypatch.setattr(ev, "FLOW", tmp_path / "out")
    monkeypatch.setattr(ev, "STATE", tmp_path / "out" / "_state.json")
    monkeypatch.setattr(ev, "load_cases", lambda: cases)
    monkeypatch.setattr(ev, "private", lambda home, path: None)
    stops = iter(["max_tokens", "end_turn"])

    async def cc(model, system, user, schema, effort=None, resume=None):
        return types.SimpleNamespace(out={"kind": "doc", "content": "An essay."}, model=model, served=[model],
                                     stop_reason=next(stops), session="s", usage={"input_tokens": 1})

    async def judge(case, sub, brief):
        return ({k: {"verdict": True, "reason": "r"} for k in ev.KINDS[case["kind"]]["claims"]},
                {"input_tokens": 1}, {"judge_model": "j", "judge_served": ["j"]})
    monkeypatch.setattr(ev, "cc", cc)
    monkeypatch.setattr(ev, "judge", judge)
    args = types.SimpleNamespace(variant="v1", writer="api", kind=None, model="claude-sonnet-5", effort="low", reps=1,
                                 retry=False, limit=0, only=None, concurrency=1, timeout_s=30, approve_harness=True)
    asyncio.run(ev.run(args))
    assert [r["status"] for r in ev._rows("v1")] == ["truncated"]
    asyncio.run(ev.run(args))
    assert [r["status"] for r in ev._rows("v1")] == ["ok"]


def test_a_case_whose_material_changed_between_the_runs_is_not_read():
    old, new = rows("a", "notes", [1, 1, 1]), rows("a", "notes", [1, 1, 1])
    for r in old:
        r["source_sha"] = "one"
    for r in new:
        r["source_sha"] = "two"                               # re-exported after a reading was added
    table, verdict = ev.compare(old, new, ["a"], (3, 3))
    assert verdict == "incomplete" and table["unread"] == ["a"] and table["moved_source"] == ["a"]
    for r in new:
        r["source_sha"] = "one"
    assert ev.compare(old, new, ["a"], (3, 3))[1] == "pass"


def test_a_cases_source_hash_is_of_its_stored_material_not_of_coasts_words():
    from studybuddy_server import staging
    case = notes("ECO", 1)
    same = {**case, "brief": {**case["brief"], "format": staging.NOTES_FORMAT, "private": "p"}}
    more = {**case, "brief": {**case["brief"], "materials": case["brief"]["materials"] + [{"text": "a new reading"}]}}
    assert ev.source_sha(case) == ev.source_sha(same) != ev.source_sha(more)
    hw = homework("ECO", 1)
    assert ev.source_sha(hw) != ev.source_sha({**hw, "brief": {**hw["brief"], "prompt_html": "a new prompt"}})


def test_a_pass_on_a_few_picked_cases_is_not_a_pass():
    cases = [{"id": "a", "kind": "notes"}, {"id": "b", "kind": "notes"}, {"id": "h", "kind": "homework"}]
    assert ev.covers(["a"], cases) == (1, 2)                          # --only 1: one of the two notes cases
    assert ev.covers(["a", "b"], cases) == (2, 2)                     # one whole kind is a whole reading of it
    assert ev.covers(["a", "gone"], cases) == (1, 2)                  # a case no longer in the set covers nothing
    assert ev.partial("pass", (1, 2)) == "incomplete" and ev.partial("pass", (2, 2)) == "pass"
    assert ev.partial("fail", (1, 2)) == "fail"


def test_a_variant_is_not_compared_with_itself():
    with pytest.raises(SystemExit, match="itself"):
        ev.compared("v1", "v1")


def test_empty_work_keeps_nothing_of_the_real_work():
    exam, other = mock("ECO", "Exam 1", "hard", 1), mock("ECO", "Exam 2", "hard", 2)
    exam["agent_work"]["meta"]["answer_key"] = "1. An answer the course never gave."
    note = dict(ev.pick([item("notes", "ECO", 1, {"chapter": "c", "materials": [{"text": "x" * 5000}]},
                              {"kind": "notes", "content": "n", "meta": {"quiz": [{"q": "q"}], "mermaid": ["graph TD; a-->b"]}})])[0])
    for case, second in ((exam, other), (note, note)):
        for name, sub in ev.negatives(case, second)[:2]:               # empty, and "I don't know"
            assert "never gave" not in ev.work_text(case["kind"], sub) and "graph TD" not in ev.work_text(case["kind"], sub), name

