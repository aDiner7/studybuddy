"""Uploading, without touching Google."""
import json

import pytest

from studybuddy.drive import DRIVE_SCOPES, doc_id, doc_url, upload_html


class _Files:
    def __init__(self, log): self.log = log
    def create(self, **kw): self.log.append(("create", kw)); return _Exec("NEW")
    def update(self, **kw): self.log.append(("update", kw)); return _Exec(kw["fileId"])
    def get(self, **kw):
        self.log.append(("get", kw))
        return _Exec({"id": kw["fileId"], "capabilities": {"canEdit": True}})


class _Exec:
    def __init__(self, value): self.value = value
    def execute(self): return self.value if isinstance(self.value, dict) else {"id": self.value}


class _Service:
    def __init__(self): self.log = []
    def files(self): return _Files(self.log)


def test_the_scopes_are_write_to_own_files_and_read_only_never_full_drive():
    """`drive.file` is write access to what this tool made, and nothing else.
    `drive.readonly` is read access to the user's Drive, for the recording
    inbox. Never `drive`, which is read AND write to everything Ari owns."""
    assert DRIVE_SCOPES == ["https://www.googleapis.com/auth/drive.file",
                            "https://www.googleapis.com/auth/drive.readonly"]
    assert "https://www.googleapis.com/auth/drive" not in DRIVE_SCOPES


def test_an_existing_document_is_replaced_not_duplicated():
    """The API can replace content, which the MCP connector cannot. A restyle
    must keep the link Ari already has rather than stranding it."""
    service = _Service()
    got = upload_html(service, "T", "<p>hi</p>", file_id="ABC")
    assert got == "ABC"
    assert service.log[0][0] == "update"
    assert service.log[0][1]["fileId"] == "ABC"


def test_without_an_id_a_new_document_is_created():
    service = _Service()
    assert upload_html(service, "T", "<p>hi</p>") == "NEW"
    assert service.log[0][0] == "create"


def test_the_id_is_read_back_out_of_a_stored_url():
    """Ids live in the URLs already in frontmatter; a second record of the
    same fact would drift from the first."""
    assert doc_id("https://docs.google.com/document/d/1AbC-_9/edit") == "1AbC-_9"
    assert doc_id("") == ""
    assert doc_id("https://example.test/nope") == ""


def test_url_and_id_round_trip():
    assert doc_id(doc_url("1AbC-_9")) == "1AbC-_9"


def _http_error(status):
    from googleapiclient.errors import HttpError
    class _R:
        pass
    _R.status, _R.reason = status, "refused"
    return HttpError(_R(), b'{"error": {"code": %d}}' % status)


class _Refusing(_Files):
    """Drive refusing an update for a file this app did not create: the file
    is out of reach on the update AND on a plain get."""
    def update(self, **kw):
        self.log.append(("update-refused", kw))
        raise _http_error(404)
    def get(self, **kw):
        self.log.append(("get-refused", kw))
        raise _http_error(404)


class _RefusingService(_Service):
    def files(self): return _Refusing(self.log)


def test_a_document_this_tool_did_not_create_falls_back_to_a_new_one():
    """`drive.file` reaches only files this app created. The Docs made earlier
    through the MCP connector belong to a different client, so replacing them
    is refused permanently -- and a course whose notes can never upload is a
    worse outcome than a new link."""
    service = _RefusingService()
    assert upload_html(service, "T", "<p>hi</p>", file_id="FOREIGN") == "NEW"
    assert [kind for kind, _ in service.log] == ["update-refused", "get-refused", "create"]


def test_a_refused_update_on_a_file_still_ours_raises_rather_than_duplicating():
    """2026-09-06: three updates landed, their replies came back as refusals
    on a bad connection, and the fallback minted three duplicates at the top
    of Ari's Drive. A file Drive still shows as editable was never foreign,
    so the refusal is surfaced and nothing is created."""
    import pytest

    class _Flaky(_Files):
        def update(self, **kw):
            self.log.append(("update-refused", kw))
            raise _http_error(403)

    class _S(_Service):
        def files(self): return _Flaky(self.log)

    service = _S()
    with pytest.raises(Exception):
        upload_html(service, "T", "<p>hi</p>", file_id="MINE")
    assert [kind for kind, _ in service.log] == ["update-refused", "get"]
    assert not any(kind == "create" for kind, _ in service.log)


def test_an_unexpected_failure_is_not_swallowed():
    """A quota error or a network fault must surface, not silently mint
    duplicate documents on every run."""
    import pytest

    class _Broken(_Files):
        def update(self, **kw):
            from googleapiclient.errors import HttpError
            class _R:
                status, reason = 500, "Server Error"
            raise HttpError(_R(), b"{}")

    class _S(_Service):
        def files(self): return _Broken(self.log)

    with pytest.raises(Exception):
        upload_html(_S(), "T", "<p>hi</p>", file_id="X")


def test_the_api_being_disabled_is_reported_with_the_fix_not_a_stack_trace():
    """The first thing a new Drive grant hits: consent succeeds, the token is
    written, and only the first upload reveals the API was never switched on
    in the Cloud project. The fix is a console click nobody can guess from a
    traceback, so the URL Google supplies is passed through."""
    import pytest
    from studybuddy.drive import DriveNotEnabled

    class _Disabled(_Files):
        def create(self, **kw):
            from googleapiclient.errors import HttpError
            class _R:
                status, reason = 403, "Forbidden"
            raise HttpError(_R(), (
                b'{"error": {"message": "Google Drive API has not been used in '
                b'project 1234 before or it is disabled. Enable it by visiting '
                b'https://console.developers.google.com/apis/api/drive.googleapis.com/'
                b'overview?project=1234 then retry.", "status": "PERMISSION_DENIED"}}'))

    class _S(_Service):
        def files(self): return _Disabled(self.log)

    with pytest.raises(DriveNotEnabled) as caught:
        upload_html(_S(), "T", "<p>hi</p>")
    assert "drive.googleapis.com" in str(caught.value)
    assert "project=1234" in str(caught.value)


def test_a_different_403_still_raises_the_original():
    """Only accessNotConfigured means "switch the API on". A quota or policy
    403 must not be reported as that."""
    import pytest

    class _Denied(_Files):
        def create(self, **kw):
            from googleapiclient.errors import HttpError
            class _R:
                status, reason = 403, "Forbidden"
            raise HttpError(_R(), b'{"error": {"message": "Rate limit exceeded"}}')

    class _S(_Service):
        def files(self): return _Denied(self.log)

    from studybuddy.drive import DriveNotEnabled
    with pytest.raises(Exception) as caught:
        upload_html(_S(), "T", "<p>hi</p>")
    assert not isinstance(caught.value, DriveNotEnabled)


class _Raw:
    """Returns the response as-is. The _Exec above wraps its argument in an
    {"id": ...} envelope, which is right for create/update and wrong for a
    list response -- using it here made every lookup miss."""
    def __init__(self, value): self.value = value
    def execute(self): return self.value


class _Tree:
    """A tiny in-memory Drive: enough to exercise find-then-create."""
    def __init__(self, existing=None):
        self.items = dict(existing or {})       # id -> (name, parent, mime)
        self.created, self.moves = [], []
        self._next = 0

    def files(self): return _TreeFiles(self)

    def _new_id(self):
        self._next += 1
        return f"id{self._next}"


class _TreeFiles:
    def __init__(self, tree): self.tree = tree

    def list(self, q="", **kw):
        import re
        # Parse the quoted value the way Drive does -- honouring backslash
        # escapes. A naive [^']* stops at an escaped apostrophe and makes the
        # fake disagree with the real API about what was asked for.
        raw = re.search(r"name = '((?:[^'\\]|\\.)*)'", q).group(1)
        name = re.sub(r"\\(.)", r"\1", raw)
        # A query with no parent clause searches the whole Drive, which is
        # how the root folder is found after the user moves it.
        scope = re.search(r"'([^']*)' in parents", q)
        parent = scope.group(1) if scope else None
        want_folder = "folder" in q
        hits = [i for i, (n, p, m) in self.tree.items.items()
                if n == name and (parent is None or p == parent)
                and (m.endswith("folder") if want_folder else True)]
        return _Raw({"files": [{"id": i} for i in hits]})

    def create(self, body=None, **kw):
        new = self.tree._new_id()
        self.tree.items[new] = (body["name"], (body.get("parents") or ["root"])[0],
                                body.get("mimeType", "file"))
        self.tree.created.append(body["name"])
        return _Raw({"id": new})

    def get(self, fileId=None, **kw):
        return _Raw({"parents": [self.tree.items[fileId][1]]})

    def update(self, fileId=None, addParents=None, removeParents=None, **kw):
        if addParents:
            name, _, mime = self.tree.items[fileId]
            self.tree.items[fileId] = (name, addParents, mime)
            self.tree.moves.append((fileId, addParents, removeParents))
        return _Raw({"id": fileId})


def test_a_folder_is_reused_not_duplicated():
    """Drive allows two folders with the same name in the same place. Creating
    blind would split a course's notes across two identical-looking folders on
    the second run."""
    from studybuddy.drive import folder_path
    tree = _Tree()
    first = folder_path(tree, "Canvas Agent", "2026 Fall", parent="root")
    made = list(tree.created)
    second = folder_path(tree, "Canvas Agent", "2026 Fall", parent="root")
    assert first == second
    assert tree.created == made          # nothing created the second time


def test_nested_folders_are_built_in_order():
    from studybuddy.drive import folder_path
    tree = _Tree()
    leaf = folder_path(tree, "Canvas Agent", "2026 Fall", "Data Structures",
                       parent="root")
    assert tree.created == ["Canvas Agent", "2026 Fall", "Data Structures"]
    assert tree.items[leaf][0] == "Data Structures"


def test_moving_a_file_removes_its_old_parent():
    """Drive treats parents as a SET: adding without removing leaves the file
    in both places, which is how one document ends up in two folders."""
    from studybuddy.drive import place
    tree = _Tree({"doc": ("Arrays", "root", "document")})
    place(tree, "doc", "folderA")
    assert tree.moves == [("doc", "folderA", "root")]


def test_a_file_already_in_the_right_folder_is_left_alone():
    from studybuddy.drive import place
    tree = _Tree({"doc": ("Arrays", "folderA", "document")})
    place(tree, "doc", "folderA")
    assert tree.moves == []


def test_an_apostrophe_in_a_course_name_cannot_break_the_query():
    """Drive queries are single-quoted; an unescaped apostrophe ends the
    string early and the lookup silently matches nothing -- so every run
    would create another folder."""
    from studybuddy.drive import ensure_folder
    tree = _Tree()
    first = ensure_folder(tree, "Newton's Laws", "root")
    second = ensure_folder(tree, "Newton's Laws", "root")
    assert first == second


def test_the_term_label_follows_the_academic_year():
    from studybuddy.drive import term_label
    from datetime import date
    assert term_label(date(2026, 8, 31)) == "2026 Fall"
    assert term_label(date(2026, 12, 20)) == "2026 Fall"
    assert term_label(date(2027, 2, 1)) == "2027 Spring"
    assert term_label(date(2026, 6, 15)) == "2026 Summer"


def test_every_course_gets_the_same_subfolders():
    """An empty Quizzes folder is information: the course is known and nothing
    has arrived yet, which is the normal state in week one."""
    from studybuddy.drive import COURSE_SUBFOLDERS, ensure_course_tree

    class _Extract:
        course_name = "Prayer Seminar (JTH 1022)"

    tree = _Tree()
    ensure_course_tree(tree, "JTH-1022", _Extract(), "2026 Fall")
    # Plain name, like the board and the notes uploader. Three writers naming
    # the folder two ways gave every course a twin in Drive (2026-09-03).
    assert tree.created == ["StudyBuddy", "2026 Fall", "Prayer Seminar",
                            *COURSE_SUBFOLDERS]


def test_a_second_sweep_adds_no_folders():
    """The sweep runs twice a day; creating blind would add a folder set each
    time."""
    from studybuddy.drive import ensure_course_tree

    class _Extract:
        course_name = "Prayer Seminar (JTH 1022)"

    tree = _Tree()
    ensure_course_tree(tree, "JTH-1022", _Extract(), "2026 Fall")
    made = list(tree.created)
    ensure_course_tree(tree, "JTH-1022", _Extract(), "2026 Fall")
    assert tree.created == made


def test_a_course_with_no_name_falls_back_to_its_code():
    from studybuddy.drive import ensure_course_tree
    tree = _Tree()
    ensure_course_tree(tree, "ZZZ-9999", None, "2026 Fall")
    assert "ZZZ-9999" in tree.created


class SampleTerm:
    """A semester small enough to live in the test, standing in for the
    gitignored extracts. COM-1320 is last spring. HES-1040 has a dated term
    and no meeting times. The other six are in session."""

    CURRENT = ("JTH-1022", "ECO-1010", "PHY-1021", "POL-1101", "COM-1301", "MAT-1412")

    @staticmethod
    def write(directory) -> None:
        directory.mkdir(exist_ok=True)
        for code in SampleTerm.CURRENT:
            SampleTerm._one(directory, code, "2026-08-24", "2026-12-20", meetings=True)
        SampleTerm._one(directory, "HES-1040", "2026-08-24", "2026-12-20", meetings=False)
        SampleTerm._one(directory, "COM-1320", "2026-01-12", "2026-05-08", meetings=True)

    @staticmethod
    def _one(directory, code: str, start: str, end: str, meetings: bool) -> None:
        body = {
            "course_name": code,
            "components": [{"name": "Exam", "weight_pct": 100}],
            "key_dates": [],
            "term_start": start,
            "term_end": end,
        }
        if meetings:
            body["meeting_times"] = [{"days": ["MO", "WE"], "start": "10:00", "end": "11:15"}]
        (directory / f"{code}.json").write_text(json.dumps(body))


def test_current_courses_is_the_same_rule_the_board_uses(tmp_path, monkeypatch):
    """Defined once, so the folders in Drive and the tabs on the board cannot
    disagree about what the student is taking. The real extracts are one
    student's semester and are not in the repo."""
    from studybuddy.drive import current_courses
    from studybuddy.extract import syllabus
    ext = tmp_path / "extracts"
    SampleTerm.write(ext)
    monkeypatch.setattr(syllabus, "EXTRACT_DIR", ext)
    codes = [code for code, _ in current_courses()]
    assert "COM-1320" not in codes          # last spring, not this term
    assert "JTH-1022" in codes and len(codes) >= 6
    assert "HES-1040" in codes              # dated term, no clock times


def test_node_is_found_without_a_PATH(monkeypatch):
    """launchd hands a job a near-empty environment, and mmdc's shebang is
    `#!/usr/bin/env node`. Running it directly under the scheduler failed with
    "env: node: No such file or directory", and every scheduled document
    silently lost its diagram. Found by triggering the job through launchctl,
    not by running it in a shell."""
    import shutil, sys
    from studybuddy import mermaid
    if sys.platform != "darwin" or not shutil.which("node"):
        pytest.skip("the Homebrew fallback directories are a Mac fact")
    monkeypatch.setenv("PATH", "")
    assert mermaid.node_binary().endswith("node")


def test_no_node_anywhere_reports_unavailable(monkeypatch):
    """A missing renderer must degrade to the source block, not crash a sweep."""
    from studybuddy import mermaid
    from studybuddy import platform
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(platform, "tool_dirs", lambda: ())
    assert mermaid.node_binary() == ""
    assert mermaid.available() is False
    assert mermaid.png_of("graph TD\n A --> B\n") is None


def test_a_root_folder_the_user_moved_is_found_not_rebuilt():
    """Ari moved "StudyBuddy" into a folder of his own (2026-09-03). A lookup
    pinned to My Drive built a second, empty "StudyBuddy" and pointed the
    recording inbox at it."""
    from studybuddy.drive import FOLDER_MIME, ROOT_FOLDER, folder_path
    tree = _Tree({"work": ("03 Work & Projects", "root", FOLDER_MIME),
                  "studybuddy": (ROOT_FOLDER, "work", FOLDER_MIME)})
    term = folder_path(tree, ROOT_FOLDER, "2026 Fall")
    assert tree.created == ["2026 Fall"]
    assert tree.items[term][1] == "studybuddy"


def test_the_older_of_two_root_folders_wins():
    """The one built before the fix is empty; the original holds the courses.
    Drive returns the listing oldest-first when asked, and the fake keeps
    insertion order, so the first hit is the original."""
    from studybuddy.drive import FOLDER_MIME, ROOT_FOLDER, root_folder
    tree = _Tree({"studybuddy": (ROOT_FOLDER, "work", FOLDER_MIME),
                  "stray": (ROOT_FOLDER, "root", FOLDER_MIME)})
    assert root_folder(tree) == "studybuddy"
    assert tree.created == []


def test_replacing_a_binary_also_renames_it():
    """A corrected handed-in filename must rename the Drive file, or the
    dashboard's label and the file disagree."""
    import tempfile
    from pathlib import Path
    from studybuddy.drive import upload_binary
    svc = _Service()
    with tempfile.NamedTemporaryFile(suffix=".py") as f:
        upload_binary(svc, "hw1.py", Path(f.name), "text/plain", file_id="OLD")
    op, kw = svc.log[-1]
    assert op == "update" and kw["body"] == {"name": "hw1.py"}


def test_a_file_the_app_may_read_but_not_write_gets_a_new_document():
    """2026-09-08: one quiz Doc answered every plain get as editable, yet
    every update was refused with "the user has not granted the app write
    access to the file", twelve sweeps running. `canEdit` is the USER's
    capability, not this app's; when Drive says in words that the app cannot
    write, a new document is the only way the note ever uploads again."""
    from googleapiclient.errors import HttpError

    class _ReadOnlyForApp(_Files):
        def update(self, **kw):
            self.log.append(("update-refused", kw))
            class _R:
                pass
            _R.status, _R.reason = 403, "refused"
            raise HttpError(_R(), b'{"error": {"code": 403, "message": "The user has not '
                                  b'granted the app 252947084911 write access to the file X"}}')

    class _S(_Service):
        def files(self): return _ReadOnlyForApp(self.log)

    service = _S()
    assert upload_html(service, "T", "<p>hi</p>", file_id="X") == "NEW"
    assert [kind for kind, _ in service.log] == ["update-refused", "create"]


def test_a_folder_has_a_link_like_a_doc():
    from studybuddy.drive import folder_url
    assert folder_url("1aBc_d") == "https://drive.google.com/drive/folders/1aBc_d"
