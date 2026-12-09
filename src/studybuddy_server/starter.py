"""Starter code (00-inbox/2026-11-03-code-project-homework-spec.md, slice 3): the files an instructor hands out with
a code assignment, linked from its Canvas page or uploaded beside its PDF, read as text into the brief so the
student's agent fills them in and runs the tests among them. A zip is opened in memory under fixed limits; nothing in
it is run, and a file is kept whole or left out, never cut, since half a source file is not code.
"""
from __future__ import annotations

import io
import json
import struct
import zipfile

from studybuddy.homework import SOURCE_EXTENSIONS, is_test_file
from studybuddy_server import documents

BUILD_NAMES = {"makefile", "cmakelists.txt", "pom.xml", "build.gradle", "requirements.txt", "package.json"}
MAX_ZIP_BYTES = 5_000_000          # the zip as downloaded or uploaded
MAX_MEMBERS = 500                  # entries looked at in one zip
MAX_UNZIPPED = 2_000_000           # bytes read out of one zip, whatever its headers claim
STARTER_CAP = 60_000               # characters of starter code in one brief: whole files, in order, until full
STARTER_FILES = 60
_SKIP = ("__MACOSX/", ".DS_Store", "Thumbs.db")
MAX_NOTES = 20                     # notes one zip may add; the rest are counted in one line (Codex, pass 3)
MARK = "studybuddy_starter"             # how an upload row's text says it is starter code, not a document's words


def is_code_upload(name: str) -> bool:
    """A file read as starter code, not as a document's words: a zip, a source file or a build file. A .txt or .md
    stays a transcript or a reading, uploaded or linked from Canvas (train 31 review: a linked instructions.md became
    starter the agent was told to hand back). Inside a zip, text files are kept beside the code."""
    low = (name or "").lower().rsplit("/", 1)[-1]
    return low.endswith(".zip") or low in BUILD_NAMES or ("." in low and low.rsplit(".", 1)[-1] in SOURCE_EXTENSIONS)


def _entries(data: bytes) -> int:
    """How many entries zipfile would parse from this zip, counted no further than MAX_MEMBERS + 1. The directory
    is found by zipfile's own end-record reader (zip64 included) and its own start (the record's position less the
    directory's size), so a hand-made end record or a zip64 locator cannot point the count elsewhere (review of
    this change); it is then walked record by record the way zipfile reads it, 46 bytes and three lengths each, so
    the marker in a name or comment is not an entry (train 32 review). `_EndRecData` is private to zipfile; the
    server's Python is pinned at 3.12 (Dockerfile). A zip with no end record never gets as far as its entries."""
    try:
        end = zipfile._EndRecData(io.BytesIO(data))
        size, start = end[zipfile._ECD_SIZE], end[zipfile._ECD_LOCATION] - end[zipfile._ECD_SIZE]
    except Exception:                        # noqa: BLE001 - not a zip: ZipFile refuses it before any entry
        return 0
    directory = data[max(start, 0):start + size]   # zipfile reads what is there and stops where it runs out
    count = at = 0
    while at < size and count <= MAX_MEMBERS:
        head = directory[at:at + 46]
        if len(head) < 46 or head[:4] != b"PK\x01\x02":
            break                            # zipfile raises here: nothing past it is parsed
        count += 1
        at += 46 + sum(struct.unpack("<HHH", head[28:34]))
    return count


def text(data: bytes) -> str | None:
    """UTF-8 text with no NUL, else None: a binary or another encoding is left out, not guessed at."""
    try:
        body = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    return None if "\x00" in body else body


def _short(name: str) -> str:
    return name if len(name) <= 80 else name[:77] + "..."


def read(name: str, data: bytes) -> tuple[list[dict], list[str]]:
    """([{path, content, test}], notes) for one handed-out file. A zip gives its text members under their own paths;
    anything left out is named in a note with the reason, at most MAX_NOTES of them, each name shortened, since the
    notes ride in the brief and a zip's names are whatever its maker typed."""
    notes: list[str] = []
    over = 0

    def leave(member: str, why: str) -> None:
        nonlocal over
        if len(notes) < MAX_NOTES:
            notes.append(f"{_short(member)}: {why}")
        else:
            over += 1
    label = _short(name)                 # the name as said in a note; `name` itself is the one read
    if not name.lower().endswith(".zip"):
        body = text(data)
        if body is None:
            return [], [f"{label}: not a text file"]
        try:
            path = documents.project_path(name.rsplit("/", 1)[-1])
        except ValueError:
            return [], [f"{label}: a file name the project cannot use"]
        return [{"path": path, "content": body, "test": is_test_file(path)}], notes
    if len(data) > MAX_ZIP_BYTES:
        return [], [f"{label}: over {MAX_ZIP_BYTES // 1_000_000} MB"]
    # Checked before zipfile builds a ZipInfo per entry, so a zip of 100,000 empty entries is refused unparsed
    # (train 31 review); the kit's own directory only, never a jar stored inside the kit (review of this change).
    if _entries(data) > MAX_MEMBERS:
        return [], [f"{label}: more than {MAX_MEMBERS} entries"]
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        infos = z.infolist()
    except Exception:                        # noqa: BLE001 - BadZipFile, or a newer version (NotImplementedError)
        return [], [f"{label}: not a zip that opens"]
    if len(infos) > MAX_MEMBERS:
        return [], [f"{label}: more than {MAX_MEMBERS} entries"]
    files: list[dict] = []
    room = MAX_UNZIPPED
    with z:
        for info in infos:
            member = info.filename
            if info.is_dir() or member.startswith(_SKIP) or member.rsplit("/", 1)[-1] in _SKIP:
                continue
            if info.flag_bits & 0x1:
                leave(member, "encrypted")
                continue
            if member.lower().endswith(".zip"):
                leave(member, "a zip inside the zip is not opened")
                continue
            # zipfile decompresses deflate in bounded steps and cuts every member at its declared size; LZMA and
            # bzip2 it decompresses with no bound on what they allocate (Codex P1, 2026-11-03), so they stay shut.
            if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                leave(member, "compressed in a way StudyBuddy does not open")
                continue
            # Deflate never needs much more input than output (stored blocks add 5 bytes in 64 KB); a member whose
            # input far outruns it is empty blocks for zlib to chew on, so CPU stays bounded by what is unpacked.
            if info.compress_size > info.file_size + info.file_size // 64 + 1024:
                leave(member, "compressed oddly (far more bytes in than out)")
                continue
            try:
                path = documents.project_path(member)
            except ValueError:
                leave(member, "a path the project cannot use")
                continue
            if info.file_size > room:
                leave(member, f"over what one zip may unpack ({MAX_UNZIPPED // 1_000_000} MB)")
                continue
            try:
                with z.open(info) as fh:
                    raw = fh.read(room + 1)       # the header's size is a claim: read no more than is left
            except Exception:                     # noqa: BLE001 - a bad CRC, a corrupt stream (zlib.error): one note
                leave(member, "could not be read")
                continue
            if len(raw) > room:
                leave(member, f"over what one zip may unpack ({MAX_UNZIPPED // 1_000_000} MB)")
                continue
            room -= len(raw)
            body = text(raw)
            if body is None:
                leave(member, "not a text file")
                continue
            files.append({"path": path, "content": body, "test": is_test_file(path.rsplit("/", 1)[-1])})
    if over:
        notes.append(f"and {over} more left out of {label}")
    return files, notes


def room(files: list[dict]) -> int:
    """Characters of starter code one brief can still take; 0 once it holds STARTER_FILES."""
    return 0 if len(files) >= STARTER_FILES else max(0, STARTER_CAP - sum(len(f["content"]) for f in files))


def fit(files: list[dict], notes: list[str], where: str = "in the original") -> list[dict]:
    """The files that fit one brief: whole files in order until STARTER_CAP or STARTER_FILES, and no path twice (as
    documents.check_project compares them). What is left out goes in `notes`, so the brief says so."""
    kept: list[dict] = []
    seen: set[str] = set()
    room = STARTER_CAP
    said = over = 0                       # MAX_NOTES named, the rest counted (Codex, pass 4)
    for f in files:
        why = ("the same path twice; the first is kept" if f["path"].lower() in seen else
               f"left out at the brief's starter cap; it is {where}"
               if len(kept) >= STARTER_FILES or len(f["content"]) > room else "")
        if why and said < MAX_NOTES:
            notes.append(f"{_short(f['path'])}: {why}")
            said += 1
        elif why:
            over += 1
        if why:
            continue
        kept.append(f)
        seen.add(f["path"].lower())
        room -= len(f["content"])
    if over:
        notes.append(f"and {over} more starter files left out; they are {where}")
    return kept


def bound(notes: list[str]) -> list[str]:
    """A brief's notes kept short whatever was added to them: 2 x MAX_NOTES named, the rest counted in one line."""
    keep = 2 * MAX_NOTES
    return notes if len(notes) <= keep else notes[:keep - 1] + [f"and {len(notes) - keep + 1} more notes"]


def as_upload_text(files: list[dict], notes: list[str]) -> str:
    """How a held upload of starter code keeps its files until it is filed with its assignment."""
    return json.dumps({MARK: True, "files": files, "notes": notes}, ensure_ascii=False)


def from_upload_text(body: str | None) -> tuple[list[dict], list[str]] | None:
    """The files and notes of a held starter upload, checked again (each path, whole text files, the caps), or None
    when the text is not one. Only a row StudyBuddy itself held as starter code is read this way (upload.file checks
    the row's kind first), so a document that copies this shape is still a document (Codex, 2026-11-03)."""
    try:
        held = json.loads(body or "")
        if not isinstance(held, dict) or held.get(MARK) is not True:
            return None
        notes = [str(n) for n in held.get("notes") or []]
        files = []
        for f in held.get("files") or []:
            if not (isinstance(f, dict) and isinstance(f.get("content"), str) and "\x00" not in f["content"]):
                return None
            files.append({"path": documents.project_path(f.get("path")), "content": f["content"],
                          "test": is_test_file(str(f["path"]).rsplit("/", 1)[-1])})
    except (ValueError, TypeError, AttributeError):
        return None
    return fit(files, notes), notes
