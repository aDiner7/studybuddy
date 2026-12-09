"""Ingest against a fake Canvas: per-student snapshots, pooled course rows,
the change report, and the files-to-modules fallback."""
import base64
import copy
import os
import uuid

import pytest
from sqlalchemy import Engine, text
from types import SimpleNamespace

from studybuddy.canvas_client import CanvasPermissionError
from studybuddy_server import crypto, ingest
from studybuddy_server.canvas_link import link_canvas
from studybuddy_server.db import shared_scope, student_scope

TERM = {"id": 77, "name": "Fall 2026"}
COURSES = [
    {"id": 101, "name": "Physics I", "course_code": "PHY-1021", "term": TERM},
    {"id": 102, "name": "Writing", "course_code": "FYWR-1020", "term": TERM},
]
ASSIGNMENTS = {
    "101": [{"id": 1, "name": "HW 1", "due_at": "2026-09-20T03:59:00Z", "points_possible": 10,
             "updated_at": "2026-09-01T00:00:00Z"}],
    "102": [{"id": 2, "name": "Essay", "due_at": "2026-10-01T03:59:00Z", "points_possible": 100,
             "updated_at": "2026-09-01T00:00:00Z"}],
}


class FakeCanvas:
    def __init__(self, deny_files: set[str] = frozenset(), bound_to: str = "4242",
                 origin: str = "https://yu.instructure.com"):
        self.assignments_by = copy.deepcopy(ASSIGNMENTS)
        self.deny_files = deny_files
        self.deny_announcements: set[str] = set()
        self.announcements_by = {"101": [{"id": 71, "title": "Lab moved", "message": "<p>Lab is in B430.</p>",
                                          "posted_at": "2026-09-13T14:00:00Z", "read_state": "unread",
                                          "html_url": "https://yu.instructure.com/courses/101/discussion_topics/71"}]}
        self.settings = SimpleNamespace(licence_canvas_id=bound_to, canvas_base_url=origin)
        self.fetched = 0

    def all_enrolled_courses(self):
        self.fetched += 1
        return copy.deepcopy(COURSES)

    def files(self, cid):
        if cid in self.deny_files:
            raise CanvasPermissionError("401")
        return [{"id": 900 + int(cid), "display_name": "Syllabus.pdf", "filename": "Syllabus.pdf",
                 "url": "https://x/f", "locked_for_user": False, "content-type": "application/pdf",
                 "updated_at": "2026-08-20T00:00:00Z"}]

    def modules(self, cid):
        return [{"id": 500 + int(cid), "name": "Week 1", "items": []}]

    def assignments(self, cid):
        return copy.deepcopy(self.assignments_by[cid])

    def assignment_groups(self, cid):
        return [{"id": 300 + int(cid), "name": "Homework", "group_weight": 20}]

    def announcements(self, course_ids, start_date):
        # One course per call (ingest asks per course: Canvas fails the whole
        # call when one course of several is unreadable).
        assert len(course_ids) == 1 and start_date
        cid = course_ids[0]
        if cid in self.deny_announcements:
            raise CanvasPermissionError("401")
        return copy.deepcopy(self.announcements_by.get(cid, []))


@pytest.fixture
def keys() -> crypto.MasterKeys:
    return crypto.MasterKeys.from_env("k1:" + base64.b64encode(os.urandom(32)).decode())


def _linked_student(owner_engine: Engine, app_engine: Engine, keys) -> uuid.UUID:
    with owner_engine.begin() as c:
        sid = c.execute(text(
            "INSERT INTO students (google_sub, email) VALUES (:g, 'x@y.edu') RETURNING id"
        ), {"g": uuid.uuid4().hex}).scalar_one()
    link_canvas(app_engine, keys, sid, "yu", "1~abc", prove=lambda o, t: "4242")
    return sid


def test_first_run_is_a_baseline_and_a_second_run_is_silent(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    first = ingest.ingest(app_engine, sid, FakeCanvas())
    assert first.courses == 2 and first.changes and first.changes[0].startswith("Baseline")
    second = ingest.ingest(app_engine, sid, FakeCanvas())
    assert second.changes == []
    with student_scope(app_engine, sid) as c:
        n = c.execute(text("SELECT count(*) FROM canvas_snapshots WHERE endpoint='assignments'")
                      ).scalar_one()
    assert n == 2


def test_a_moved_due_date_is_the_only_change(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, FakeCanvas())
    canvas = FakeCanvas()
    canvas.assignments_by["101"][0]["due_at"] = "2026-09-27T03:59:00Z"
    report = ingest.ingest(app_engine, sid, canvas)
    assert len(report.changes) == 1 and "HW 1" in report.changes[0]


def test_two_students_in_one_section_share_one_course_row(owner_engine, app_engine, keys):
    a = _linked_student(owner_engine, app_engine, keys)
    b = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, a, FakeCanvas())
    ingest.ingest(app_engine, b, FakeCanvas())
    with shared_scope(app_engine) as c:
        rows = c.execute(text(
            "SELECT count(*) FROM courses WHERE canvas_course_id IN (101, 102)")).scalar_one()
        assert rows == 2
        assert c.execute(text("SELECT count(*) FROM terms WHERE name='Fall 2026'")).scalar_one() == 1
    for me, other in ((a, b), (b, a)):
        with student_scope(app_engine, me) as c:
            assert c.execute(text("SELECT count(*) FROM enrolments")).scalar_one() == 2
            assert c.execute(text(
                "SELECT count(*) FROM canvas_snapshots WHERE student_id = :o"), {"o": other}
            ).scalar_one() == 0


def test_denied_files_fall_back_to_modules_and_say_so(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    report = ingest.ingest(app_engine, sid, FakeCanvas(deny_files={"101"}))
    assert any("PHY-1021" in n and "modules" in n for n in report.notes)
    with student_scope(app_engine, sid) as c:
        assert c.execute(text(
            "SELECT count(*) FROM canvas_snapshots WHERE endpoint='files' AND canvas_id=1001"
        )).scalar_one() == 0


def test_an_assignment_canvas_no_longer_returns_is_removed(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, FakeCanvas())
    canvas = FakeCanvas()
    canvas.assignments_by["101"] = []
    report = ingest.ingest(app_engine, sid, canvas)
    with student_scope(app_engine, sid) as c:
        left = c.execute(text(
            "SELECT canvas_id FROM canvas_snapshots WHERE endpoint='assignments'")).scalars().all()
    assert left == [2]
    assert any("HW 1" in ch for ch in report.changes)


def test_a_failed_fetch_keeps_rows_and_the_baseline(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, FakeCanvas())

    class Broken(FakeCanvas):
        def assignments(self, cid):
            raise CanvasPermissionError("503")
    outage = ingest.ingest(app_engine, sid, Broken())
    with student_scope(app_engine, sid) as c:
        n = c.execute(text("SELECT count(*) FROM canvas_snapshots WHERE endpoint='assignments'")
                      ).scalar_one()
    assert n == 2 and any("unavailable" in note for note in outage.notes)
    assert outage.changes == []                      # nothing reported removed
    recovery = ingest.ingest(app_engine, sid, FakeCanvas())
    assert recovery.changes == []                    # and nothing reported new


def test_a_malformed_course_id_in_a_payload_does_not_break_the_night(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    canvas = FakeCanvas()
    canvas.assignments_by["101"][0]["course_id"] = "not-a-number"
    ingest.ingest(app_engine, sid, canvas)
    canvas.assignments_by["101"] = []
    ingest.ingest(app_engine, sid, canvas)
    with student_scope(app_engine, sid) as c:
        rows = c.execute(text(
            "SELECT canvas_id, course_canvas_id FROM canvas_snapshots "
            "WHERE endpoint='assignments' ORDER BY canvas_id")).all()
    assert [(r.canvas_id, r.course_canvas_id) for r in rows] == [(2, 102)]


def test_a_course_canvas_stops_listing_goes_inactive_and_returns(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, FakeCanvas())

    class OnlyPhysics(FakeCanvas):
        def all_enrolled_courses(self):
            return [c for c in super().all_enrolled_courses() if c["id"] == 101]
    ingest.ingest(app_engine, sid, OnlyPhysics())
    with student_scope(app_engine, sid) as c:
        active = c.execute(text(
            "SELECT co.canvas_course_id FROM enrolments e JOIN courses co ON co.id = e.course_id "
            "WHERE e.active ORDER BY 1")).scalars().all()
    assert active == [101]
    ingest.ingest(app_engine, sid, FakeCanvas())
    with student_scope(app_engine, sid) as c:
        active = c.execute(text(
            "SELECT co.canvas_course_id FROM enrolments e JOIN courses co ON co.id = e.course_id "
            "WHERE e.active ORDER BY 1")).scalars().all()
    assert active == [101, 102]


def test_a_dropped_enrolment_is_excluded(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, FakeCanvas())
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE enrolments SET dropped = true WHERE course_id = "
                       "(SELECT id FROM courses WHERE canvas_course_id = 102)"))
    report = ingest.ingest(app_engine, sid, FakeCanvas())
    assert report.courses == 1


@pytest.mark.parametrize("canvas", [
    FakeCanvas(bound_to="9999"),
    FakeCanvas(bound_to="4242", origin="https://other.instructure.com"),
])
def test_a_client_for_another_student_writes_nothing(owner_engine, app_engine, keys, canvas):
    sid = _linked_student(owner_engine, app_engine, keys)
    with pytest.raises(ingest.WrongClient):
        ingest.ingest(app_engine, sid, canvas)
    assert canvas.fetched == 0
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM canvas_snapshots")).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM enrolments")).scalar_one() == 0


def test_client_for_binds_the_stored_user_without_asking_canvas_again(owner_engine, app_engine, keys, monkeypatch):
    """Linking already proved /users/self. The night must not spend that call
    again. The self-hosted licence check still does, and is covered in
    test_licence.py."""
    sid = _linked_student(owner_engine, app_engine, keys)
    calls = []

    def fake_get(self, path, **params):
        calls.append(path)
        return {"id": "someone-else"}

    monkeypatch.setattr("studybuddy.canvas_client.CanvasClient.get", fake_get)
    client = ingest.client_for(app_engine, keys, sid)
    assert calls == []
    assert client.settings.licence_canvas_id == "4242"
    assert client.session.headers["Authorization"] == "Bearer 1~abc"
    assert client.settings.canvas_base_url == "https://yu.instructure.com"


def test_modules_are_read_once_and_a_described_file_is_fetched_once(owner_engine, app_engine, keys):
    """The night used to list modules twice per course (once for the snapshot,
    again inside the syllabus fallback) and GET /files/:id for every File
    item, including duplicates and lectures. content_details is enough to
    skip a file that cannot be a syllabus, and one content id is one GET
    for the whole run."""
    sid = _linked_student(owner_engine, app_engine, keys)

    class Once(FakeCanvas):
        def __init__(self):
            super().__init__(deny_files={"101"})
            self.module_calls: list[str] = []
            self.gets: list[str] = []

        def files(self, cid):
            if cid in self.deny_files:
                raise CanvasPermissionError("401")
            return [{"id": 1, "display_name": "Lecture 1.pdf", "url": "https://x/l",
                     "locked_for_user": False}]

        def modules(self, cid):
            self.module_calls.append(cid)
            return [{"id": 7, "name": "Week 1", "items_count": 3, "items": [
                {"id": 1, "type": "File", "content_id": 55, "title": "Syllabus.pdf",
                 "content_details": {"display_name": "Syllabus.pdf", "locked_for_user": False}},
                {"id": 2, "type": "File", "content_id": 55, "title": "Syllabus again",
                 "content_details": {"display_name": "Syllabus.pdf", "locked_for_user": False}},
                {"id": 3, "type": "File", "content_id": 56, "title": "Lecture 2.pdf",
                 "content_details": {"display_name": "Lecture 2.pdf", "locked_for_user": False}},
            ]}]

        def get(self, path, **kwargs):
            self.gets.append(path)
            return {"id": path.rsplit("/", 1)[-1], "display_name": "Syllabus.pdf",
                    "url": "https://x/s", "locked_for_user": False}

    canvas = Once()
    report = ingest.ingest(app_engine, sid, canvas)
    assert canvas.module_calls == ["101", "102"]
    assert canvas.gets == ["/api/v1/files/55"]
    assert any("PHY-1021" in note and "modules" in note for note in report.notes)


def test_a_failed_module_fetch_keeps_last_nights_rows(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, FakeCanvas())

    class Broken(FakeCanvas):
        def modules(self, cid):
            raise CanvasPermissionError("403")

    outage = ingest.ingest(app_engine, sid, Broken())
    with student_scope(app_engine, sid) as c:
        left = c.execute(text(
            "SELECT canvas_id FROM canvas_snapshots WHERE endpoint = 'modules' ORDER BY canvas_id"
        )).scalars().all()
    assert left == [601, 602]
    assert any("modules unavailable" in note for note in outage.notes)
    assert outage.changes == []


def test_unlinked_student_has_no_client(owner_engine, app_engine, keys):
    with owner_engine.begin() as c:
        sid = c.execute(text(
            "INSERT INTO students (google_sub, email) VALUES (:g, 'x@y.edu') RETURNING id"
        ), {"g": uuid.uuid4().hex}).scalar_one()
    with pytest.raises(ingest.NotLinked):
        ingest.client_for(app_engine, keys, sid)


def test_a_nul_byte_in_a_canvas_payload_does_not_stop_the_ingest(owner_engine, app_engine, keys):
    """Codex pass F: jsonb refuses \\u0000 just as text refuses NUL."""
    sid = _linked_student(owner_engine, app_engine, keys)
    canvas = FakeCanvas()
    for rows in canvas.assignments_by.values():
        for a in rows:
            a["description"] = "read\x00this"
    ingest.ingest(app_engine, sid, canvas)
    with student_scope(app_engine, sid) as c:
        payloads = c.execute(text("SELECT payload::text FROM canvas_snapshots WHERE endpoint='assignments'")).scalars().all()
    assert payloads and all("u0000" not in p and "readthis" in p for p in payloads)


def test_announcements_are_fetched_per_course_and_a_locked_course_keeps_the_rest(owner_engine, app_engine, keys):
    """Canvas announcements (decision 2026-09-29, the Inbox): the last two
    weeks, per course, kept like assignments; one course Canvas refuses
    costs that course alone, and last night's rows for it stand."""
    sid = _linked_student(owner_engine, app_engine, keys)
    canvas = FakeCanvas()
    canvas.announcements_by["102"] = [{"id": 72, "title": "Essay tips", "message": "x", "posted_at": "2026-09-12T10:00:00Z",
                                       "read_state": "read", "html_url": "https://yu.instructure.com/courses/102/discussion_topics/72"}]
    ingest.ingest(app_engine, sid, canvas)

    def held():
        with student_scope(app_engine, sid) as c:
            return dict(c.execute(text("SELECT canvas_id, course_canvas_id FROM canvas_snapshots "
                                       "WHERE endpoint = 'announcements'")).all())
    assert held() == {71: 101, 72: 102}
    canvas.deny_announcements = {"102"}
    canvas.announcements_by["101"] = []            # 71 aged out of Canvas's window
    ingest.ingest(app_engine, sid, canvas)
    assert held() == {72: 102}


# ------------------------------------------------- graded work (decision 2026-11-10)

RUBRIC = {"_c1": {"points": 4.0, "rating_id": "r1", "comments": "Clear units"},
          "_c2": {"points": 2.5, "rating_id": None, "comments": ""}}


class GradedCanvas(FakeCanvas):
    """A token client: assignments carry their submission, and the
    submissions route adds rubric and comments."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.assignments_by["101"][0]["submission"] = {
            "assignment_id": 1, "score": 8.5, "submitted_at": "2026-09-19T20:00:00Z",
            "graded_at": "2026-09-22T15:00:00Z", "workflow_state": "graded"}
        self.assignments_by["102"][0]["submission"] = {
            "assignment_id": 2, "score": None, "submitted_at": None, "graded_at": None,
            "workflow_state": "unsubmitted"}
        self.submissions_by = {
            "101": [{"assignment_id": 1, "score": 8.5, "submitted_at": "2026-09-19T20:00:00Z",
                     "graded_at": "2026-09-22T15:00:00Z", "workflow_state": "graded",
                     "rubric_assessment": copy.deepcopy(RUBRIC),
                     "submission_comments": [{"id": 9, "author_id": 77, "author_name": "Prof. Lee",
                                              "comment": "Good work on part b", "created_at": "2026-09-22T15:01:00Z"}]}],
            "102": [{"assignment_id": 2, "score": None, "submitted_at": None, "graded_at": None,
                     "workflow_state": "unsubmitted"}],
        }
        self.deny_submissions: set[str] = set()
        self.submission_calls: list[str] = []

    def my_submissions(self, cid):
        self.submission_calls.append(cid)
        if cid in self.deny_submissions:
            raise CanvasPermissionError("401")
        return copy.deepcopy(self.submissions_by[cid])


def _graded(app_engine, sid) -> dict:
    with student_scope(app_engine, sid) as c:
        return {r.canvas_assignment_id: r for r in c.execute(text(
            "SELECT g.*, co.canvas_course_id FROM graded_work g JOIN courses co ON co.id = g.course_id"))}


def test_graded_work_is_written_with_rubric_and_comments_and_unsubmitted_work(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    canvas = GradedCanvas()
    ingest.ingest(app_engine, sid, canvas)
    assert sorted(canvas.submission_calls) == ["101", "102"]          # one call per course, no more
    rows = _graded(app_engine, sid)
    hw = rows[1]
    assert (hw.name, hw.canvas_course_id, float(hw.score), float(hw.points_possible)) == ("HW 1", 101, 8.5, 10.0)
    assert hw.submitted_at and hw.graded_at and hw.due_at and hw.detail_fetched_at
    assert sorted((r["criterion_id"], r["points"]) for r in hw.rubric) == [("_c1", 4.0), ("_c2", 2.5)]
    assert hw.comments == [{"author_name": "Prof. Lee", "comment": "Good work on part b",
                            "created_at": "2026-09-22T15:01:00Z"}]
    essay = rows[2]
    assert essay.score is None and essay.submitted_at is None
    assert essay.rubric == [] and essay.comments == [] and essay.detail_fetched_at   # fetched, and empty


def test_a_refetch_updates_graded_work_in_place(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, GradedCanvas())
    canvas = GradedCanvas()
    canvas.submissions_by["102"][0].update(score=91, submitted_at="2026-09-30T20:00:00Z",
                                           graded_at="2026-10-03T12:00:00Z", workflow_state="graded")
    ingest.ingest(app_engine, sid, canvas)
    rows = _graded(app_engine, sid)
    assert len(rows) == 2 and float(rows[2].score) == 91 and rows[2].graded_at


def test_graded_work_outlives_the_term_and_canvas_dropping_an_assignment(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, GradedCanvas())

    class NextTerm(GradedCanvas):
        def all_enrolled_courses(self):
            return [c for c in super().all_enrolled_courses() if c["id"] == 102]
    canvas = NextTerm()
    canvas.assignments_by["102"] = []
    canvas.submissions_by["102"] = []
    ingest.ingest(app_engine, sid, canvas)
    rows = _graded(app_engine, sid)
    assert sorted(rows) == [1, 2] and float(rows[1].score) == 8.5


def test_a_hidden_class_writes_no_graded_work_and_keeps_its_old_rows(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, GradedCanvas())
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE enrolments SET dropped = true WHERE course_id = "
                       "(SELECT id FROM courses WHERE canvas_course_id = 101)"))
    canvas = GradedCanvas()
    canvas.submissions_by["101"][0]["score"] = 2
    ingest.ingest(app_engine, sid, canvas)
    assert canvas.submission_calls == ["102"]                         # never fetched
    assert float(_graded(app_engine, sid)[1].score) == 8.5            # never rewritten, never deleted

    other = _linked_student(owner_engine, app_engine, keys)
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id, active, dropped) "
                       "SELECT :s, id, true, true FROM courses WHERE canvas_course_id = 101"), {"s": other})
    ingest.ingest(app_engine, other, GradedCanvas())
    assert sorted(_graded(app_engine, other)) == [2]                  # hidden before its first night: none


def test_a_replay_without_the_submissions_route_keeps_rubric_comments_and_scores(owner_engine, app_engine, keys):
    """The extension's ReplayClient has no my_submissions: scores come from
    the submission inside each assignment, rubric and comments stay, and an
    assignment carrying no submission at all keeps the stored score (a
    payload that does not say is not a payload that says null)."""
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, GradedCanvas())
    before = _graded(app_engine, sid)
    replay = FakeCanvas()                                              # no my_submissions, no submission keys
    replay.assignments_by["102"][0]["submission"] = {"score": 77, "submitted_at": "2026-09-30T20:00:00Z",
                                                     "graded_at": "2026-10-02T12:00:00Z"}
    ingest.ingest(app_engine, sid, replay)
    rows = _graded(app_engine, sid)
    assert float(rows[1].score) == 8.5 and rows[1].graded_at == before[1].graded_at
    assert rows[1].rubric == before[1].rubric and rows[1].comments == before[1].comments
    assert rows[1].detail_fetched_at == before[1].detail_fetched_at
    assert float(rows[2].score) == 77 and rows[2].rubric == [] and rows[2].detail_fetched_at


def test_a_refused_submissions_route_falls_back_per_course(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, GradedCanvas())
    canvas = GradedCanvas()
    canvas.deny_submissions = {"101"}
    canvas.assignments_by["101"][0]["submission"]["score"] = 9
    report = ingest.ingest(app_engine, sid, canvas)
    hw = _graded(app_engine, sid)[1]
    assert float(hw.score) == 9 and len(hw.rubric) == 2 and hw.comments
    assert any("PHY-1021" in n and "rubric" in n for n in report.notes)


def test_no_graded_work_is_written_when_assignments_are_refused(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, GradedCanvas())

    class Broken(GradedCanvas):
        def assignments(self, cid):
            raise CanvasPermissionError("503")
    canvas = Broken()
    canvas.submissions_by["101"][0]["score"] = 1
    ingest.ingest(app_engine, sid, canvas)
    assert float(_graded(app_engine, sid)[1].score) == 8.5


@pytest.mark.parametrize("bad", [
    {"_c1": {"points": "lots"}},                        # not a number
    {"_c1": "four"},                                    # not an object
    ["_c1"],                                            # not a mapping
])
def test_a_malformed_rubric_is_refused_and_the_known_one_stands(owner_engine, app_engine, keys, bad):
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, GradedCanvas())
    canvas = GradedCanvas()
    canvas.submissions_by["101"][0]["rubric_assessment"] = bad
    canvas.submissions_by["101"][0]["score"] = 9.5
    report = ingest.ingest(app_engine, sid, canvas)
    hw = _graded(app_engine, sid)[1]
    assert float(hw.score) == 9.5 and len(hw.rubric) == 2
    assert any("rubric" in n for n in report.notes)


def test_graded_work_is_private_cleaned_and_goes_with_the_account(owner_engine, app_engine, keys):
    a = _linked_student(owner_engine, app_engine, keys)
    b = _linked_student(owner_engine, app_engine, keys)
    canvas = GradedCanvas()
    canvas.submissions_by["101"][0]["submission_comments"][0]["comment"] = "see\x00me"
    ingest.ingest(app_engine, a, canvas)
    assert _graded(app_engine, a)[1].comments[0]["comment"] == "seeme"
    with student_scope(app_engine, b) as c:
        assert c.execute(text("SELECT count(*) FROM graded_work")).scalar_one() == 0
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM students WHERE id = :s"), {"s": a})
        assert c.execute(text("SELECT count(*) FROM graded_work WHERE student_id = :s"), {"s": a}).scalar_one() == 0


def test_the_graded_work_migration_goes_down_and_up_again(pg_cluster):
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
    command.downgrade(cfg, "0170")
    with create_engine(url).connect() as c:
        assert c.execute(text("SELECT to_regclass('graded_work')")).scalar() is None
    command.upgrade(cfg, "head")
    with create_engine(url).connect() as c:
        assert c.execute(text("SELECT to_regclass('graded_work')")).scalar() == "graded_work"


def test_a_detail_that_omits_a_field_keeps_the_known_one(owner_engine, app_engine, keys):
    """Codex pass 1: tonight's submission carrying no rubric_assessment, or no
    comments, or no score, leaves that field as it was; it is not read as empty."""
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, GradedCanvas())
    before = _graded(app_engine, sid)[1]
    for gone in ("rubric_assessment", "submission_comments", "score"):
        canvas = GradedCanvas()
        del canvas.submissions_by["101"][0][gone]
        del canvas.assignments_by["101"][0]["submission"]["score"]
        ingest.ingest(app_engine, sid, canvas)
        hw = _graded(app_engine, sid)[1]
        assert (hw.rubric, hw.comments, hw.score) == (before.rubric, before.comments, before.score), gone


def test_a_partial_submission_updates_only_what_it_says(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, GradedCanvas())
    replay = FakeCanvas()
    replay.assignments_by["101"][0]["submission"] = {"submitted_at": "2026-09-19T21:00:00Z"}
    ingest.ingest(app_engine, sid, replay)
    hw = _graded(app_engine, sid)[1]
    assert float(hw.score) == 8.5 and hw.graded_at and hw.submitted_at.timestamp() == 1789851600

    canvas = GradedCanvas()                                            # detail without a score: the assignment's stands
    del canvas.submissions_by["101"][0]["score"]
    canvas.assignments_by["101"][0]["submission"]["score"] = 9
    ingest.ingest(app_engine, sid, canvas)
    assert float(_graded(app_engine, sid)[1].score) == 9


def test_a_class_hidden_while_the_night_runs_is_not_written(owner_engine, app_engine, keys):
    """Codex pass 1: the hide lands after the night read the dropped set."""
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, GradedCanvas())

    class HiddenMidway(GradedCanvas):
        def my_submissions(self, cid):
            if cid == "101":
                with student_scope(app_engine, sid) as c:
                    c.execute(text("UPDATE enrolments SET dropped = true WHERE course_id = "
                                   "(SELECT id FROM courses WHERE canvas_course_id = 101)"))
            return super().my_submissions(cid)
    canvas = HiddenMidway()
    canvas.submissions_by["101"][0]["score"] = 2
    ingest.ingest(app_engine, sid, canvas)
    assert float(_graded(app_engine, sid)[1].score) == 8.5


def test_a_non_finite_rubric_point_is_refused(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, GradedCanvas())
    canvas = GradedCanvas()
    canvas.submissions_by["101"][0]["rubric_assessment"]["_c1"]["points"] = float("nan")
    report = ingest.ingest(app_engine, sid, canvas)
    assert [r["points"] for r in _graded(app_engine, sid)[1].rubric] == [4.0, 2.5]
    assert any("rubric" in n for n in report.notes)


def test_an_assignment_that_omits_its_dates_or_points_keeps_them(owner_engine, app_engine, keys):
    """Codex pass 2: the same rule for the assignment's own fields."""
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, GradedCanvas())
    replay = FakeCanvas()
    for gone in ("due_at", "points_possible", "name"):
        del replay.assignments_by["101"][0][gone]
    ingest.ingest(app_engine, sid, replay)
    hw = _graded(app_engine, sid)[1]
    assert hw.name == "HW 1" and hw.due_at and float(hw.points_possible) == 10
