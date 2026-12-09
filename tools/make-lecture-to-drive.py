"""Writes tools/lecture-to-drive.shortcut.plist. The copied Voice Memos
transcript becomes a PDF in the Drive folder the student picks (StudyBuddy / Voice
recordings); Finn reads it there with the student's own Drive connector.
Serialisations copy make-send-to-studybuddy.py and record-lecture-transcribed;
makepdf's keys are Cherri's actions/pdf.cherri."""
import plistlib, uuid
from pathlib import Path

U = lambda: str(uuid.uuid4()).upper()                      # noqa: E731
C, P, N = U(), U(), U()
A = "is.workflow.actions."


def attach(uid, name):          # a whole-value link
    return {"Value": {"OutputName": name, "OutputUUID": uid, "Type": "ActionOutput"},
            "WFSerializationType": "WFTextTokenAttachment"}


actions = [
    {"WFWorkflowActionIdentifier": A + "getclipboard", "WFWorkflowActionParameters": {"UUID": C}},
    # A PDF, not a .txt: the Drive connector reads PDFs and does not list text/plain.
    {"WFWorkflowActionIdentifier": A + "makepdf", "WFWorkflowActionParameters": {
        "UUID": P, "WFInput": attach(C, "Clipboard"), "WFPDFIncludeMargin": True}},
    # A named file, or Google Drive shows greyed out in the save sheet (tools/README.md, 2026-09-16).
    {"WFWorkflowActionIdentifier": A + "setitemname", "WFWorkflowActionParameters": {
        "UUID": N, "WFInput": attach(P, "PDF"), "WFName": "Lecture transcript.pdf"}},
    # The share sheet, not Save File: Save File's picker greys out Google Drive
    # (Ari's phone, 2026-10-07); Share > Save to Files is how the .m4a got there.
    {"WFWorkflowActionIdentifier": A + "share", "WFWorkflowActionParameters": {
        "WFInput": attach(N, "Renamed Item")}},
]
shortcut = {
    "WFWorkflowActions": actions,
    "WFWorkflowClientVersion": "1200", "WFWorkflowMinimumClientVersion": 900,
    "WFWorkflowMinimumClientVersionString": "900",
    "WFWorkflowHasOutputFallback": False, "WFWorkflowHasShortcutInputVariables": False,
    "WFWorkflowIcon": {"WFWorkflowIconGlyphNumber": 59852, "WFWorkflowIconStartColor": 4292093695},
    "WFWorkflowInputContentItemClasses": [], "WFWorkflowTypes": ["NCWidget"],
    "WFWorkflowImportQuestions": [],
}
with open(str(Path(__file__).with_name("lecture-to-drive.shortcut.plist")), "wb") as f:
    plistlib.dump(shortcut, f)
