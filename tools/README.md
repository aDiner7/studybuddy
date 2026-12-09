# Record Lecture shortcut

`record-lecture.shortcut.plist` is the SOURCE of the iOS shortcut that records
a lecture and saves it with no share-sheet tap.

**Where a fixed destination actually saves (found 2026-09-02):** "Save
File" with a fixed path resolves it INSIDE iCloud Drive/Shortcuts -- the Shortcuts
app's own iCloud container -- so `/Lectures/` means
`~/Library/Mobile Documents/iCloud~is~workflow~my~workflows/Documents/Lectures`
on the Mac, not iCloud Drive/Lectures. `transcribe.py` watches that folder as
`SHORTCUTS_INBOX`, and the recording launchd agent has it in `WatchPaths`. It
only syncs while Settings > iCloud > Shortcuts is on for BOTH the phone and
the Mac; with it off, the file stays on the phone and nothing arrives.

Two actions only. Every extra action is another identifier that can be wrong,
and none of this can be run from a Mac shell to find out:

    is.workflow.actions.recordaudio           WFRecordingStart = Immediately, UUID
    is.workflow.actions.documentpicker.save   WFAskWhereToSave = true,
                                              WFInput -> that UUID's output

The `WFInput` link is NOT optional. Without it the imported shortcut shows a
bare "Save" step with nothing to save, runs it silently, and no save sheet
ever appears -- found on the phone 2026-09-02 after two dead test recordings.

**Default since 2026-09-02: it asks where to save.** After Stop, the Files
sheet opens; pick Google Drive > Canvas Agent > Voice recordings once and it
is remembered -- one tap per lecture. That folder is the Drive inbox
(`src/studybuddy/drive_inbox.py`), the route every phone uses, so Ari runs the same
path a customer does. The earlier fixed `/Lectures/` destination saved into
the Shortcuts iCloud container instead (see below); it still works as a
zero-tap route if iCloud > Shortcuts sync is on for both devices, and the Mac
still watches that folder, but it is no longer the shipped default.

The start time is deliberately NOT written into the filename. Doing that needs
a Current Date -> Format Date -> Set Name chain whose magic-variable token
syntax cannot be verified here, and `started_at()` already derives the start
correctly as the embedded end time (or mtime) minus duration.
The naming route is an optimisation, not a requirement.

## Rebuilding it

The signer needs a BINARY plist with a `.shortcut` extension. Both matter --
an XML plist is rejected as "not in the correct format", and so is a binary
one named `.plist`:

    plutil -convert binary1 -o /tmp/rl.shortcut record-lecture.shortcut.plist
    shortcuts sign -m anyone -i /tmp/rl.shortcut -o "Record Lecture.shortcut"

The `Unrecognized attribute string flag` lines the signer prints are noise; it
still writes the file.

## Identifier provenance

Taken from the Cherri compiler's action definitions, not from memory. It also
settled a contradiction: `WFDateFormatStyle` is the style ("Custom") and
`WFDateFormat` is the format string -- one widely-copied reference has these
the other way round.

## Not from the dashboard

Tried 2026-09-02 and removed the same evening: a dashboard button linking to
`shortcuts://run-shortcut?name=Record%20Lecture`. The dashboard is a claude.ai
Artifact, and its frame (`sandbox="allow-scripts allow-same-origin
allow-forms"`) swallows every form of a non-web URL -- plain link, `_blank`,
`window.open`, `location.href`, `top.location`; all six probed on the phone,
none opened Shortcuts. Only https links leave the frame. An https hop page
would work but needs public hosting; not worth it when the phone already has a
one-press route.

Run it from the phone instead: Settings > Action Button > Shortcut > Record
Lecture, or long-press it in Shortcuts and Add to Home Screen. The Mac cannot
run it at all -- Record Audio is an iPhone/iPad-only action.

`Record Lecture.shortcut` here is the signed build (2026-09-02); AirDrop or
iCloud it to the phone and open it once to install.

## Recording from any phone: the Google Drive inbox

StudyBuddy also pulls recordings from **Canvas Agent / Voice recordings** in Google
Drive (`src/studybuddy/drive_inbox.py`), so a phone without iCloud works too.
One-time grant on the Mac: `PYTHONPATH=src .venv/bin/python
scripts/drive_inbox.py --authorise`, then `scripts/install-drive-inbox-launchd.sh`
to poll every ten minutes.

- **iPhone**: the Record Lecture shortcut as shipped. After Stop, the Files
  sheet opens; pick Google Drive > Canvas Agent > Voice recordings once and
  it is remembered. One tap per lecture.
- **Android**: any recorder with auto-upload to Drive (Easy Voice Recorder,
  Smart Recorder) pointed at that folder; or record with anything and Share
  to Drive after class.
- Recording start is the end time minus the length. The end is the file's
  embedded `creation_time` tag when the recorder wrote one, so a late
  upload is still placed correctly; otherwise it is the upload time, so
  upload right after Stop. The tag is assumed to be the STOP time, which
  is what Voice Memos writes (checked on real files). A recorder that
  stamps the start instead files the lecture one lecture-length early;
  name the file `2026-09-02T1630-anything.m4a` to override either rule.

## Record Lecture (Transcribed) — the phone does the transcription

`record-lecture-transcribed.shortcut.plist` is the SOURCE of the variant that
saves TEXT instead of audio. Three actions:

    is.workflow.actions.recordaudio                UUID R
    com.apple.ActionKit.TranscribeAudioAction      audioFile -> R's output, UUID T
    is.workflow.actions.documentpicker.save        WFInput  -> T's output

The audio never leaves the phone: what reaches the Drive inbox is a `.txt`.
No helper, no whisper install, no token, no transcription bill.

**Identifier provenance (2026-09-15), and it is better than the audio
shortcut's.** These were not taken from a third-party compiler. They came off
this Mac, which runs macOS 26.6.2:

- `ActionKit.framework/.../Metadata.appintents/extract.actionsdata` declares
  the action: `fullyQualifiedTypeName` `ActionKit.TranscribeAudioAction`,
  `identifier` `TranscribeAudioAction`, title "Transcribe Audio", one
  parameter named **`audioFile`** accepting `public.audio`, result value name
  "Transcribed Audio", and `requiredCapabilities: []`.
- The `com.apple.ActionKit.` prefix is the App Intent convention, read from
  Apple's own shipped shortcut `WorkflowKit.framework/Resources/Gallery.bundle/
  Contents/Resources/SummarizePDF.wflow`, which serialises an App Intent
  action as `<provider bundle id>.<intent identifier>`
  (`com.apple.WritingTools.WritingToolsAppIntentsExtension.SummarizeTextIntent`).
  ActionKit's `CFBundleIdentifier` is `com.apple.ActionKit`.
- That same file is the template for how an App Intent action's parameters are
  written: keyed by the intent's own parameter name, not `WFInput`. A file
  parameter takes `WFTextTokenAttachment` with a direct `ActionOutput` value,
  as the audio shortcut's save step already does.

`OutputName` is a display label; Shortcuts resolves by `OutputUUID`. Both
links are present, which is the thing that produced two dead test recordings
on 2026-09-02.

**Not gated on Apple Intelligence.** `requiredCapabilities` is empty, and the
action's `availabilityAnnotations` say iOS 17.0 / macOS 14.0 — so it is much
older than iOS 26. What iOS 26 changed is the engine underneath: Apple's
`SpeechAnalyzer`/`SpeechTranscriber` is offline-first with no audio duration
limit, where `SFSpeechRecognizer` leaned on the network and capped on-device
recognition. Apple's iOS 26 release notes list "Transcribe Audio" under
updated actions with "performance has been improved". So the action will
appear on an older iPhone; whether it survives an hour-long lecture there is
untested and should be assumed no.

**Deliberately three actions.** No Set Name, no date chain. Those identifiers
cannot be verified from this machine — the legacy `is.workflow.actions.*`
definitions live in the dyld shared cache, not on disk — and every extra
action is another thing that can be silently wrong. Two of these three are
already proven by the audio shortcut; only the middle one is new.

**Consequence for placement.** A `.txt` carries no duration and no embedded
`creation_time`, so `started_at()`'s "end minus duration" rule has nothing to
work with. The file's arrival is within seconds of Stop, so treating its
modified time as the END of the lecture and matching the block that just
finished is the cheap answer. Decide before the server-side ingest is written.

## Rebuilding the transcribed variant

    plutil -convert binary1 -o /tmp/rlt.shortcut tools/record-lecture-transcribed.shortcut.plist
    shortcuts sign -m anyone -i /tmp/rlt.shortcut -o "tools/Record Lecture (Transcribed).shortcut"

`Record Lecture (Transcribed).shortcut` here is the signed build (2026-09-15).

## Transcribe to StudyBuddy — record in Voice Memos, transcribe from the share sheet

Added 2026-09-16 because Shortcuts' own Record Audio is reported to cut off
when the screen locks (Apple Community threads), and Auto-Lock falls well
inside a 75-minute lecture. Voice Memos keeps recording locked.

**Recording needs no shortcut.** Settings > Action Button > Voice Memo, or
the Voice Memos control in Control Center (the app declares
`RCControlCenterToggleRecording`). Press to start, lock the phone, press to
stop.

**`transcribe-to-studybuddy.shortcut.plist`** is a share-sheet shortcut
(`WFWorkflowTypes = ActionExtension`, accepts `WFAVAssetContentItem` and
`WFGenericFileContentItem`, the class names Apple's own gallery shortcuts
use). After class, in Voice Memos: the memo > Share > Transcribe to StudyBuddy >
pick `Google Drive > StudyBuddy > Voice recordings`. Two actions:

    com.apple.ActionKit.TranscribeAudioAction   audioFile -> Shortcut Input (ExtensionInput)
    is.workflow.actions.documentpicker.save     WFInput  -> the transcript

`ExtensionInput` serialisation is copied from Apple's `SummarizePDF.wflow`.

**Tried and dropped: a one-press toggle shortcut.** Voice Memos declares
`ToggleRecording` (and `CreateRecording`, `StopRecording`) as App Intents,
but a shortcut calling `com.apple.VoiceMemos.ToggleRecording` is refused by
`shortcuts sign` with "contains unsupported features", with and without an
`AppIntentDescriptor` block. Not pursued: the built-in Action Button and
Control Center options do the same job. `CreateRecording` also declares no
result, so it could not have fed the transcribe step anyway.

**Placement gets worse, not better.** The `.txt` now arrives whenever the
student gets round to sharing, not seconds after Stop, so "arrival = end of
lecture" no longer holds. The memo itself carries its recording date; the
transcript does not. This has to be settled before the server ingest.

**2026-09-16, two fixes from the phone test.**

- Google Drive showed greyed out in the save sheet when the input was the bare
  transcript. A `Set Name` step (`is.workflow.actions.setitemname`, `WFName`
  = `Lecture transcript.txt`, identifier from Cherri's `actions/basic.cherri`)
  now sits between Transcribe and Save, so Save receives a named text file.
  Every file gets the same name; Files numbers the duplicates.
- Transcribing a 10-second memo from the share sheet stalled indefinitely.
  The suspected cause is the share-extension memory ceiling, not proven. The
  shortcut now carries `WFWorkflowNoInputBehavior` =
  `WFWorkflowNoInputBehaviorAskForInput` / `WFGenericFileContentItem` (keys
  from Cherri's `parser.go`), so tapping it in the Shortcuts app opens a file
  picker and the transcription runs in the app process. Voice Memos are not in
  Files, so the memo is first shared to Save to Files.

## Send to StudyBuddy: post a copied transcript (2026-09-29)

`send-to-studybuddy.shortcut.plist` is the source. The signed file is served from
`src/studybuddy_server/static/send-to-studybuddy.shortcut` at `/helper/send-to-studybuddy.shortcut`.
Voice Memos records and transcribes. The student copies the transcript and runs
this shortcut. It records nothing and transcribes nothing: the lock-screen
cut-off and the share-sheet stall above cannot happen here. Plan:
`00-inbox/2026-09-29-send-to-studybuddy-shortcut-plan.md`.

    0  gettext          WFTextActionText <- import question (the token)      T
    1  getclipboard                                                          C
    2  downloadurl      POST JSON {text: C}, header Authorization: Bearer T  R1
    3  getvalueforkey   R1["choices"]                                        L
    4  conditional      If L has any value (WFCondition 100)
    5    choosefromlist L, prompt "Which class was it?"                      P
    6    downloadurl    POST JSON {text: C, course: P}                       R2
    7    getvalueforkey R2["message"]; 8 notification "StudyBuddy": it
    9  conditional      Otherwise
    10   getvalueforkey R1["message"]; 11 showresult it
    12 conditional      End If

The server answers every request with a 200 carrying `choices` or `message`.
A bad token is a 401 that also carries `message`. So nothing branches on an HTTP
status, and only one If exists.

**Where each serialisation comes from.** None of it is from memory:

- Apple's `WorkflowKit.framework/.../Gallery.bundle` `.wflow` files (converted
  with `plutil`) give text with a variable in it (`WFTextTokenString`,
  `attachmentsByRange`, `ActionOutput`), whole-value links
  (`WFTextTokenAttachment`), `getvalueforkey` (`WFInput`, `WFDictionaryKey`) and
  `showresult` (`Text`).
- Cherri's `actions/*.cherri` give the identifiers `getclipboard` and
  `choosefromlist` (`WFInput`, `WFChooseFromListActionPrompt`), `notification`
  (`WFNotificationActionBody`, `WFNotificationActionTitle`) and `downloadurl`'s
  jsonRequest (`WFURL`, `WFHTTPMethod`, `WFHTTPBodyType` "JSON", `WFJSONValues`,
  `WFHTTPHeaders`).
- Cherri's `tests/decomp-me.plist`, a real decompiled shortcut, gives the
  dictionary shape (`WFDictionaryFieldValue`, `WFItemType` 0).
- Cherri's `shortcutgen.go` and `shortcut.go` give the single-condition If
  (`WFCondition` 100 = has any value, `WFControlFlowMode` 0/1/2 sharing a
  `GroupingIdentifier`) and the import question (`ParameterKey`, `Category`
  "Parameter", `ActionIndex`, `Text`, `DefaultValue`).

Rebuild, from the repo root (fresh UUIDs each run). The shortcut posts to
`$STUDYBUDDY_BASE_URL/helper/lecture`, so rebuild it for your own server; the
file in the repository points at the `app.studybuddy.example` placeholder:

    STUDYBUDDY_BASE_URL=https://your.host .venv/bin/python tools/make-send-to-studybuddy.py
    plutil -convert binary1 -o /tmp/stc.shortcut tools/send-to-studybuddy.shortcut.plist
    shortcuts sign -m anyone -i /tmp/stc.shortcut -o src/studybuddy_server/static/send-to-studybuddy.shortcut

**Checked on this Mac, 2026-09-29.** The signed file opens in Shortcuts. It
shows its setup question, "Your StudyBuddy token…", and adds to the library. The
editor view of the steps was NOT checked. On a run with an empty token, the
shortcut sat on a spinner, probably a first-run permission prompt, and was
left there. Only the phone test shows whether the steps connect.

**The phone test, before telling students (Ari).** Settings > Recordings > New
token, install Send to StudyBuddy from that page, paste the token when asked, then:

1. Copy a real Voice Memos transcript and run it. Expect the class list, then
   "Filed under …". The lecture's notes arrive after the next agent run.
2. Copy a line of text and run it. Expect "That looks too short for a lecture".
3. Revoke all tokens in Settings and run it. Expect StudyBuddy's "did not take this
   shortcut's token" shown, not a silent stop. This checks that Get Contents of
   URL hands a 401's body to the shortcut.

## Lecture to Drive: the copied transcript, as a PDF, into Drive (2026-10-07)

`lecture-to-drive.shortcut.plist` is the source; `Lecture to Drive.shortcut` is
the signed build. Voice Memos records and transcribes; the student taps ⋯ >
Copy Transcript and runs this. Nothing goes to StudyBuddy's server and it needs no
token: Finn reads the folder overnight with the student's own Drive connector,
on the student's own plan. Four actions:

    getclipboard
    makepdf               WFInput <- clipboard (keys from Cherri's actions/pdf.cherri)
    setitemname           "Lecture transcript.pdf" (unnamed input greys out Drive)
    share                 share sheet: Save to Files > Google Drive > StudyBuddy > Voice recordings

Not Save File: on Ari's phone (2026-10-07) its picker showed Google Drive greyed
out even with a named PDF. The share sheet's Save to Files is the route that
already put the `.m4a` files in that folder.

A PDF, not a `.txt`: the Drive connector's `read_file_content` lists PDFs and
Google Docs, not `text/plain`. Every file has the same name; Finn goes by file
id and the Drive file's created time, not the name.

Rebuild, from the repo root:

    .venv/bin/python tools/make-lecture-to-drive.py
    plutil -convert binary1 -o /tmp/ltd.shortcut tools/lecture-to-drive.shortcut.plist
    shortcuts sign -m anyone -i /tmp/ltd.shortcut -o "tools/Lecture to Drive.shortcut"

**Signed on this Mac 2026-10-07; not yet run on a phone.** Unknown until then:
whether Copy Transcript sits under ⋯ where expected, whether a 75-minute
clipboard survives Make PDF, and whether the connector reads the PDF back whole.
