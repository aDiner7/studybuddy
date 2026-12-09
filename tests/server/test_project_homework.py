"""Code homework as a project (00-inbox/2026-11-03-code-project-homework-spec.md, slice 2): the brief says to
write and test every file in the agent's own sandbox, submit_draft takes kind "project" with its files and a test
report, StudyBuddy never runs them, and the student reads each file and downloads the lot as a zip."""
import io
import json
import zipfile

from studybuddy_server import account, staging, upload
from tests.server.test_connector import _connect, _sid, _sign_in, _stage, _tool, client  # noqa: F401  (client is a fixture)

FILES = [{"path": "linked_list.py", "content": "class Node:\n    def __init__(self, value, next=None):\n"
                                               "        self.value, self.next = value, next\n"},
         {"path": "tests/test_linked_list.py", "content": "from linked_list import Node\n\n\ndef test_node():\n"
                                                          "    assert Node(1).value == 1\n"}]
REPORT = {"ran": True, "rounds": 2, "passed": 4, "failed": 1, "note": "reverse() of an empty list still fails."}


def _student(client, app_engine, brief=None):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    item = _stage(app_engine, sid, title="CS-1: HW 3", brief=brief or {"format": "project", "readings": []})
    return sid, tok["access_token"], item


def _submit(client, tok, item, **over):
    return _tool(client, tok, "submit_draft", {"id": item, "kind": "project", "files": FILES, "test_report": REPORT,
                                               "notes_to_student": "Check these before submitting: reverse([]).",
                                               **over})


def test_a_project_brief_says_to_write_test_and_submit_every_file(client, app_engine):
    sid, tok, item = _student(client, app_engine)
    got, err = _tool(client, tok, "get_item", {"id": item})
    assert not err
    write = got["brief"]["write"]
    for words in ("every file", "sandbox", "three rounds", "kind \"project\"", "test_report", "never report a pass",
                  "refresh"):
        assert words in write, words
    plain, _ = _tool(client, tok, "get_item", {"id": _stage(app_engine, sid, brief={"format": "source"})})
    assert "write" not in plain["brief"], "a one-file brief is as it was"


def test_a_project_is_stored_with_its_report_and_read_file_by_file(client, app_engine):
    sid, tok, item = _student(client, app_engine)
    out, err = _submit(client, tok, item)
    assert not err and out["version"] == 1 and "doc_url" not in out, "a project is never copied into a Google Doc"
    again, _ = _submit(client, tok, item)
    assert again["duplicate"] is True, "the same files again are the same version"
    page = client.get(f"/work/{out['version_id']}").text
    assert "linked_list.py" in page and "tests/test_linked_list.py" in page and "class Node:" in page
    assert "Passed 4 of 5 in 2 rounds" in page and "reverse() of an empty list still fails." in page
    assert f"/work/{out['version_id']}.zip" in page and f"/work/{out['version_id']}/edit" not in page
    edit = client.get(f"/work/{out['version_id']}/edit", follow_redirects=False)
    assert edit.status_code == 303 and edit.headers["location"] == f"/work/{out['version_id']}"


def test_the_zip_holds_every_file_under_the_project_folder(client, app_engine):
    sid, tok, item = _student(client, app_engine)
    out, _ = _submit(client, tok, item)
    r = client.get(f"/work/{out['version_id']}.zip")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert 'filename="CS-1-HW-3.zip"' in r.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        assert sorted(z.namelist()) == ["CS-1-HW-3/linked_list.py", "CS-1-HW-3/tests/test_linked_list.py"]
        assert z.read("CS-1-HW-3/linked_list.py").decode() == FILES[0]["content"]
    assert "a project submission has no txt form" in client.get(f"/work/{out['version_id']}.txt").text
    with zipfile.ZipFile(io.BytesIO(account.export_zip(app_engine, sid))) as z:
        names = [n for n in z.namelist() if n.startswith("work/")]
        assert any(n.endswith("/project-v1/linked_list.py") for n in names), names


def test_a_sandbox_that_could_not_run_says_so(client, app_engine):
    sid, tok, item = _student(client, app_engine)
    out, err = _submit(client, tok, item, test_report={"ran": False, "rounds": 0, "note": "No Java here."})
    assert not err
    page = client.get(f"/work/{out['version_id']}").text
    assert "Not run: No Java here." in page


def test_bad_projects_are_refused_with_the_reason(client, app_engine):
    sid, tok, item = _student(client, app_engine)
    for files, why in (([{"path": "../x.py", "content": "x"}], "path"),
                       ([{"path": "/etc/x.py", "content": "x"}], "path"),
                       ([{"path": "a\\b.py", "content": "x"}], "path"),
                       ([{"path": "src/./a.py", "content": "x"}], "path"),
                       ([{"path": "A.py", "content": "x"}, {"path": "a.py", "content": "y"}], "twice"),
                       ([{"path": "blob.bin", "content": "a\x00b"}], "text"),
                       ([], "file"),
                       ([{"path": "main.py.", "content": "x"}], "end"),
                       ([{"path": "src /a.py", "content": "x"}], "end"),
                       ([{"path": "CON.py", "content": "x"}], "Windows"),
                       ([{"path": "\uac00.py", "content": "x"}, {"path": "\u1100\u1161.py", "content": "y"}], "path"),
                       ([{"path": "\uac00", "content": "x"}, {"path": "\u1100\u1161/m.py", "content": "y"}], "path"),
                       ([{"path": "COM\u00b9.py", "content": "x"}], "path"),
                       ([{"path": "main.py\n", "content": "x"}], "path"),
                       ([{"path": "src\n/main.py", "content": "x"}], "path"),
                       ([{"path": "Main.py", "content": "x"}, {"path": "main.PY", "content": "y"}], "twice"),
                       ([{"path": "lib/nul.txt", "content": "x"}], "Windows"),
                       ([{"path": "src", "content": "x"}, {"path": "src/main.py", "content": "y"}], "folder"),
                       ([{"path": "Src/a.py", "content": "x"}, {"path": "src", "content": "y"}], "folder"),
                       ([{"path": f"f{i}.py", "content": "x"} for i in range(61)], "60")):
        msg, err = _submit(client, tok, item, files=files)
        assert err and why in msg, (files[:1], msg)
    msg, err = _tool(client, tok, "submit_draft", {"id": item, "kind": "project", "content": "print(1)"})
    assert err and "files" in msg
    msg, err = _tool(client, tok, "submit_draft", {"id": item, "kind": "source", "content": "x", "files": FILES})
    assert err and "files" in msg
    out, err = _submit(client, tok, item, files=[{"path": ".gitignore", "content": "*.pyc"},
                                                 {"path": ".vscode/settings.json", "content": "{}"}])
    assert not err, out
    out, err = _tool(client, tok, "submit_draft", {"id": item, "kind": "source", "content": "print(1)",
                                                   "filename": "hw.py"})
    assert not err and out["version"] == 2, "a one-file draft is as it was"


def test_code_is_a_project_from_an_upload_or_a_canvas_zip():
    assert upload.code_format("Implement linked_list.py in Python.") == "project"
    assert staging.format_for({"allowed_extensions": ["zip"], "description": "Write it in Java."}) == "project"
    assert staging.format_for({"allowed_extensions": ["zip", "py"], "description": "Hand in your files."}) == "project"
    assert staging.format_for({"allowed_extensions": ["zip"], "description": "Zip your photos."}) == "doc"
    assert staging.format_for({"allowed_extensions": ["py"], "description": "One file."}) == "source"


def test_a_project_never_reaches_google_docs(client, app_engine):
    from studybuddy_server import google_mirror
    sid, tok, item = _student(client, app_engine)
    _submit(client, tok, item)
    assert not [r for r in google_mirror._latest(app_engine, sid) if r["kind"] == "project"]


def test_the_file_list_is_checked_again_when_the_zip_is_built():
    from studybuddy_server import documents
    import pytest
    for bad in ({"files": [{"path": "../x", "content": "x"}]}, {"files": "nope"}, {}):
        with pytest.raises(documents.DocumentError):
            documents.project_files(json.dumps(bad))


def test_a_title_of_dots_never_makes_the_zip_climb_out(client, app_engine):
    """Codex P1, 2026-11-03: the zip's top folder comes from the title, and an imported draft can be titled "..";
    the folder is checked as each path is."""
    sid, tok, _ = _student(client, app_engine)
    item = _stage(app_engine, sid, title="..", brief={"format": "project"})
    out, _ = _submit(client, tok, item)
    r = client.get(f"/work/{out['version_id']}.zip")
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        assert all(n.startswith("project/") for n in z.namelist()), z.namelist()
