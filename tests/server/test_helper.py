"""The recordings helper: token issued once and revocable, transcripts placed
by time or by the student's choice, faint audio refused, the transcript
pooled and staged as a lecture note the mock exams lean on."""
import json
import py_compile
import uuid
from datetime import date

import pytest
from sqlalchemy import text

from studybuddy_server import auth, google_mirror, helper, staging
from studybuddy_server.db import shared_scope, student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401

WORDS = " ".join(["lecture"] * 2000)       # plenty of words for an hour


def _connect(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)      # PHY-1021 MO/WE 10:00-11:15 from 26 Aug
    return sid, helper.issue(app_engine, sid, "laptop")


def _post(client, token, **payload):
    base = {"started_at": "2026-09-16T10:05:00-04:00", "duration_s": 3600, "filename": "Lecture.m4a",
            "text": WORDS, "title": "Lecture"}
    return client.post("/helper/transcript", json={**base, **payload}, headers={"Authorization": f"Bearer {token}"})


def test_a_transcript_is_placed_by_time_pooled_and_staged(client, app_engine, owner_engine):
    sid, token = _connect(client, app_engine, owner_engine)
    r = _post(client, token)
    assert r.status_code == 200, r.text
    assert r.json()["course"] == "PHY-1021" and "inside this scheduled block" in r.json()["reason"]
    with student_scope(app_engine, sid) as c:
        m = c.execute(text("SELECT filename, posted_on, text FROM recordings WHERE filename LIKE '2026-09-16-1005-%'")).one()
    assert m.filename == "2026-09-16-1005-Lecture.m4a" and m.posted_on == date(2026, 9, 16) and m.text.startswith("lecture")
    count, notes = staging.stage_notes(app_engine, sid, client=None)
    assert count == 1 and notes == []
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("SELECT id, title, brief FROM work_items WHERE kind='notes' "
                              "AND title LIKE '%Lecture of%'")).one()
    assert item.title == "PHY-1021-261: Lecture of 16 September 2026"   # the course code as Canvas gives it, like the other stagers and item.brief["from_lecture"] is True
    assert "phrased the way the lecturer framed it" in item.brief["rule"]
    assert staging.stage_notes(app_engine, sid, client=None) == (0, [])
    assert _post(client, token).status_code == 200, "the same transcript again is not a second recording"
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM recordings")).scalar_one() == 1
    with owner_engine.begin() as c:                      # a classmate sees none of it (Codex pass A)
        other = c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, 'cm@y.edu') RETURNING id"),
                          {"g": uuid.uuid4().hex}).scalar_one()
    with student_scope(app_engine, other) as c:
        assert c.execute(text("SELECT count(*) FROM recordings")).scalar_one() == 0
    with shared_scope(app_engine) as c:
        assert c.execute(text("SELECT count(*) FROM course_materials WHERE kind = 'transcript'")).scalar_one() == 0


def test_submit_notes_carries_the_lecture_provenance(client, app_engine, owner_engine):
    from studybuddy_server import tools
    sid, token = _connect(client, app_engine, owner_engine)
    _post(client, token)
    staging.stage_notes(app_engine, sid, client=None)
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("SELECT id FROM work_items WHERE kind='notes' AND title LIKE '%Lecture of%'")
                         ).scalar_one()
    out = tools.submit_notes(app_engine, sid, tools.SubmitNotes(
        id=item, chapter="Lecture of 16 Sep", notes_markdown="## Takeaway\n\nsaid",
        quiz=[tools.QuizQuestion(question=f"q{i}", answer="a") for i in range(5)],
        mermaid=["graph TD\n  A[said] --> B[meant]"]))
    with student_scope(app_engine, sid) as c:
        meta = c.execute(text("SELECT meta FROM submissions WHERE id = :i"), {"i": out["version_id"]}).scalar_one()
    assert meta["from_lecture"] is True


def test_no_class_at_that_time_asks_and_accepts_the_students_choice(client, app_engine, owner_engine):
    sid, token = _connect(client, app_engine, owner_engine)
    r = _post(client, token, started_at="2026-09-16T15:00:00-04:00")
    assert r.status_code == 409 and r.json()["candidates"] == ["PHY-1021 10:00"]
    r = _post(client, token, started_at="2026-09-16T15:00:00-04:00", course_code="PHY-1021-261")
    assert r.status_code == 200 and r.json()["reason"] == "chosen by the student"
    r = _post(client, token, started_at="2026-09-16T15:00:00-04:00", course_code="ECO-1010")
    assert r.status_code == 409 and "not one of your courses" in r.json()["detail"]


def test_faint_audio_and_bad_bodies_are_refused(client, app_engine, owner_engine):
    sid, token = _connect(client, app_engine, owner_engine)
    assert _post(client, token, text="um hello").status_code == 422
    assert _post(client, token, duration_s=-1).status_code == 400
    assert client.post("/helper/transcript", json={}).status_code == 401
    assert client.post("/helper/transcript", content=b"nope", headers={"Authorization": f"Bearer {token}",
                                                                          "content-type": "application/json"}).status_code == 400


def test_tokens_are_issued_once_shown_once_and_revocable(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    assert client.post("/helper/token", data={}).status_code == 403
    # Recordings are an option in Settings (2026-09-28): the wizard is one step per page.
    r = client.post("/helper/token", data={"csrf": csrf, "back": "settings"})
    assert r.status_code == 303
    page = client.get("/?tab=settings").text
    assert "shown once" in page and "studybuddy-helper.py" in page
    # The token's first use is the phone shortcut (2026-09-29): pasted when it asks.
    assert "href='/helper/send-to-studybuddy.shortcut'" in page and "paste it when Send to StudyBuddy asks" in page
    token = page.split("shown once: <code>")[1].split("</code>")[0]
    again = client.get("/?tab=settings").text
    assert "shown once" not in again and "1 token(s) live" in again
    with owner_engine.connect() as c:
        stored = c.execute(text("SELECT token_hash FROM helper_tokens WHERE student_id = :s"), {"s": sid}).scalar_one()
    assert stored != token
    assert _post(client, token).status_code == 200
    assert client.post("/helper/revoke", data={"csrf": csrf}).status_code == 303
    assert _post(client, token).status_code == 401
    with owner_engine.begin() as c:
        c.execute(text("UPDATE helper_tokens SET revoked = false WHERE student_id = :s"), {"s": sid})
        c.execute(text("UPDATE students SET state = 'expired' WHERE id = :s"), {"s": sid})
    assert _post(client, token).status_code == 401, "an expired account's helper is refused"


def test_the_helper_script_is_served_and_compiles(client, tmp_path):
    r = client.get("/helper/studybuddy-helper.py")
    assert r.status_code == 200 and "whisper-cli" in r.text and "STUDYBUDDY_HELPER_TOKEN" in r.text
    # Keep the source and its bytecode inside tmp_path: the default temp dir's
    # __pycache__ is shared on the CI runner and may be owned by another user.
    src = tmp_path / "studybuddy-helper.py"
    src.write_text(r.text)
    py_compile.compile(str(src), cfile=str(tmp_path / "studybuddy-helper.pyc"), doraise=True)
    assert "audio never leaves" in r.text.lower()


def test_the_helper_keeps_a_transcript_the_network_dropped(tmp_path, monkeypatch):
    """Codex pass C: a connection reset or timeout raises out of post();
    the hour of transcription must already be in the state file."""
    import urllib.error
    ns = {"__name__": "helper"}
    exec(helper.HELPER_SCRIPT, ns)
    audio = tmp_path / "Lecture.m4a"
    audio.write_bytes(b"\0" * 10)
    ns["duration_of"] = lambda path: 3600
    ns["transcribe"] = lambda path: "the whole lecture"

    def dropped(url, token, payload):
        raise urllib.error.URLError("connection reset")
    ns["post"] = dropped
    state = {}
    with pytest.raises(urllib.error.URLError):
        ns["handle"](audio, "https://studybuddy.test", "tok", state)
    assert state["Lecture.m4a"] == {"status": "pending", "transcript": "the whole lecture"}
    # The retry uploads without transcribing again.
    ns["transcribe"] = lambda path: pytest.fail("transcribed twice")
    ns["post"] = lambda url, token, payload: (200, {"course": "PHY-1021", "reason": "by time"})
    ns["handle"](audio, "https://studybuddy.test", "tok", state)
    assert state["Lecture.m4a"]["status"] == "done"


def test_the_helper_writes_the_pending_transcript_to_disk_when_the_upload_raises(tmp_path, monkeypatch):
    """Codex pass D: main() must save the state file after the exception,
    so the transcript survives the process, not just the call."""
    import os
    import sys
    import time
    import urllib.error
    ns = {"__name__": "helper"}
    exec(helper.HELPER_SCRIPT, ns)
    folder = tmp_path / "Lectures"
    folder.mkdir()
    audio = folder / "Lecture.m4a"
    audio.write_bytes(b"\0" * 10)
    os.utime(audio, (time.time() - 600, time.time() - 600))      # not still being written
    model = tmp_path / "model.bin"
    model.write_bytes(b"m")
    ns["MODEL"] = model
    ns["duration_of"] = lambda path: 3600
    ns["transcribe"] = lambda path: "the whole lecture"

    def dropped(url, token, payload):
        raise urllib.error.URLError("timed out")
    ns["post"] = dropped
    monkeypatch.setenv("STUDYBUDDY_URL", "https://studybuddy.test")
    monkeypatch.setenv("STUDYBUDDY_HELPER_TOKEN", "tok")
    monkeypatch.setattr(sys, "argv", ["studybuddy-helper.py", "--folder", str(folder)])
    ns["main"]()
    state = json.loads((folder / ".studybuddy-helper.json").read_text())
    assert state["Lecture.m4a"] == {"status": "pending", "transcript": "the whole lecture"}


def test_a_transcript_with_a_nul_byte_is_stored_clean(client, app_engine, owner_engine):
    """Codex pass F: the helper's text takes the same boundary as a PDF's."""
    sid, token = _connect(client, app_engine, owner_engine)
    r = _post(client, token, text=WORDS + " end\x00of\x00tape")
    assert r.status_code == 200, r.text
    with student_scope(app_engine, sid) as c:
        stored = c.execute(text("SELECT text FROM recordings")).scalar_one()
    assert "\x00" not in stored and stored.endswith("endoftape")
    # The cleaned form and the NUL-bearing form are the same recording.
    assert _post(client, token, text=WORDS + " endoftape").status_code == 200
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM recordings")).scalar_one() == 1


# The Drive inbox (2026-09-15) is gone from the hosted product (2026-10-01):
# students upload, and nothing here asks Google for drive.readonly.

def test_the_helper_cannot_borrow_drive_any_more(client, app_engine, owner_engine):
    sid, token = _connect(client, app_engine, owner_engine)
    assert client.get("/helper/drive", headers={"Authorization": f"Bearer {token}"}).status_code == 404
    script = client.get("/helper/studybuddy-helper.py").text
    assert "googleapis" not in script and "--drive" not in script and "/helper/drive" not in script
    assert not hasattr(google_mirror, "inbox_access") and not hasattr(google_mirror, "READONLY_SCOPE")


def test_a_token_from_before_keeps_sending_transcripts(client, app_engine, owner_engine):
    """A laptop helper already running holds a token issued with drive = true;
    it still posts, it just has nothing to borrow."""
    sid, token = _connect(client, app_engine, owner_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE helper_tokens SET drive = true WHERE student_id = :s"), {"s": sid})
    assert _post(client, token).status_code == 200


# Paste a lecture (2026-09-29) moved to the Upload page on 2026-09-30: its
# tests are in test_upload.py. What stays here is where the helper's copy sits.

def test_settings_folds_the_helper_and_today_points_at_upload(client, app_engine, owner_engine):
    from studybuddy_server import dashboard
    _seed(owner_engine, app_engine, client)
    helper_copy = client.get("/?tab=settings").text.split("Using the laptop helper instead")[1].split("</details>")[0]
    assert "studybuddy-helper.py" in helper_copy
    empty = dashboard._last_class({"code": "PHY-1021", "excerpt": "", "when": "", "where": ""}, {})
    assert "for=pg-upload>Upload its transcript" in empty, "Today's empty notes line says where lectures go"



def test_two_current_classes_sharing_a_code_file_nothing(client, app_engine, owner_engine):
    """Two active enrolments of one SUBJ-NUMBER: StudyBuddy cannot tell which was
    meant, so it asks rather than guess (Codex pass 2, 2026-09-29)."""
    sid = _seed(owner_engine, app_engine, client)      # PHY-1021-261, active
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        lab = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                             "VALUES (:u, :c, 'PHY-1021-L01', 'Physics I Lab') RETURNING id"),
                        {"u": uni, "c": 950000 + uuid.uuid4().int % 900_000_000}).scalar_one()
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": lab})
    with pytest.raises(helper.Refused) as no:
        helper.paste(app_engine, sid, "PHY-1021", "2026-09-16", WORDS)
    assert no.value.code == "twice"
    token = helper.issue(app_engine, sid, "laptop")
    assert _post(client, token, course_code="PHY-1021").status_code == 409
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM recordings")).scalar_one() == 0
    from studybuddy_server import upload
    assert "share that code" in upload.REFUSED["twice"], "the Upload page says so on the file's line"


# Send to StudyBuddy (00-inbox/2026-09-29-send-to-studybuddy-shortcut-plan.md): the
# shortcut posts the copied transcript under the helper token. Every answer
# is a 200 carrying choices or a message, so the shortcut branches on a
# key and never on a status code; a bad token is a 401 with a message too.

def _send(client, token, **body):
    return client.post("/helper/lecture", json={"text": WORDS, **body}, headers={"Authorization": f"Bearer {token}"})


def test_the_shortcut_is_offered_the_classes_then_files_the_pick(client, app_engine, owner_engine):
    sid, token = _connect(client, app_engine, owner_engine)
    r = _send(client, token)
    assert r.status_code == 200 and r.json() == {"choices": ["PHY-1021 · Physics I"]}
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM recordings")).scalar_one() == 0, "asking files nothing"
    r = _send(client, token, course="PHY-1021 · Physics I", day="2026-09-16")
    assert r.status_code == 200 and r.json() == {"filed": True, "message": "Filed under PHY-1021. Notes and a quiz "
                                                                          "come after your agent's next run."}
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT posted_on FROM recordings")).scalar_one() == date(2026, 9, 16)


def test_the_shortcut_files_under_today_when_it_sends_no_date(client, app_engine, owner_engine):
    from datetime import datetime

    from studybuddy_server.dashboard import CAMPUS
    sid, token = _connect(client, app_engine, owner_engine)
    assert _send(client, token, course="PHY-1021").json()["filed"] is True
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT posted_on FROM recordings")).scalar_one() == datetime.now(CAMPUS).date()


def test_the_shortcut_hears_every_refusal_as_a_200_with_the_reason(client, app_engine, owner_engine):
    sid, token = _connect(client, app_engine, owner_engine)
    short = _send(client, token, text="just a few words")
    assert short.status_code == 200 and "too short for a lecture" in short.json()["message"], "before any class is asked"
    assert "Pick one of your classes" in _send(client, token, course="ECO-1010").json()["message"]
    assert "did not read" in _send(client, token, course="PHY-1021", day="16/09").json()["message"]
    odd = client.post("/helper/lecture", content=b"nope", headers={"Authorization": f"Bearer {token}"})
    assert odd.status_code == 200 and "could not read" in odd.json()["message"]
    unsigned = client.post("/helper/lecture", json={"text": WORDS})
    assert unsigned.status_code == 401 and "Make a new one in Settings" in unsigned.json()["message"]
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM recordings")).scalar_one() == 0


def test_the_class_that_ended_last_today_is_offered_first(client, app_engine, owner_engine, monkeypatch):
    from datetime import datetime

    from studybuddy.calendar_sync import CalendarEvent
    sid, _ = _connect(client, app_engine, owner_engine)
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        eco = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                             "VALUES (:u, :c, 'ECO-1010-261', 'Economics (ECO 1010)') RETURNING id"),
                        {"u": uni, "c": 950000 + uuid.uuid4().int % 900_000_000}).scalar_one()
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": eco})
    day = datetime(2026, 9, 16)
    monkeypatch.setattr(helper, "_sessions", lambda engine, sid, d: [
        CalendarEvent(uid="p", summary="PHY-1021 — Physics I", start=day.replace(hour=9), end=day.replace(hour=10)),
        CalendarEvent(uid="e", summary="ECO-1010 — Economics", start=day.replace(hour=11), end=day.replace(hour=12)),
        CalendarEvent(uid="x", summary="PHY-1021 — Physics I", start=day.replace(hour=15), end=day.replace(hour=16))])
    assert helper.choices(app_engine, sid, day.replace(hour=13)) == ["ECO-1010 · Economics", "PHY-1021 · Physics I"]
    assert helper.choices(app_engine, sid, day.replace(hour=8)) == ["ECO-1010 · Economics", "PHY-1021 · Physics I"]
    assert helper.choices(app_engine, sid, day.replace(hour=17))[0] == "PHY-1021 · Physics I"


def test_the_shortcut_is_served_signed_and_offered_before_the_helper(client, app_engine, owner_engine):
    r = client.get("/helper/send-to-studybuddy.shortcut")
    assert r.status_code == 200 and r.content[:4] == b"AEA1", "a signed shortcut, as `shortcuts sign` writes it"
    assert 'filename="Send to StudyBuddy.shortcut"' in r.headers["content-disposition"]
    _seed(owner_engine, app_engine, client)
    page = client.get("/?tab=settings").text
    block = page.split("<h2>Recordings</h2>")[1].split("</li>")[0]
    assert block.index("Send to StudyBuddy") < block.index("Using the laptop helper instead")
    assert "href='/helper/send-to-studybuddy.shortcut'" in block and "New token" in block


def test_a_student_with_no_classes_is_told_why_not_shown_an_empty_list(client, app_engine, owner_engine):
    sid, token = _connect(client, app_engine, owner_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE enrolments SET active = false WHERE student_id = :s"), {"s": sid})
    r = _send(client, token)
    body = r.json()
    assert r.status_code == 200 and "choices" not in body and "none of your classes" in body["message"], "the shortcut shows message"
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM recordings")).scalar_one() == 0



def test_settings_makes_one_kind_of_token(client, app_engine, owner_engine):
    """The 2026-09-29 split is gone with the Drive inbox (2026-10-01): one
    token, for the shortcut and the laptop helper alike."""
    sid = _seed(owner_engine, app_engine, client)
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    client.post("/helper/token", data={"csrf": csrf, "back": "settings", "kind": "helper"})
    page = client.get("/?tab=settings").text
    token = page.split("shown once: <code>")[1].split("</code>")[0]
    assert "filed" in _send(client, token, course="PHY-1021").json()
    assert _post(client, token).status_code == 200
    fold = client.get("/?tab=settings").text.split("Using the laptop helper instead")[1].split("</details>")[0]
    assert "name=kind" not in fold and "New laptop helper token" not in fold and "--drive" not in fold
    assert "Drive" not in fold and "the same token" in fold
