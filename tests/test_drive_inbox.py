"""The Google Drive recording inbox, without touching Google."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from studybuddy.drive import DRIVE_SCOPES
from studybuddy.drive_inbox import (
    INBOX_SCOPES, READONLY_SCOPE, list_inbox, pull_inbox, token_has_readonly,
)


class _Exec:
    def __init__(self, value): self.value = value
    def execute(self): return self.value


class _Files:
    def __init__(self, svc): self.svc = svc
    def list(self, **kw):
        self.svc.log.append(("list", kw))
        if "mimeType = 'application/vnd.google-apps.folder'" in kw["q"]:
            return _Exec({"files": [{"id": "F"}]})       # folders already exist
        return _Exec({"files": self.svc.entries})
    def get_media(self, fileId): return ("media", fileId)


class _Service:
    def __init__(self, entries): self.entries, self.log = entries, []
    def files(self): return _Files(self)


def _fake_download(monkeypatch):
    """Stand in for the Drive download: write the id as the file's content."""
    import studybuddy.drive_inbox as mod

    def download(service, entry, target):
        target.write_text(entry["id"])
        end = mod._end_time(entry)
        os.utime(target, (end, end))
    monkeypatch.setattr(mod, "download", download)


def test_the_inbox_scope_is_read_only_never_full_drive():
    """`drive.file` cannot see a file another app dropped into a folder this
    tool made. Reading the inbox needs `drive.readonly` -- read, not `drive`,
    because nothing here moves or deletes what the user uploaded."""
    assert READONLY_SCOPE in INBOX_SCOPES
    assert "https://www.googleapis.com/auth/drive" not in INBOX_SCOPES


def test_a_token_without_the_read_scope_is_detected_before_any_call(tmp_path):
    token = tmp_path / "t.json"
    # The write-only key a pre-2026-09-05 consent flow produced.
    token.write_text(json.dumps({"scopes": ["https://www.googleapis.com/auth/drive.file"]}))
    assert not token_has_readonly(token)
    token.write_text(json.dumps({"scopes": INBOX_SCOPES}))
    assert token_has_readonly(token)
    assert not token_has_readonly(tmp_path / "missing.json")


def test_only_audio_files_come_back_from_the_listing():
    svc = _Service([{"id": "1", "name": "lecture.m4a", "modifiedTime": "2026-09-02T20:00:00Z"},
                    {"id": "2", "name": "notes.pdf", "modifiedTime": "2026-09-02T20:00:00Z"}])
    got = list_inbox(svc, "F")
    assert [f["name"] for f in got] == ["lecture.m4a"]


def test_new_files_are_pulled_once_and_stamped_with_their_drive_time(tmp_path, monkeypatch):
    _fake_download(monkeypatch)
    svc = _Service([{"id": "abc123", "name": "New Recording 3.m4a",
                     "modifiedTime": "2026-09-02T20:00:00Z"}])
    pulled_file = tmp_path / "pulled.json"
    first = pull_inbox(svc, tmp_path, pulled_file)
    assert [p.name for p in first] == ["New Recording 3.m4a"]
    # 20:00 UTC as a POSIX stamp, so started_at() can subtract the duration.
    expected = datetime(2026, 9, 2, 20, tzinfo=timezone.utc).timestamp()
    assert int(first[0].stat().st_mtime) == int(expected)
    assert pull_inbox(svc, tmp_path, pulled_file) == []


def test_two_phones_with_the_same_filename_do_not_overwrite_each_other(tmp_path, monkeypatch):
    _fake_download(monkeypatch)
    svc = _Service([{"id": "aaaaaa1", "name": "rec.m4a", "modifiedTime": "2026-09-02T20:00:00Z"},
                    {"id": "bbbbbb2", "name": "rec.m4a", "modifiedTime": "2026-09-02T21:00:00Z"}])
    got = pull_inbox(svc, tmp_path, tmp_path / "pulled.json")
    assert sorted(p.name for p in got) == ["rec-bbbbbb.m4a", "rec.m4a"]
    assert Path(tmp_path / "rec.m4a").read_text() == "aaaaaa1"


def test_the_inbox_lives_under_the_studybuddy_root_folder():
    # The Drive root was renamed from "Canvas Agent" to "StudyBuddy" with the
    # project. Folders are found by name, so the constant has to match or the
    # next run builds a second root and polls an inbox nobody uploads to.
    from studybuddy.drive import ROOT_FOLDER
    from studybuddy.drive_inbox import INBOX_FOLDER
    assert (ROOT_FOLDER, INBOX_FOLDER) == ("StudyBuddy", "Voice recordings")


def test_there_is_exactly_one_drive_scope_set():
    """2026-09-05: two scope sets existed, uploads (write) and inbox (write +
    read), sharing one token file. Whichever caller ran the consent flow
    decided what the key could do, and a write-only re-grant at 11:22
    replaced the read-capable grant made at 11:17. One list, so no consent
    flow for the Drive token can produce a key the inbox cannot use."""
    assert INBOX_SCOPES == DRIVE_SCOPES
    assert INBOX_SCOPES is DRIVE_SCOPES


def test_a_drive_name_with_a_path_in_it_lands_inside_the_recordings_folder(tmp_path, monkeypatch):
    """Drive allows `/` in a file name, so a name is not a path (security
    review 2026-09-11). Only the last segment is used."""
    _fake_download(monkeypatch)
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    outside = str(tmp_path / "abs.m4a")
    svc = _Service([{"id": "aaaaaa1", "name": "../rel.m4a", "modifiedTime": "2026-09-02T20:00:00Z"},
                    {"id": "bbbbbb2", "name": outside, "modifiedTime": "2026-09-02T21:00:00Z"},
                    {"id": "cccccc3", "name": "phone/sub/deep.m4a", "modifiedTime": "2026-09-02T22:00:00Z"}])
    got = pull_inbox(svc, inbox, tmp_path / "pulled.json")
    assert sorted(p.name for p in got) == ["abs.m4a", "deep.m4a", "rel.m4a"]
    assert all(p.parent == inbox for p in got)
    assert not (tmp_path / "rel.m4a").exists() and not (tmp_path / "abs.m4a").exists()
