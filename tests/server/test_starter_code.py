"""Starter code (00-inbox/2026-11-03-code-project-homework-spec.md, slice 3): the files an instructor hands out
with a code assignment reach the agent's brief as whole text files, from a Canvas link or a zip uploaded beside the
assignment's PDF; a zip is opened in memory under limits, and nothing in it is run."""
import io
import json
import zipfile
from types import SimpleNamespace

from sqlalchemy import text

from studybuddy_server import staging, starter, upload
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401  (client is a fixture)
from tests.server.test_stage_notes import ReadingsClient, _assignment, _brief, _student, fake_extract  # noqa: F401
from tests.server.test_upload import _csrf, _held, _up
from tests.server.test_upload_assignment import _homework, _hw_pdf


def _zip(members: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)
    return out.getvalue()


KIT = _zip({"hw3/linked_list.py": b"class Node:\n    pass\n",
            "hw3/tests/test_linked_list.py": b"from linked_list import Node\n",
            "hw3/data/input.txt": b"1 2 3\n",
            "hw3/logo.png": b"\x89PNG\r\n\x1a\n\x00\x00",
            "hw3/old.zip": b"PK\x03\x04",
            "__MACOSX/hw3/._linked_list.py": b"junk",
            "../evil.py": b"import os\n"})


def test_a_zip_gives_its_text_files_and_says_what_it_left_out():
    files, notes = starter.read("hw3.zip", KIT)
    assert [(f["path"], f["test"]) for f in files] == [("hw3/linked_list.py", False),
                                                       ("hw3/tests/test_linked_list.py", True),
                                                       ("hw3/data/input.txt", False)]
    assert files[0]["content"] == "class Node:\n    pass\n"
    assert notes == ["hw3/logo.png: not a text file", "hw3/old.zip: a zip inside the zip is not opened",
                     "../evil.py: a path the project cannot use"]
    assert starter.read("main.py", b"print(1)\n")[0] == [{"path": "main.py", "content": "print(1)\n", "test": False}]
    assert starter.read("blob.py", b"\xff\xfe\x00")[1] == ["blob.py: not a text file"]
    assert starter.read("broken.zip", b"PK\x03\x04 not really")[1] == ["broken.zip: not a zip that opens"]


def test_a_zip_that_unpacks_huge_is_stopped_at_the_limit():
    bomb = _zip({"big.txt": b"0" * (starter.MAX_UNZIPPED + 10), "small.py": b"x = 1\n"})
    assert len(bomb) < 50_000, "it compresses to almost nothing"
    files, notes = starter.read("bomb.zip", bomb)
    assert [f["path"] for f in files] == ["small.py"] and "big.txt: over what one zip may unpack" in notes[0]
    many = _zip({f"f{i}.py": b"x" for i in range(starter.MAX_MEMBERS + 1)})
    assert starter.read("many.zip", many) == ([], [f"many.zip: more than {starter.MAX_MEMBERS} entries"])


def test_only_whole_files_fit_a_brief():
    big = {"path": "big.py", "content": "x" * (starter.STARTER_CAP - 10), "test": False}
    notes: list[str] = []
    kept = starter.fit([{"path": "a.py", "content": "a" * 20, "test": False}, big,
                        {"path": "A.py", "content": "dup", "test": False},
                        {"path": "c.py", "content": "c", "test": False}], notes)
    assert [f["path"] for f in kept] == ["a.py", "c.py"], "big.py would be cut, so it is left out whole"
    assert notes == ["big.py: left out at the brief's starter cap; it is in the original",
                     "A.py: the same path twice; the first is kept"]


class StarterClient(ReadingsClient):
    """Canvas files whose downloads are the real bytes of a starter kit."""
    FILES = {61: {"id": 61, "display_name": "hw3.zip", "url": "https://x/61", "size": len(KIT), "updated_at": "2026-09-01T10:00:00Z"},
             62: {"id": 62, "display_name": "test_hw3.py", "url": "https://x/62", "size": 30, "updated_at": "2026-09-01T10:00:00Z"},
             63: {"id": 63, "display_name": "Orange Crush.pdf", "url": "https://x/63", "size": 9, "updated_at": "2026-09-01T10:00:00Z"}}
    BYTES = {"https://x/61": KIT, "https://x/62": b"def test_it():\n    assert True\n"}

    def __init__(self):
        super().__init__()
        outer = self

        def http_get(url, timeout=60, stream=False):
            outer.session.downloads += 1
            data = outer.BYTES.get(url, f"bytes of {url}".encode())
            return SimpleNamespace(raise_for_status=lambda: None, close=lambda: None,
                                   iter_content=lambda n: iter([data[i:i + n] for i in range(0, len(data), n)]))
        self.session.get = http_get

    def get(self, path):
        self.api_calls += 1
        return self.FILES[int(path.rsplit("/", 1)[-1])]


def _code_assignment(app_engine, sid, cid, aid, exts):
    _assignment(app_engine, sid, cid, aid,
                f'<p>Implement it in Python. Starter: <a href="/courses/{cid}/files/61">kit</a>, '
                f'<a href="/courses/{cid}/files/62">tests</a>; read <a href="/courses/{cid}/files/63">this</a>.</p>')
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE canvas_snapshots SET payload = payload || CAST(:p AS jsonb) WHERE student_id = :s "
                       "AND canvas_id = :a"), {"s": sid, "a": aid, "p": json.dumps({"allowed_extensions": exts})})


def test_a_canvas_code_assignment_carries_its_starter_files(owner_engine, app_engine, fake_extract):
    sid, _, cid = _student(owner_engine, app_engine, with_files=False)
    _code_assignment(app_engine, sid, cid, 91, ["zip"])
    assert staging.stage_homework(app_engine, sid, StarterClient()) == 1
    brief = _brief(app_engine, sid, 91)
    assert brief["format"] == "project"
    assert [(f["path"], f["test"]) for f in brief["starter"]] == [
        ("hw3/linked_list.py", False), ("hw3/tests/test_linked_list.py", True), ("hw3/data/input.txt", False),
        ("test_hw3.py", True)]
    assert brief["readings"] == [{"filename": "Orange Crush.pdf", "text": "text of Orange Crush.pdf"}]
    assert "hw3/logo.png: not a text file" in brief["readings_missing"]


def test_a_document_assignment_still_leaves_code_files_out(owner_engine, app_engine, fake_extract):
    sid, _, cid = _student(owner_engine, app_engine, with_files=False)
    _code_assignment(app_engine, sid, cid, 92, [])
    with student_scope(app_engine, sid) as c:                     # an essay that links a zip: no code signal
        c.execute(text("UPDATE canvas_snapshots SET payload = payload || CAST(:p AS jsonb) WHERE canvas_id = 92"),
                  {"p": json.dumps({"description": '<p>Essay. <a href="/courses/%s/files/61">kit</a></p>' % cid})})
    staging.stage_homework(app_engine, sid, StarterClient())
    brief = _brief(app_engine, sid, 92)
    assert brief["format"] == "doc" and "starter" not in brief
    assert brief["readings_missing"] == ["hw3.zip: not a readable document"]


def _file_rows(client, app_engine, sid, kinds: dict[str, str]):
    """Post 2 with a kind per held row, keyed by filename."""
    form = {"csrf": _csrf(client)}
    for r in _held(app_engine, sid):
        if r.state == "pending":
            form.update({f"kind-{r.id}": kinds[r.filename], f"course-{r.id}": "PHY-1021",
                         f"day-{r.id}": "2026-11-12"})
    return client.post("/upload/file", data=form)


def test_a_zip_uploaded_with_its_assignment_becomes_its_starter(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    _up(client, files=[("PHY 1021 hw3.pdf", _hw_pdf()), ("hw3.zip", KIT)])
    held = {r.filename: r for r in _held(app_engine, sid)}
    assert (held["hw3.zip"].state, held["hw3.zip"].kind) == ("pending", "starter")
    page = client.get("/?tab=upload").text
    assert "<option value=starter selected>Starter code</option>" in page
    assert _file_rows(client, app_engine, sid, {"PHY 1021 hw3.pdf": "assignment", "hw3.zip": "starter"}
                      ).headers["location"].endswith("up=2")
    [item] = _homework(app_engine, sid)
    assert [f["path"] for f in item.brief["starter"]] == ["hw3/linked_list.py", "hw3/tests/test_linked_list.py",
                                                          "hw3/data/input.txt"]
    assert "hw3/logo.png: not a text file" in item.brief["readings_missing"]
    assert [r.filename for r in _held(app_engine, sid)] == ["PHY 1021 hw3.pdf"], "the zip lives in the brief now"


def test_starter_code_needs_its_assignment_in_the_same_filing(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    _up(client, files=[("hw3.zip", KIT)])
    _file_rows(client, app_engine, sid, {"hw3.zip": "starter"})
    assert _held(app_engine, sid)[0].why == upload.REFUSED["alone"]
    _file_rows(client, app_engine, sid, {"hw3.zip": "lecture"})
    assert _held(app_engine, sid)[0].why == upload.REFUSED["code"], "a zip is starter code or nothing"
    _up(client, files=[("notes.pdf", _hw_pdf())])
    _file_rows(client, app_engine, sid, {"hw3.zip": "lecture", "notes.pdf": "starter"})
    assert next(r for r in _held(app_engine, sid) if r.filename == "notes.pdf").why == upload.REFUSED["code"]
    assert _homework(app_engine, sid) == []


def test_the_project_brief_says_to_build_on_the_starter():
    from studybuddy_server import tools
    assert "starter" in tools.PROJECT_WRITE and "keep their names" in tools.PROJECT_WRITE


def test_only_stored_or_deflated_members_are_opened():
    """Codex P1, 2026-11-03: zipfile decompresses LZMA and bzip2 members with no bound on what they allocate, so a
    small zip could take the web process's memory before the read limit applied. Deflate is decompressed in bounded
    steps; nothing else is opened."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("a.py", b"x = 1\n", compress_type=zipfile.ZIP_LZMA)
        z.writestr("b.py", b"y = 2\n", compress_type=zipfile.ZIP_BZIP2)
        z.writestr("c.py", b"z = 3\n", compress_type=zipfile.ZIP_STORED)
    files, notes = starter.read("kit.zip", out.getvalue())
    assert [f["path"] for f in files] == ["c.py"]
    assert notes == ["a.py: compressed in a way StudyBuddy does not open", "b.py: compressed in a way StudyBuddy does not open"]


def test_a_corrupt_member_is_a_note_not_a_crash():
    good = _zip({"a.py": "".join(f"value_{i} = {i * 7919 % 1000}\n" for i in range(400)).encode(),
                 "b.py": b"ok = True\n"})
    at = good.index(b"a.py") + 4 + 10                # inside a.py's deflated bytes, past its local header
    bad = good[:at] + bytes(b ^ 0xFF for b in good[at:at + 20]) + good[at + 20:]
    files, notes = starter.read("kit.zip", bad)
    assert [f["path"] for f in files] == ["b.py"] and notes == ["a.py: could not be read"]


def test_a_document_that_looks_like_starter_code_is_still_a_document(client, app_engine, owner_engine):
    """Codex P2: a document whose text is the held row's own JSON shape is a document; only a file StudyBuddy read as
    code is starter code, whatever its text says."""
    sid = _seed(owner_engine, app_engine, client)
    forged = json.dumps({starter.MARK: True, "files": [1], "notes": ["x"]})
    assert upload.guess_kind("transcript.txt", forged, True) == "lecture"
    with student_scope(app_engine, sid) as c:      # held as a document, the text StudyBuddy read from it
        c.execute(text("INSERT INTO uploads (student_id, filename, state, kind, text) "
                       "VALUES (:s, 'transcript.txt', 'pending', 'lecture', :t)"), {"s": sid, "t": forged})
    _file_rows(client, app_engine, sid, {"transcript.txt": "starter"})
    assert _held(app_engine, sid)[0].why == upload.REFUSED["code"]


def test_two_starter_files_with_one_assignment_are_both_kept(client, app_engine, owner_engine):
    """Codex P2: each starter row replaced the brief's whole list, so the last one filed won."""
    sid = _seed(owner_engine, app_engine, client)
    _up(client, files=[("PHY 1021 hw3.pdf", _hw_pdf()), ("main.py", b"def main():\n    pass\n"),
                       ("test_main.py", b"from main import main\n")])
    _file_rows(client, app_engine, sid, {"PHY 1021 hw3.pdf": "assignment", "main.py": "starter",
                                         "test_main.py": "starter"})
    [item] = _homework(app_engine, sid)
    assert sorted((f["path"], f["test"]) for f in item.brief["starter"]) == [("main.py", False),
                                                                             ("test_main.py", True)]


def test_a_long_reading_first_does_not_hide_the_starter(owner_engine, app_engine, fake_extract, monkeypatch):
    """Codex P2: the link loop stopped at the reading cap, so a zip linked after a long PDF was never read."""
    monkeypatch.setattr(staging, "READINGS_CAP", 5)
    sid, _, cid = _student(owner_engine, app_engine, with_files=False)
    _assignment(app_engine, sid, cid, 93, f'<p>In Python. Read <a href="/courses/{cid}/files/63">this</a>, '
                                         f'then <a href="/courses/{cid}/files/61">the kit</a>.</p>')
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE canvas_snapshots SET payload = payload || CAST(:p AS jsonb) WHERE canvas_id = 93"),
                  {"p": json.dumps({"allowed_extensions": ["zip"]})})
    staging.stage_homework(app_engine, sid, StarterClient())
    brief = _brief(app_engine, sid, 93)
    assert [f["path"] for f in brief["starter"]][:1] == ["hw3/linked_list.py"]
    assert brief["readings"][0]["text"] == "text "


def test_a_zip_python_cannot_open_is_a_note():
    """Codex P2, pass 2: a central directory asking for a newer zip version raised NotImplementedError out of
    ZipFile() itself, before any member was read."""
    good = _zip({"a.py": b"x = 1\n"})
    at = good.index(b"PK\x01\x02") + 6                    # the central entry's "version needed to extract"
    newer = good[:at] + bytes([99, 0]) + good[at + 2:]
    assert starter.read("kit.zip", newer) == ([], ["kit.zip: not a zip that opens"])


class ManyStarters(StarterClient):
    FILES = {70 + i: {"id": 70 + i, "display_name": f"part{i}.py", "url": f"https://x/{70 + i}", "size": 450,
                      "updated_at": "2026-09-01T10:00:00Z"} for i in range(5)}
    BYTES = {f"https://x/{70 + i}": (f"# part {i}\n" + "x = 1\n" * 65).encode() for i in range(5)}


def test_starter_links_past_the_cap_are_not_downloaded(owner_engine, app_engine, fake_extract, monkeypatch):
    """Codex P1, pass 2: every linked starter file was held whole until one fit at the end; a description linking
    many large files could fill the worker's memory. Files are fitted as they come, and once the cap is spent the
    rest are named, not fetched."""
    monkeypatch.setattr(starter, "STARTER_CAP", 900)
    sid, _, cid = _student(owner_engine, app_engine, with_files=False)
    links = ", ".join(f'<a href="/courses/{cid}/files/{70 + i}">part {i}</a>' for i in range(5))
    _assignment(app_engine, sid, cid, 94, f"<p>Implement it in Python: {links}.</p>")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE canvas_snapshots SET payload = payload || CAST(:p AS jsonb) WHERE canvas_id = 94"),
                  {"p": json.dumps({"allowed_extensions": ["zip"]})})
    client = ManyStarters()
    staging.stage_homework(app_engine, sid, client)
    brief = _brief(app_engine, sid, 94)
    assert [f["path"] for f in brief["starter"]] == ["part0.py", "part1.py"]
    assert client.session.downloads == 2, "the three that could not fit were never fetched"
    assert brief["readings_missing"] == [f"part{i}.py: left out at the brief's starter cap; it is on Canvas"
                                         for i in (2, 3, 4)]


def test_a_zip_of_many_files_does_not_count_against_the_upload_batch(client, app_engine, owner_engine):
    """Codex P2, pass 2: the zip's own file list replaced the upload batch's, so 30 files inside one zip read as
    "20 more" uploads refused."""
    sid = _seed(owner_engine, app_engine, client)
    _up(client, files=[("kit.zip", _zip({f"f{i}.py": b"x = 1\n" for i in range(30)}))])
    assert [(r.filename, r.state) for r in _held(app_engine, sid)] == [("kit.zip", "pending")]


def test_a_starter_already_filed_or_dropped_is_not_attached_again(client, app_engine, owner_engine):
    """Codex P2, pass 2: filing read its rows in one transaction and attached in another, so a starter filed or
    dropped in between was attached from the stale read."""
    sid = _seed(owner_engine, app_engine, client)
    _up(client, files=[("PHY 1021 hw3.pdf", _hw_pdf()), ("main.py", b"def main():\n    pass\n")])
    held = {r.filename: r for r in _held(app_engine, sid)}
    done = upload._file_assignment(app_engine, sid, "PHY-1021", held["PHY 1021 hw3.pdf"].id, "PHY 1021 hw3.pdf",
                                   held["PHY 1021 hw3.pdf"].text, "2026-11-12")
    with student_scope(app_engine, sid) as c:
        c.execute(text("DELETE FROM uploads WHERE id = :i"), {"i": held["main.py"].id})
    upload._file_starter(app_engine, sid, "PHY-1021", held["main.py"].id, held["main.py"].text, [done])
    [item] = _homework(app_engine, sid)
    assert "starter" not in item.brief


def test_left_out_notes_stay_short_whatever_the_zip_names():
    """Codex P2, pass 3: each rejected name went into the notes whole, so 200 five-thousand-character names made a
    megabyte of brief out of a tiny zip."""
    kit = _zip({"ok.py": b"x = 1\n", **{"bad*" + "n" * 5000 + str(i): b"y" for i in range(200)}})
    files, notes = starter.read("kit.zip", kit)
    assert [f["path"] for f in files] == ["ok.py"]
    assert len(notes) <= starter.MAX_NOTES + 1 and sum(len(n) for n in notes) < 5_000
    assert notes[-1] == f"and {200 - starter.MAX_NOTES} more left out of kit.zip"


class Unicode(StarterClient):
    BODY = ("# " + "é" * 39_000 + "\n").encode()          # 39,003 characters, 78,003 bytes
    FILES = {80: {"id": 80, "display_name": "names.py", "url": "https://x/80", "size": len(BODY),
                  "updated_at": "2026-09-01T10:00:00Z"}}
    BYTES = {"https://x/80": BODY}


def test_a_file_that_fits_in_characters_is_fetched_whatever_its_bytes(owner_engine, app_engine, fake_extract):
    """Codex P2, pass 3: Canvas sizes are bytes and the cap is characters, so a non-English file that fits was
    skipped unread. Only a file too big even at one character per four bytes is skipped unfetched."""
    sid, _, cid = _student(owner_engine, app_engine, with_files=False)
    _assignment(app_engine, sid, cid, 95, f'<p>In Python: <a href="/courses/{cid}/files/80">names</a>.</p>')
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE canvas_snapshots SET payload = payload || CAST(:p AS jsonb) WHERE canvas_id = 95"),
                  {"p": json.dumps({"allowed_extensions": ["zip"]})})
    staging.stage_homework(app_engine, sid, Unicode())
    assert [f["path"] for f in _brief(app_engine, sid, 95)["starter"]] == ["names.py"]


def test_a_long_name_is_shortened_only_where_it_is_said():
    """Codex P2, pass 4: the shortened name was the one read, so a long zip name lost its .zip."""
    long = "a" * 90
    assert [f["path"] for f in starter.read(long + ".zip", _zip({"x.py": b"x = 1\n"}))[0]] == ["x.py"]
    assert [f["path"] for f in starter.read(long + ".py", b"x = 1\n")[0]] == [long + ".py"]


def test_the_starter_notes_in_a_brief_are_bounded_however_many_files_were_cut():
    """Codex P2, pass 4: fit() named every file it left out, and nine zips filed together could make a megabyte of
    notes from valid paths alone."""
    notes: list[str] = []
    many = [{"path": f"{'d' * 150}/f{i}.py", "content": "x" * 200, "test": False} for i in range(500)]
    starter.fit(many, notes)
    assert len(notes) <= starter.MAX_NOTES + 1 and notes[-1].startswith("and ")
    assert len(starter.bound(["n" * 100] * 300)) <= 2 * starter.MAX_NOTES + 1
