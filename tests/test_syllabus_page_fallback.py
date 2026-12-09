"""The course's syllabus page, after the Files tab and modules (2026-10-04).

ECO-1010 keeps its syllabus as a file linked from the Canvas syllabus page
("Economics 1010 Fall 2026 Novak.docx"): it is in neither the Files list StudyBuddy
ranks by name nor a module, so the hosted build never found it, never kept its
text, and had no address for the professor.
"""
import io
import zipfile

import requests

from studybuddy.canvas_client import CanvasPermissionError
from studybuddy.extract import syllabus as syl
from studybuddy.extract.syllabus import fetch_syllabus_text

SYL = ("Economics 1010 Syllabus. Prof. Karen Novak. Email: knovak1@yu.edu. Office hours: Tuesday 3pm. "
       "Course description: the principles of micro and macro economics. Learning outcomes: students will reason "
       "about markets. Grading: three exams 90 percent, homework 10 percent. Attendance will be taken every class. "
       "Academic integrity: plagiarism is reported. Late work will not be accepted. ") * 6
EXAM = "Exam instructions: grading is 100 points. Ask the instructor. AI is allowed on this practice exam. " * 20


def _docx(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", f"<w:document><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>")
    return buf.getvalue()


class _Resp:
    def __init__(self, content, status=200):
        self.content, self.status_code = content, status

    def iter_content(self, size):
        for i in range(0, len(self.content), size):
            yield self.content[i:i + size]


class FakeClient:
    """Files and modules with nothing, a syllabus page, and the files it links."""

    def __init__(self, body="", files=None, listed=None, page_error=None):
        self.body, self.page_error = body, page_error
        self.objects = files or {}          # id -> (file object, bytes, or an exception, or a status)
        self.listed = listed or []
        self.paths, self.downloaded = [], []
        client = self

        class Session:
            def get(self, url, timeout=60, stream=False):
                client.downloaded.append(url)
                for obj, data in client.objects.values():
                    if obj["url"] == url:
                        if isinstance(data, Exception):
                            raise data
                        return _Resp(b"", data) if isinstance(data, int) else _Resp(data)
                raise AssertionError(url)
        self.session = Session()

    def files(self, course_id):
        return self.listed

    def modules(self, course_id):
        return []

    def get(self, path, **params):
        self.paths.append((path, params))
        if path == "/api/v1/courses/80138":
            if self.page_error:
                raise self.page_error
            return {"id": 80138, "syllabus_body": self.body}
        return self.objects[path.rsplit("/", 1)[-1]][0]


def _file(fid, name, data, size=None):
    return {fid: ({"id": int(fid), "display_name": name, "url": f"https://canvas/files/{fid}/download",
                   "locked_for_user": False, "size": size if size is not None else 1000}, data)}


def _links(*fids):
    return "".join(f'<p><a href="/courses/80138/files/{f}?wrap=1">file {f}</a></p>' for f in fids)


def test_a_file_linked_from_the_syllabus_page_is_the_syllabus_whatever_its_name():
    client = FakeClient(body="<p>Our syllabus:</p>" + _links("901"),
                        files=_file("901", "Economics 1010 Fall 2026 Novak.docx", _docx(SYL)))
    text, source = fetch_syllabus_text(client, "80138")
    assert "knovak1@yu.edu" in text and source["id"] == 901
    assert ("/api/v1/courses/80138", {"include[]": "syllabus_body"}) in client.paths


def test_exam_instructions_linked_first_are_not_the_course_policy():
    # Codex, 2026-10-04: three marks were enough, and the first file to pass won.
    client = FakeClient(body=_links("900", "901"),
                        files={**_file("900", "Practice exam.docx", _docx(EXAM)),
                               **_file("901", "Economics 1010 Fall 2026 Novak.docx", _docx(SYL))})
    text, source = fetch_syllabus_text(client, "80138")
    assert source["id"] == 901 and "practice exam" not in text.lower()
    client = FakeClient(body=_links("900"), files=_file("900", "Practice exam.docx", _docx(EXAM)))
    assert fetch_syllabus_text(client, "80138") is None
    # Codex again: a weak name hint ("overview") vouched for the file.
    client = FakeClient(body="<h2>Syllabus</h2>" + SYL + _links("903"),
                        files=_file("903", "Practice exam overview.docx", _docx(EXAM)))
    text, source = fetch_syllabus_text(client, "80138")
    assert source["display_name"] == "Canvas syllabus page" and "practice exam" not in text.lower()


def test_a_linked_reading_that_is_not_a_syllabus_is_passed_over_for_the_page_itself():
    page = "<h2>Syllabus</h2><p>" + SYL + "</p><script>alert(1)</script>" + _links("902")
    client = FakeClient(body=page, files=_file("902", "Chapter 1 reading.docx", _docx("Supply and demand. Elasticity.")))
    text, source = fetch_syllabus_text(client, "80138")
    assert "knovak1@yu.edu" in text and "<" not in text and "alert" not in text and "Elasticity" not in text
    assert source["id"] is None and source["display_name"] == "Canvas syllabus page"


def test_a_page_with_nothing_like_a_syllabus_finds_nothing():
    assert fetch_syllabus_text(FakeClient(body="<p>Welcome to the course!</p>"), "80138") is None
    assert fetch_syllabus_text(FakeClient(body=None), "80138") is None
    short = "Syllabus: grading, attendance, exam, office hours, instructor."
    assert fetch_syllabus_text(FakeClient(body=short), "80138") is None, "a syllabus's length, not a line of it"


def test_a_page_canvas_refuses_is_not_fatal():
    assert fetch_syllabus_text(FakeClient(page_error=CanvasPermissionError("403")), "80138") is None


def test_large_or_unreadable_linked_files_are_never_downloaded():
    # Codex, 2026-10-04: a page linking a lecture recording was downloaded whole.
    client = FakeClient(body=_links("910", "911", "901"),
                        files={**_file("910", "Lecture 1.mp4", b"x"),
                               **_file("911", "Syllabus scan.pdf", b"x", size=50 * 1024 * 1024),
                               **_file("901", "Economics.docx", _docx(SYL))})
    text, source = fetch_syllabus_text(client, "80138")
    assert source["id"] == 901 and client.downloaded == ["https://canvas/files/901/download"]


def test_a_download_past_the_cap_is_stopped(monkeypatch):
    monkeypatch.setattr(syl, "PAGE_FILE_BYTES", 2000)
    client = FakeClient(body="<h2>Syllabus</h2>" + SYL + _links("901"),
                        files=_file("901", "Economics.docx", _docx(SYL + "x" * 5000), size=0))
    text, source = fetch_syllabus_text(client, "80138")
    assert source["id"] is None, "the oversized file was refused and the page itself was read"


def test_a_failed_download_falls_through_to_the_next_candidate_and_the_page():
    # Codex, 2026-10-04: one timeout skipped the whole course.
    client = FakeClient(body=_links("920", "921", "901"),
                        files={**_file("920", "a.docx", requests.ConnectionError("down")),
                               **_file("921", "b.docx", 503),
                               **_file("901", "Economics.docx", _docx(SYL))})
    text, source = fetch_syllabus_text(client, "80138")
    assert source["id"] == 901
    client = FakeClient(body="<h2>Syllabus</h2>" + SYL + _links("920"),
                        files=_file("920", "a.docx", requests.Timeout("slow")))
    text, source = fetch_syllabus_text(client, "80138")
    assert source["display_name"] == "Canvas syllabus page"


def test_a_named_syllabus_in_files_still_comes_first():
    listed = [{"id": 5, "display_name": "ECO syllabus.docx", "url": "https://canvas/files/5/download", "locked_for_user": False}]
    client = FakeClient(body=_links("901"), listed=listed,
                        files={**_file("5", "ECO syllabus.docx", _docx(SYL)), **_file("901", "Economics.docx", _docx(SYL))})
    text, source = fetch_syllabus_text(client, "80138")
    assert source["id"] == 5 and not any(p == "/api/v1/courses/80138" for p, _ in client.paths)
