"""Upload the generated documents to Google Drive as Docs.

A SEPARATE token from the calendar, deliberately. Adding a Drive scope to the
calendar grant would mean one token that can both write the calendar and touch
Drive, and re-consenting would put the working calendar sync at risk for the
sake of a new feature.

Two scopes, one list. `drive.file` is write access to files this tool
creates, and nothing else. `drive.readonly` exists for the recording inbox
(drive_inbox.py): a file the phone dropped into a folder is not a file this
tool made, so `drive.file` cannot see it. Read-only, not `drive`; nothing here
moves, renames or deletes what the user uploaded.

ONE list on purpose. Until 2026-09-05 uploads asked for `drive.file` alone
and the inbox asked for both, sharing this token file -- so whichever caller
happened to run the consent flow decided what the key could do, and a
write-only re-grant replaced the read-capable one within five minutes. Every
consent flow for the Drive token now asks for the same set.

Unlike the Drive MCP connector -- which can only change a file's title and
parent -- the API can replace a document's CONTENT. So a restyle updates the
existing Doc and the link Ari already has keeps working, instead of stranding
it and minting a new one.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

# Not `drive`, which would be write access to everything he owns. See the
# module docstring for why the inbox's read scope lives in the same list.
READONLY_SCOPE = "https://www.googleapis.com/auth/drive.readonly"
DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive.file", READONLY_SCOPE]
DOC_MIME = "application/vnd.google-apps.document"
FOLDER_MIME = "application/vnd.google-apps.folder"
# The top-level folder in the user's Drive. It was "Canvas Agent" until the
# project rename; the folder in Drive was renamed by hand to match, and
# ensure_folder() finds folders BY NAME, so the old constant would have built
# a second root beside it -- and the recording inbox under the wrong one.
ROOT_FOLDER = "StudyBuddy"
_DOC_ID = re.compile(r"/document/d/([A-Za-z0-9_-]+)")


def doc_id(url: str) -> str:
    """The file id inside a Docs URL, or "".

    Ids are read back out of the URLs already stored in note frontmatter
    rather than kept in a second file: two records of the same fact drift.
    """
    found = _DOC_ID.search(url or "")
    return found.group(1) if found else ""


def doc_url(file_id: str) -> str:
    return f"https://docs.google.com/document/d/{file_id}/edit"


def folder_url(folder_id: str) -> str:
    return f"https://drive.google.com/drive/folders/{folder_id}"


def drive_service(scopes: list[str] | None = None):
    """Authorised Drive client, running the consent flow on first use.

    `scopes` exists for the call sites that name INBOX_SCOPES; it is the same
    list as DRIVE_SCOPES, on purpose (module docstring). Every consent flow
    for this token file therefore asks for the same set.
    """
    from .calendar_sync import google_service
    return google_service(
        os.getenv("GOOGLE_CREDENTIALS_PATH", "./credentials.json"),
        # Its own token file: see the module docstring.
        os.getenv("GOOGLE_DRIVE_TOKEN_PATH", "./token-drive.json"),
        scopes=scopes or DRIVE_SCOPES, api="drive", version="v3")


class DriveNotEnabled(RuntimeError):
    """The Drive API is switched off in the Google Cloud project.

    Its own type because the fix is a console click nobody can guess from a
    stack trace, and because it is the FIRST thing a new grant hits: the
    consent screen succeeds, the token is written, and only the first upload
    reveals the API was never enabled.
    """


def _enable_url(exc: Exception) -> str:
    """The console URL from an accessNotConfigured error, or "".

    Read out of the message rather than assembled from a project id, because
    Google puts the exact link there and it changes with the API.
    """
    text = str(exc)
    if "accessNotConfigured" not in text and "has not been used in project" not in text:
        return ""
    found = re.search(r"https://console\.developers\.google\.com/apis/api/"
                      r"[^\s\"']+", text)
    return found.group(0) if found else "https://console.cloud.google.com/apis/library/drive.googleapis.com"


def _not_ours(exc: Exception) -> bool:
    """Whether a failure means "this app did not create that file".

    404 and 403 both present that way under `drive.file`: the file either does
    not exist as far as this client is concerned, or exists and is not
    reachable. Both are permanent, and both call for creating a new document.
    """
    status = getattr(getattr(exc, "resp", None), "status", None)
    return status in (403, 404)


def _app_cannot_write(exc: Exception) -> bool:
    """Whether Drive said, in words, that THIS APP may not write the file.

    Under `drive.file` a document the user opened with the app -- or one
    made by another client and later shared into reach -- answers a plain
    get as editable, because `canEdit` is the user's capability, not the
    app's. The update is still refused, every time, with this message. That
    is permanent, and a new document is the only way the note uploads again.
    On 2026-09-08 one quiz Doc had blocked the sweep's upload step twelve
    runs in a row this way.
    """
    body = getattr(exc, "content", b"") or b""
    text = body.decode("utf-8", "replace") if isinstance(body, bytes) else str(body)
    return _not_ours(exc) and "not granted the app" in text


def _still_ours(service, file_id: str) -> bool:
    """Whether Drive still shows `file_id` as a file this app can edit.

    Asked AFTER an update was refused, before minting a replacement. On
    2026-09-06 three updates went through -- the bodies were replaced -- and
    the reply came back as a refusal on a bad connection, so the fallback
    created three duplicates at the top of Ari's Drive. A file that answers
    and is editable was never foreign; the refusal was the network's.
    """
    try:
        got = service.files().get(fileId=file_id,
                                  fields="id,trashed,capabilities/canEdit").execute()
    except Exception as exc:                          # noqa: BLE001
        if _not_ours(exc):
            return False
        raise
    return bool((got.get("capabilities") or {}).get("canEdit")) and not got.get("trashed")


def upload_html(service, title: str, html: str, file_id: str = "") -> str:
    """Create or replace one Google Doc from HTML. Returns its file id.

    Passing a file_id REPLACES that document's body, so a regenerated note
    keeps the link Ari already has. Without one a new Doc is created.
    """
    from googleapiclient.http import MediaInMemoryUpload

    media = MediaInMemoryUpload(html.encode("utf-8"), mimetype="text/html",
                                resumable=False)
    if file_id:
        try:
            got = service.files().update(
                fileId=file_id, body={"name": title}, media_body=media,
                fields="id").execute()
            return got["id"]
        except Exception as exc:                      # noqa: BLE001
            # `drive.file` reaches only documents THIS app created. The Docs
            # made earlier through the MCP connector were created by a
            # different client, so updating them is refused -- correctly, and
            # permanently. Fall back to a new document rather than failing:
            # the alternative is a course whose notes can never be uploaded.
            if not _not_ours(exc):
                raise
            # A refusal is only a reason to create when the file really is
            # out of reach. If Drive still shows it as ours, the update may
            # well have landed; fail loudly rather than mint a duplicate.
            if not _app_cannot_write(exc) and _still_ours(service, file_id):
                raise
            print(f"    cannot replace {file_id} (not writable by this tool) "
                  "-- creating a new document")
    try:
        got = service.files().create(
            body={"name": title, "mimeType": DOC_MIME}, media_body=media,
            fields="id").execute()
    except Exception as exc:                          # noqa: BLE001
        url = _enable_url(exc)
        if not url:
            raise
        raise DriveNotEnabled(
            "The Drive API is not enabled for this OAuth client's Google "
            "Cloud project.\n"
            f"  Enable it here, then re-run:\n    {url}\n"
            "  It can take a minute to propagate.") from exc
    return got["id"]


def upload_file(service, title: str, path: Path, file_id: str = "") -> str:
    return upload_html(service, title, Path(path).read_text(), file_id)


def term_label(when) -> str:
    """`2026 Fall`. The academic term a date falls in.

    August through December is Fall, January through May is Spring, and the
    gap is Summer. Crude, and right for a US academic calendar -- a term
    boundary that mattered more than this would come from the registrar, not
    from a month number.
    """
    month = when.month
    season = "Fall" if month >= 8 else ("Spring" if month <= 5 else "Summer")
    return f"{when.year} {season}"


def _escape_query(value: str) -> str:
    """Drive query strings are single-quoted; an apostrophe ends one early."""
    return value.replace("\\", "\\\\").replace("'", "\\'")


def ensure_folder(service, name: str, parent: str = "root") -> str:
    """The id of `name` under `parent`, creating it only if absent.

    Find-then-create rather than create-blind: Drive happily holds two folders
    with the same name in the same place, and a second run would otherwise
    split a course's notes across two identical-looking folders.

    `drive.file` can only SEE folders this tool created, so a folder Ari made
    by hand with the same name is invisible here and a second one is created.
    That is a limitation of the narrow scope, and the narrow scope is worth it.
    """
    query = (f"name = '{_escape_query(name)}' and mimeType = '{FOLDER_MIME}' "
             f"and '{parent}' in parents and trashed = false")
    found = service.files().list(q=query, fields="files(id)",
                                 pageSize=2).execute().get("files", [])
    if found:
        return found[0]["id"]
    return service.files().create(
        body={"name": name, "mimeType": FOLDER_MIME, "parents": [parent]},
        fields="id").execute()["id"]


def root_folder(service) -> str:
    """The id of the top-level folder, WHEREVER the user has put it.

    Every other folder is found under a known parent. The root has no known
    parent: Ari moved "StudyBuddy" into a folder of his own on 2026-09-03, and a
    lookup pinned to My Drive built a second "StudyBuddy" beside the real tree
    and pointed the recording inbox at the empty one. So the root is found
    by name alone, and if there are two -- one moved, one built before this
    fix -- the older one is the real one, because it is the one with the
    course folders in it. Created under My Drive only when none exists.
    """
    # Owned by the user: the inbox's read-only scope can see folders shared
    # WITH him, and a friend's "StudyBuddy" must not become the root.
    query = (f"name = '{_escape_query(ROOT_FOLDER)}' and "
             f"mimeType = '{FOLDER_MIME}' and 'me' in owners "
             f"and trashed = false")
    found = service.files().list(q=query, fields="files(id,createdTime)",
                                 orderBy="createdTime", pageSize=10
                                 ).execute().get("files", [])
    if found:
        return found[0]["id"]
    return ensure_folder(service, ROOT_FOLDER, "root")


def folder_path(service, *names: str, parent: str = "root") -> str:
    """Walk or build a chain of folders, returning the last one's id.

    A chain starting at the root folder goes through root_folder(), so it
    follows the tree wherever the user has moved it.
    """
    for name in names:
        if name == ROOT_FOLDER and parent == "root":
            parent = root_folder(service)
        else:
            parent = ensure_folder(service, name, parent)
    return parent


def place(service, file_id: str, parent: str) -> None:
    """Move a file into a folder, wherever it was before.

    The first uploads landed in My Drive root because nothing set a parent.
    Moving them is add-the-new, remove-the-old in one call -- Drive treats
    parents as a set, so adding without removing leaves the file in both.
    """
    current = service.files().get(
        fileId=file_id, fields="parents").execute().get("parents", [])
    if current == [parent]:
        return
    service.files().update(
        fileId=file_id, addParents=parent,
        removeParents=",".join(current) if current else None,
        fields="id").execute()


def upload_binary(service, name: str, path: Path, mime: str,
                  parent: str = "root", file_id: str = "") -> str:
    """Upload a file as-is -- no conversion to a Google type.

    Resumable, because a lecture recording is tens of megabytes and a
    single-shot upload of that size fails on a bad connection with nothing to
    resume from.
    """
    from googleapiclient.http import MediaFileUpload

    media = MediaFileUpload(str(path), mimetype=mime, resumable=True)
    if file_id:
        try:
            # The name too, so a corrected handed-in filename renames the
            # file in Drive rather than leaving the dashboard's label and
            # the file's name disagreeing.
            return service.files().update(
                fileId=file_id, body={"name": name}, media_body=media,
                fields="id").execute()["id"]
        except Exception as exc:                      # noqa: BLE001
            # Same rule as upload_html: a file Ari deleted from Drive is
            # gone for good, and a registry still naming it must not stop
            # every later upload in the sweep. A refusal while Drive still
            # shows the file as ours is the network's; fail rather than
            # mint a duplicate.
            if not _not_ours(exc) or _still_ours(service, file_id):
                raise
            print(f"    cannot replace {file_id} (gone from Drive) "
                  "-- creating a new file")
    return service.files().create(
        body={"name": name, "parents": [parent]}, media_body=media,
        fields="id").execute()["id"]


def find_in(service, name: str, parent: str) -> str:
    """The id of a non-folder file called `name` in `parent`, or "".

    Lets a re-run replace what it uploaded before instead of stacking
    duplicates, without keeping a local record of every file id.
    """
    query = (f"name = '{_escape_query(name)}' and '{parent}' in parents "
             "and trashed = false")
    found = service.files().list(q=query, fields="files(id)",
                                 pageSize=2).execute().get("files", [])
    return found[0]["id"] if found else ""


# The subfolders every course gets, whether or not anything has landed in them
# yet. An empty Quizzes folder is information: it says the course is known and
# nothing has arrived, which is the normal state in week one.
# "Homework" added 2026-09-02 for uploaded drafts. Every current course
# gets the folder whether or not it has an assignment yet, on the same
# reasoning as the others: the place to put the first one exists before
# there is a first one.
COURSE_SUBFOLDERS = ("Lectures", "Quizzes", "Voice memos", "Homework")


def current_courses() -> list[tuple[str, object]]:
    """(code, extract) for every course running THIS term.

    The same rule the dashboard uses (`CurrentCourse.listed`), so the folders
    in Drive and the tabs on the board cannot disagree about what the student
    is taking.
    """
    from .calendar_sync import CurrentCourse
    from .extract.syllabus import EXTRACT_DIR, load_extract

    out = []
    for path in sorted(EXTRACT_DIR.glob("*.json")):
        extract = load_extract(path.stem)
        if extract is not None and CurrentCourse.listed(extract, path.stem):
            out.append((path.stem, extract))
    return out


def ensure_course_tree(service, code: str, extract, term: str) -> str:
    """Build (or find) the whole folder set for one course. Returns its id.

    Called for EVERY current course, not only those with material. A course
    added to Canvas gets its folders on the next sweep, so the place to put
    its first lecture already exists before there is a first lecture.
    """
    from studybuddy.dashboard import display_name
    name = display_name(getattr(extract, "course_name", "") or "", code)
    course = folder_path(service, ROOT_FOLDER, term, name)
    for sub in COURSE_SUBFOLDERS:
        ensure_folder(service, sub, course)
    return course
