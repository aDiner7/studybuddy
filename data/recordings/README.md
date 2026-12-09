Drop lecture recordings here -- or record on your phone and let iCloud do it.

FROM YOUR PHONE (no copying by hand)
  1. Record in Voice Memos (or any recorder).
  2. Share -> Save to Files -> iCloud Drive -> Lectures.
  3. Done. The morning job copies it across and transcribes it.

The watched iCloud folder is:
  ~/Library/Mobile Documents/com~apple~CloudDocs/Lectures

Files are COPIED out of iCloud rather than read in place, because iCloud can
evict a file's content mid-transcription. A recording iCloud has not downloaded
yet is requested and picked up on the next run, never transcribed as an empty
stub.

ON THIS MAC
  Drop any m4a, mp3, wav, aiff, caf, mp4 or mov straight into this folder.

NAMING (optional)
  A leading timestamp wins: `2026-09-02T1630-phy.m4a`.
  Otherwise the start is (end) minus (duration), because a recorder writes the
  file out when you STOP. The end is the creation_time tag inside the file
  when the recorder wrote one; without a tag it is the file's mtime. Voice
  Memos' Share re-exports the audio and stamps the SHARE time, so a memo
  shared days after class is NOT rescued by the tag -- rename it. The tag is taken as
  the STOP time (what Voice Memos writes); a recorder that stamps the start
  files the lecture early by its own length -- rename to override.
  That is what places the recording in the right class, so if a lecture is ever
  filed under the wrong course, rename it with a timestamp and delete the entry
  from data/cache/transcribed.json to reprocess it.

Transcription is local: whisper.cpp runs on this machine, and no speech
service ever receives the audio. The recording does leave the machine in one
way -- after transcription, `scripts/upload_note_docs.py` copies it, with its
transcript, into YOUR OWN Google Drive under Coast / <course> / Voice memos
(decisions/2026-09-02-google-drive-is-the-recording-inbox.md). Nobody else's
Drive, no third-party service; but it is a copy of other people's voices in
your account, so share those folders with care. `data/recordings/*` is
gitignored for the same reason.
