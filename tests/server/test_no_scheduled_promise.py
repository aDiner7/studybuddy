"""Copy a student meets outside the public pages promises no scheduled run either (decision 2026-11-23): the
connector's consent, the shared-notes page and the school-drafting refusal. The run is opt-in, set up in the
student's own chat, and StudyBuddy is free with no week (decision 2026-11-21). Train 101 whole-train review."""
import re

from studybuddy_server import assets

_SCHEDULED = re.compile(r"\bnightly\b|every night|each night|overnight|for the night|in the morning|free week", re.I)


def test_consent_shared_notes_and_refusal_promise_no_schedule_or_week():
    src = assets.STATIC.parent
    said = {}
    for name in ("connect.py", "shared_notes.py"):
        strings = re.findall(r'"([^"\n]*)"', (src / name).read_text())
        # the account page's button offers the opt-in run; offering it is not promising it
        said[name] = [s for s in strings if _SCHEDULED.search(s.replace("Set up nightly runs", ""))]
    tools = (src / "tools.py").read_text()
    refusal = tools[tools.index("SCHOOL_NEEDS_CANVAS = ("):].split("\n\n", 1)[0]
    said["SCHOOL_NEEDS_CANVAS"] = [refusal] if _SCHEDULED.search(refusal) else []
    assert not {k: v for k, v in said.items() if v}, said
