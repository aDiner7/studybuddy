"""The train 31 review's owed items (results/TRAIN31-REVIEW.md): a zip's entry count is checked before Python builds
its file list, a member whose compressed bytes far outrun what it unpacks to is not opened, a starter upload counts
against the upload's time, a Canvas code brief keeps a linked .md or .txt as a reading, and starter code filed with an
assignment that read as writing makes it a project."""
import io
import json
import zipfile

from sqlalchemy import text

from studybuddy_server import staging, starter, upload
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401  (client is a fixture)
from tests.server.test_stage_notes import _assignment, _brief, _student, fake_extract  # noqa: F401
from tests.server.test_starter_code import KIT, StarterClient, _file_rows, _zip
from tests.server.test_upload import _held, _up
from tests.server.test_upload_assignment import _homework, _hw_pdf


def test_a_zip_with_too_many_entries_is_refused_before_it_is_parsed(monkeypatch):
    """SHOULD-FIX 1: zipfile built a ZipInfo for every central entry before the 500 cap was checked."""
    many = _zip({f"f{i}.py": b"" for i in range(starter.MAX_MEMBERS + 1)})
    built = []
    real = zipfile.ZipFile
    monkeypatch.setattr(starter.zipfile, "ZipFile", lambda *a, **k: built.append(1) or real(*a, **k))
    assert starter.read("many.zip", many) == ([], [f"many.zip: more than {starter.MAX_MEMBERS} entries"])
    assert built == [], "refused from the end record's count, before the file list is built"


def _stretched(member: str, body: bytes, extra: int) -> bytes:
    """A zip whose one deflated member carries `extra` bytes of empty deflate blocks before its real data: tiny
    output, large input, the shape that makes zlib work for nothing."""
    import zlib
    comp = zlib.compressobj(9, zlib.DEFLATED, -15)
    empty = b"\x00\x00\x00\xff\xff" * (extra // 5)          # non-final stored blocks of length 0
    raw = empty + comp.compress(body) + comp.flush()
    info = zipfile.ZipInfo(member)
    info.compress_type = zipfile.ZIP_DEFLATED
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(info, body)
    data = bytearray(out.getvalue())
    # Rewrite by hand: local header, data, central entry, end record, with the stretched stream.
    import struct
    crc = zlib.crc32(body)
    name = member.encode()
    local = struct.pack("<4s5H3L2H", b"PK\x03\x04", 20, 0, 8, 0, 0, crc, len(raw), len(body), len(name), 0) + name
    central = struct.pack("<4s6H3L5H2L", b"PK\x01\x02", 20, 20, 0, 8, 0, 0, crc, len(raw), len(body), len(name),
                          0, 0, 0, 0, 0, 0) + name
    end = struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, 1, 1, len(central), len(local) + len(raw), 0)
    return local + raw + central + end


def test_a_member_whose_input_far_outruns_its_output_is_not_opened():
    """SHOULD-FIX 2: output was capped at 2 MB, but a member could make zlib chew megabytes of empty blocks."""
    stretched = _stretched("a.py", b"x = 1\n", 2_000_000)
    files, notes = starter.read("kit.zip", stretched)
    assert files == [] and notes == ["a.py: compressed oddly (far more bytes in than out)"]
    ok = _zip({"big.py": bytes(range(256)) * 400})           # incompressible: input a little over output
    assert starter.read("ok.zip", ok)[1] == ["big.py: not a text file"], "binary: a note, not a ratio refusal"
    text_ok = _zip({"long.py": "".join(f"v{i} = {i * 7919 % 9973}\n" for i in range(5000)).encode()})
    assert [f["path"] for f in starter.read("text.zip", text_ok)[0]] == ["long.py"]


def test_a_starter_upload_counts_against_the_upload_s_time(client, app_engine, owner_engine, monkeypatch):
    """SHOULD-FIX 2: the starter branch of take() was not charged against REQUEST_SECONDS."""
    sid = _seed(owner_engine, app_engine, client)
    monkeypatch.setattr(upload, "REQUEST_SECONDS", -1.0)
    _up(client, files=[("hw3.zip", KIT)])
    row = _held(app_engine, sid)[0]
    assert (row.state, row.why) == ("refused", upload.REFUSED["slow"])


class Spec(StarterClient):
    FILES = {**StarterClient.FILES,
             64: {"id": 64, "display_name": "instructions.md", "url": "https://x/64", "size": 22,
                  "updated_at": "2026-09-01T10:00:00Z"},
             65: {"id": 65, "display_name": "notes.txt", "url": "https://x/65", "size": 12,
                  "updated_at": "2026-09-01T10:00:00Z"}}
    BYTES = {**StarterClient.BYTES, "https://x/64": b"# HW3\nWrite push(x).\n", "https://x/65": b"Due Friday.\n"}


def test_a_canvas_code_brief_keeps_a_linked_markdown_file_as_a_reading(owner_engine, app_engine):
    """NIT 1: a linked instructions.md became starter code, which the agent is told to hand back among its files.
    Train 32 review (Codex P2): it then fell to the lecture-material check, which takes no .md or .txt, so the
    brief lost the instructions. Real check and real reader here, nothing patched."""
    sid, _, cid = _student(owner_engine, app_engine, with_files=False)
    _assignment(app_engine, sid, cid, 96, f'<p>In Python. <a href="/courses/{cid}/files/64">spec</a>, '
                                         f'<a href="/courses/{cid}/files/65">notes</a>, '
                                         f'<a href="/courses/{cid}/files/61">kit</a>.</p>')
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE canvas_snapshots SET payload = payload || CAST(:p AS jsonb) WHERE canvas_id = 96"),
                  {"p": json.dumps({"allowed_extensions": ["zip"]})})
    staging.stage_homework(app_engine, sid, Spec())
    brief = _brief(app_engine, sid, 96)
    assert brief["readings"] == [{"filename": "instructions.md", "text": "# HW3\nWrite push(x).\n"},
                                 {"filename": "notes.txt", "text": "Due Friday.\n"}]
    assert not {"instructions.md", "notes.txt"} & {f["path"] for f in brief["starter"]}
    assert not [m for m in brief["readings_missing"] if "instructions.md" in m or "notes.txt" in m]


def test_a_member_comment_that_spells_the_marker_is_not_an_entry():
    """Train 32 review (Codex P3): the marker was counted anywhere in the directory, comments and names included,
    so one file whose comment repeats PK\\x01\\x02 was refused as 501 entries. Entries are walked, as zipfile reads."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        info = zipfile.ZipInfo("main.py")
        info.comment = b"PK\x01\x02" * 500
        z.writestr(info, "print(1)\n")
    files, notes = starter.read("kit.zip", out.getvalue())
    assert [f["path"] for f in files] == ["main.py"] and notes == []


def test_starter_code_with_a_written_assignment_makes_it_a_project(client, app_engine, owner_engine):
    """NIT 2: a starter zip filed with an assignment StudyBuddy read as writing rode in a doc brief with no instruction.
    Starter code is the strongest sign the work is code, so the brief becomes a project."""
    sid = _seed(owner_engine, app_engine, client)
    plain = _hw_pdf(("Homework 3. Due: November 12. Answer the questions in the handout and submit your work on "
                     "the course site. Show every step of each answer. ") * 3)
    _up(client, files=[("PHY 1021 hw3.pdf", plain), ("hw3.zip", KIT)])
    _file_rows(client, app_engine, sid, {"PHY 1021 hw3.pdf": "assignment", "hw3.zip": "starter"})
    [item] = _homework(app_engine, sid)
    assert item.brief["format"] == "project" and item.brief["starter"]


def test_a_held_starter_row_has_no_date(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    _up(client, files=[("hw3.zip", KIT)])
    row = _held(app_engine, sid)[0]
    page = client.get("/?tab=upload").text
    assert f"name=day-{row.id}" not in page


def test_a_stored_kit_holding_a_big_jar_still_opens():
    """Review of this change: the marker count also counted the entries of a jar stored inside the kit, so a JUnit
    jar (well over 500 entries) in an uncompressed kit refused the whole kit. The bound is the kit's own directory."""
    jar = io.BytesIO()
    with zipfile.ZipFile(jar, "w", zipfile.ZIP_STORED) as z:
        for i in range(600):
            z.writestr(f"org/junit/C{i}.class", b"\xca\xfe")
    kit = io.BytesIO()
    with zipfile.ZipFile(kit, "w", zipfile.ZIP_STORED) as z:
        z.writestr("Main.java", b"class Main {}\n")
        z.writestr("lib/junit.jar", jar.getvalue())
    files, notes = starter.read("kit.zip", kit.getvalue())
    assert [f["path"] for f in files] == ["Main.java"] and notes == ["lib/junit.jar: not a text file"]


def _many_entries() -> tuple[bytes, int, int]:
    """A stored zip of 600 empty entries, with the end record's position and the directory's offset and size."""
    import struct
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for i in range(600):
            z.writestr(f"f{i}.py", b"")
    data = out.getvalue()
    at = len(data) - 22
    size, offset = struct.unpack("<LL", data[at + 12:at + 20])
    return data, size, offset


def _refused_unparsed(data: bytes, monkeypatch) -> None:
    built = []
    real = zipfile.ZipFile
    monkeypatch.setattr(starter.zipfile, "ZipFile", lambda *a, **k: built.append(1) or real(*a, **k))
    assert starter.read("kit.zip", data) == ([], [f"kit.zip: more than {starter.MAX_MEMBERS} entries"])
    assert built == []


def test_an_end_record_that_spells_its_own_signature_is_still_counted(monkeypatch):
    """Review of this change, bypass A: count fields set to b"PK\\x05\\x06" made rfind land inside the record."""
    data, _, _ = _many_entries()
    at = len(data) - 22
    forged = data[:at + 8] + b"PK\x05\x06" + data[at + 12:]
    with zipfile.ZipFile(io.BytesIO(forged)) as z:
        assert len(z.infolist()) == 600, "zipfile still parses every entry"
    _refused_unparsed(forged, monkeypatch)


def test_a_zip64_end_record_is_counted_where_zipfile_reads(monkeypatch):
    """Review of this change, bypass B: a zip64 locator with a 32-bit size of 0 left the counted region empty."""
    import struct
    data, size, offset = _many_entries()
    at = len(data) - 22
    record = struct.pack("<4sQ2H2L4Q", b"PK\x06\x06", 44, 45, 45, 0, 0, 600, 600, size, offset)
    locator = struct.pack("<4sLQL", b"PK\x06\x07", 0, at, 1)
    end = data[at:at + 12] + struct.pack("<LL", 0, 0xFFFFFFFF) + data[at + 20:]
    forged = data[:at] + record + locator + end
    with zipfile.ZipFile(io.BytesIO(forged)) as z:
        assert len(z.infolist()) == 600, "zipfile still parses every entry"
    _refused_unparsed(forged, monkeypatch)
