"""Writes tools/send-to-studybuddy.shortcut.plist. Every serialisation copies a
real one: Apple's Gallery.bundle (.wflow) or Cherri's generator/test plist."""
import os, plistlib, uuid
from pathlib import Path

# Your server, as STUDYBUDDY_BASE_URL says (the placeholder otherwise): the shortcut posts there.
BASE = os.environ.get("STUDYBUDDY_BASE_URL", "https://app.studybuddy.example").rstrip("/")
URL = BASE + "/helper/lecture"
U = lambda: str(uuid.uuid4()).upper()                      # noqa: E731
T, C, R1, L, P, R2, M2, M1, G, E = (U() for _ in range(10))
A = "is.workflow.actions."


def out(uid, name):
    return {"OutputName": name, "OutputUUID": uid, "Type": "ActionOutput"}


def attach(uid, name):          # a whole-value link (GetStartedWithModels getvalueforkey WFInput)
    return {"Value": out(uid, name), "WFSerializationType": "WFTextTokenAttachment"}


def token(prefix, uid, name):   # text with one variable in it (GetStartedWithModels showresult Text)
    return {"Value": {"string": prefix + "￼", "attachmentsByRange": {f"{{{len(prefix)}, 1}}": out(uid, name)}},
            "WFSerializationType": "WFTextTokenString"}


def plain(s):
    return {"Value": {"string": s}, "WFSerializationType": "WFTextTokenString"}


def fields(items):              # decomp-me.plist's dictionary: WFItemType 0 is text
    return {"Value": {"WFDictionaryFieldValueItems": [
        {"WFItemType": 0, "WFKey": plain(k), "WFValue": v} for k, v in items]},
        "WFSerializationType": "WFDictionaryFieldValue"}


def post(uid, body):            # Cherri's jsonRequest: downloadurl + WFHTTPBodyType JSON
    return {"WFWorkflowActionIdentifier": A + "downloadurl", "WFWorkflowActionParameters": {
        "UUID": uid, "WFURL": URL, "WFHTTPMethod": "POST", "WFHTTPBodyType": "JSON",
        "WFJSONValues": fields(body), "WFHTTPHeaders": fields([("Authorization", token("Bearer ", T, "Text"))])}}


def value(uid, of, key):        # GetStartedWithModels getvalueforkey
    return {"WFWorkflowActionIdentifier": A + "getvalueforkey", "WFWorkflowActionParameters": {
        "UUID": uid, "WFInput": attach(of, "Contents of URL"), "WFDictionaryKey": key,
        "WFGetDictionaryValueType": "Value"}}


actions = [
    {"WFWorkflowActionIdentifier": A + "gettext", "WFWorkflowActionParameters": {"UUID": T, "WFTextActionText": ""}},
    {"WFWorkflowActionIdentifier": A + "getclipboard", "WFWorkflowActionParameters": {"UUID": C}},
    post(R1, [("text", token("", C, "Clipboard"))]),
    value(L, R1, "choices"),
    # Cherri's single-condition If: WFCondition 100 is "has any value".
    {"WFWorkflowActionIdentifier": A + "conditional", "WFWorkflowActionParameters": {
        "GroupingIdentifier": G, "WFControlFlowMode": 0, "WFCondition": 100,
        "WFInput": {"Type": "Variable", "Variable": attach(L, "Dictionary Value")}}},
    {"WFWorkflowActionIdentifier": A + "choosefromlist", "WFWorkflowActionParameters": {
        "UUID": P, "WFInput": attach(L, "Dictionary Value"), "WFChooseFromListActionPrompt": "Which class was it?"}},
    post(R2, [("text", token("", C, "Clipboard")), ("course", token("", P, "Chosen Item"))]),
    value(M2, R2, "message"),
    {"WFWorkflowActionIdentifier": A + "notification", "WFWorkflowActionParameters": {
        "WFNotificationActionTitle": "StudyBuddy", "WFNotificationActionBody": token("", M2, "Dictionary Value")}},
    {"WFWorkflowActionIdentifier": A + "conditional", "WFWorkflowActionParameters": {
        "GroupingIdentifier": G, "WFControlFlowMode": 1}},
    value(M1, R1, "message"),
    {"WFWorkflowActionIdentifier": A + "showresult", "WFWorkflowActionParameters": {
        "Text": token("", M1, "Dictionary Value")}},
    {"WFWorkflowActionIdentifier": A + "conditional", "WFWorkflowActionParameters": {
        "GroupingIdentifier": G, "WFControlFlowMode": 2, "UUID": E}},
]
shortcut = {
    "WFWorkflowActions": actions,
    "WFWorkflowClientVersion": "1200", "WFWorkflowMinimumClientVersion": 900,
    "WFWorkflowMinimumClientVersionString": "900",
    "WFWorkflowHasOutputFallback": False, "WFWorkflowHasShortcutInputVariables": False,
    "WFWorkflowIcon": {"WFWorkflowIconGlyphNumber": 59852, "WFWorkflowIconStartColor": 4292093695},
    "WFWorkflowInputContentItemClasses": [], "WFWorkflowTypes": [],
    # Cherri's WFQuestion: asked once on install, written into action 0's text.
    "WFWorkflowImportQuestions": [{"ParameterKey": "WFTextActionText", "Category": "Parameter", "ActionIndex": 0,
                                   "Text": "Your StudyBuddy token: Settings, Recordings, New token. Paste it here.",
                                   "DefaultValue": ""}],
}
with open(str(Path(__file__).with_name("send-to-studybuddy.shortcut.plist")), "wb") as f:
    plistlib.dump(shortcut, f)
