"""Falling back to modules when the Files tab is denied.

PHY-1021 (added 2026-08-28) denies /files with 403 but exposes the same syllabus
PDF as a File item inside a module. api-findings.md anticipated this fallback;
this is the first course that actually needs it.
"""
import pytest

from studybuddy.canvas_client import CanvasPermissionError
from studybuddy.extract.syllabus import syllabus_candidates_from_modules


class FakeClient:
    """Minimal stand-in: only what syllabus sourcing actually calls."""

    def __init__(self, files_error=None, modules=None, file_objects=None):
        self._files_error = files_error
        self._modules = modules or []
        self._file_objects = file_objects or {}
        self.files_called = False

    def files(self, course_id):
        self.files_called = True
        if self._files_error:
            raise self._files_error
        return []

    def modules(self, course_id):
        return self._modules

    def get(self, path, **kw):
        return self._file_objects[path.rsplit("/", 1)[-1]]


def _module(*items):
    return [{"name": "syllabus", "items": list(items)}]


def _item(title, content_id="1", type_="File"):
    return {"title": title, "type": type_, "content_id": content_id}


def test_finds_a_syllabus_file_inside_a_module():
    client = FakeClient(
        modules=_module(_item("260827-0102 Phys Uni syllabus.pdf", "555")),
        file_objects={"555": {"id": "555", "display_name": "Phys syllabus.pdf",
                              "url": "https://x/f", "locked_for_user": False}},
    )
    found = syllabus_candidates_from_modules(client, "80290")
    assert [f["display_name"] for f in found] == ["Phys syllabus.pdf"]


def test_non_file_module_items_are_ignored():
    """Pages, quizzes and external links are not syllabus PDFs."""
    client = FakeClient(modules=_module(
        _item("Syllabus discussion", "1", type_="Discussion"),
        _item("Syllabus quiz", "2", type_="Quiz"),
    ))
    assert syllabus_candidates_from_modules(client, "80290") == []


def test_non_syllabus_files_in_modules_are_ignored():
    client = FakeClient(
        modules=_module(_item("Lecture 3 - Kinematics.pdf", "9")),
        file_objects={"9": {"id": "9", "display_name": "Lecture 3 - Kinematics.pdf",
                            "url": "https://x/f", "locked_for_user": False}},
    )
    assert syllabus_candidates_from_modules(client, "80290") == []


def test_locked_module_file_is_excluded():
    client = FakeClient(
        modules=_module(_item("syllabus.pdf", "7")),
        file_objects={"7": {"id": "7", "display_name": "syllabus.pdf",
                            "url": "", "locked_for_user": True}},
    )
    assert syllabus_candidates_from_modules(client, "80290") == []


def test_module_lookup_failure_is_not_fatal():
    class Broken(FakeClient):
        def modules(self, course_id):
            raise CanvasPermissionError("403")
    assert syllabus_candidates_from_modules(Broken(), "80290") == []


def test_item_without_content_id_is_skipped():
    client = FakeClient(modules=_module({"title": "syllabus.pdf", "type": "File"}))
    assert syllabus_candidates_from_modules(client, "80290") == []


def test_modules_already_fetched_are_not_fetched_again():
    """The night lists modules once and hands them here."""
    client = FakeClient(
        modules=_module(_item("syllabus.pdf", "555")),
        file_objects={"555": {"id": "555", "display_name": "syllabus.pdf",
                              "url": "https://x/f", "locked_for_user": False}},
    )

    def refuse(course_id):
        raise AssertionError("modules were fetched again")

    client.modules = refuse
    found = syllabus_candidates_from_modules(client, "80290", client._modules)
    assert [f["display_name"] for f in found] == ["syllabus.pdf"]


def test_content_details_skips_a_file_that_cannot_be_a_syllabus_and_fetches_one_id_once():
    gets = []

    class Counting(FakeClient):
        def get(self, path, **kw):
            gets.append(path)
            return self._file_objects[path.rsplit("/", 1)[-1]]

    client = Counting(
        modules=[{
            "items": [
                {"type": "File", "content_id": 55, "title": "Syllabus.pdf",
                 "content_details": {"display_name": "Syllabus.pdf", "locked_for_user": False}},
                {"type": "File", "content_id": 55, "title": "again",
                 "content_details": {"display_name": "Syllabus.pdf", "locked_for_user": False}},
                {"type": "File", "content_id": 56, "title": "Lecture 3.pdf",
                 "content_details": {"display_name": "Lecture 3.pdf", "locked_for_user": False}},
                {"type": "File", "content_id": 57, "title": "syllabus-locked.pdf",
                 "content_details": {"display_name": "syllabus-locked.pdf", "locked_for_user": True}},
            ],
        }],
        file_objects={"55": {"id": "55", "display_name": "Syllabus.pdf",
                             "url": "https://x/f", "locked_for_user": False}},
    )
    found = syllabus_candidates_from_modules(client, "80290", client._modules)
    assert [f["id"] for f in found] == ["55"]
    assert gets == ["/api/v1/files/55"]
