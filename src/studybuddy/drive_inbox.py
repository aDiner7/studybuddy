"""Pull phone recordings out of a Google Drive folder, from any phone.

The iCloud inboxes in transcribe.py are zero-tap but Apple-only. This one is
the platform-neutral route: the phone gets a file into
"StudyBuddy / Voice recordings" by whatever means it has -- the Files sheet
on iOS, a recorder app's auto-upload on Android, the Drive app's Upload button
on either -- and this module fetches what is new. The file's Drive
modifiedTime becomes the local mtime, because that is what started_at()
subtracts the duration from to place the recording in a class.

Scope: `drive.file` cannot SEE a file the user dropped in with another app,
even inside a folder this tool created -- that scope covers files this app
made or the user opened through Google's picker, nothing else. Reading the
inbox therefore needs `drive.readonly` on top. Read-only, not `drive`: this
module never moves, renames or deletes what the user uploaded. The original
stays in the inbox untouched; upload_note_docs.py copies the audio into the
course's "Voice memos" folder after transcription, as it always has.
Decision: decisions/2026-09-02-google-drive-is-the-recording-inbox.md, and
decisions/2026-09-05-one-drive-scope-set.md for why the read scope is in
DRIVE_SCOPES itself rather than added here.
"""
from __future__ import annotations

import io
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from .drive import (
    DRIVE_SCOPES, FOLDER_MIME, READONLY_SCOPE, ROOT_FOLDER, folder_path,
)
from .transcribe import RECORDINGS_DIR, is_audio

# The same list as uploads use, on purpose: see drive.py. The name is kept
# for the callers that read as "the inbox needs this much".
INBOX_SCOPES = DRIVE_SCOPES
INBOX_FOLDER = "Voice recordings"
PULLED_FILE = RECORDINGS_DIR.parent / "cache" / "drive-inbox.json"


def token_has_readonly(token_path: Path) -> bool:
    """Whether the stored grant can read the inbox at all.

    Credentials built from a token do not check scopes; the first API call
    fails with a 403 instead. Checking here turns that into a one-line hint
    before any network call.
    """
    try:
        scopes = json.loads(token_path.read_text()).get("scopes") or []
    except (OSError, ValueError, AttributeError):
        return False
    return READONLY_SCOPE in scopes


def inbox_folder(service) -> str:
    """The inbox's id, created if absent."""
    return folder_path(service, ROOT_FOLDER, INBOX_FOLDER)


def list_inbox(service, folder_id: str) -> list[dict]:
    """Every audio file in the inbox: id, name, modifiedTime, size."""
    query = (f"'{folder_id}' in parents and trashed = false "
             f"and mimeType != '{FOLDER_MIME}'")
    files: list[dict] = []
    token = None
    while True:
        page = service.files().list(
            q=query, fields="nextPageToken,files(id,name,modifiedTime,size)",
            pageSize=100, pageToken=token).execute()
        files.extend(f for f in page.get("files", []) if is_audio(Path(f["name"])))
        token = page.get("nextPageToken")
        if not token:
            return files


def load_pulled(path: Path = PULLED_FILE) -> set[str]:
    try:
        return set(json.loads(path.read_text())["pulled"])
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def save_pulled(pulled: set[str], path: Path = PULLED_FILE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"pulled": sorted(pulled)}, indent=2))


def _end_time(entry: dict) -> float:
    """Drive's modifiedTime as a POSIX timestamp. For an upload made right
    after tapping Stop it is within a minute of the recording's end."""
    stamp = entry["modifiedTime"].replace("Z", "+00:00")
    return datetime.fromisoformat(stamp).astimezone(timezone.utc).timestamp()


def download(service, entry: dict, target: Path) -> None:
    """Fetch one file to `target`, stamping its mtime with the Drive time."""
    from googleapiclient.http import MediaIoBaseDownload

    request = service.files().get_media(fileId=entry["id"])
    with io.FileIO(str(target), "wb") as handle:
        done = False
        downloader = MediaIoBaseDownload(handle, request)
        while not done:
            _, done = downloader.next_chunk()
    end = _end_time(entry)
    os.utime(target, (end, end))


def pull_inbox(service, recordings_dir: Path = RECORDINGS_DIR,
               pulled_file: Path = PULLED_FILE) -> list[Path]:
    """Download every inbox file not pulled before. Returns the new paths.

    Tracked by Drive file id rather than name: two phones can both produce
    "New Recording 3.m4a", and a re-upload of a fixed file should be fetched
    again. A name clash on disk gets the id's first characters appended.
    """
    pulled = load_pulled(pulled_file)
    fetched: list[Path] = []
    folder = inbox_folder(service)
    for entry in list_inbox(service, folder):
        if entry["id"] in pulled:
            continue
        # A Drive name may contain `/`; only its last segment is a filename.
        target = recordings_dir / Path(entry["name"]).name
        if target.exists():
            target = recordings_dir / f"{target.stem}-{entry['id'][:6]}{target.suffix}"
        download(service, entry, target)
        pulled.add(entry["id"])
        fetched.append(target)
        print(f"  pulled {target.name} from Drive inbox")
    if fetched:
        save_pulled(pulled, pulled_file)
    return fetched
