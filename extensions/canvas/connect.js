// On StudyBuddy's own pages. Every page learns this browser has the extension, so setup offers Connect rather
// than Add to Chrome. The Connect page also hands the extension its token and the school's Canvas address,
// then shows how the first send went (a data attribute the page's script reads).
document.documentElement.dataset.studybuddyExtension = "1";

// The handoff only on the Connect page itself: a token planted anywhere else on StudyBuddy is never taken.
const meta = location.pathname === "/canvas/ext/connect" && document.querySelector("meta[name=studybuddy-extension-token]");
if (meta) {
  // The extension answers with the id of the send it runs for this connection; this page reports that send
  // only, so neither another account's send nor yesterday's result can read as this connection's.
  let mine = null, conn = null;
  const origin = document.querySelector("meta[name=studybuddy-canvas-origin]");
  const root = document.documentElement.dataset;
  const STALE_MS = 10 * 60 * 1000;      // as the popup: ten minutes without a step is a send that stopped
  let expiry = null;
  const show = ({ last, busy, step }) => {
    // A send under way for this connection (2026-10-24): how far along, for the page's bar. It outranks a result
    // already there, such as the stop before Allow, since this send will replace it, but only while its heartbeat
    // is fresh: a step left by a worker Chrome stopped never holds the page (Codex review). A clock set back
    // reads as stale.
    const age = busy ? Date.now() - busy : Infinity;
    const going = conn && step && step.conn === conn && age >= 0 && age < STALE_MS;
    clearTimeout(expiry);
    if (going) {
      root.studybuddyExtPct = String(step.pct); root.studybuddyExtStep = step.label; root.studybuddyExtStepId = step.id;
      // Nothing in storage changes when a send dies, so the page looks again once the heartbeat would be stale.
      expiry = setTimeout(() => chrome.storage.local.get(["last", "busy", "step"]).then(show), STALE_MS - age + 1000);
    } else { delete root.studybuddyExtPct; delete root.studybuddyExtStep; delete root.studybuddyExtStepId; }
    // This page's send, or a later one for the same connection (Chrome restarted the worker mid-send).
    const done = !going && mine && last && (last.id === mine || (conn && last.conn === conn));
    document.documentElement.dataset.studybuddyExtLast = !done ? "busy" : last.ok ? "ok" : last.kind;
    // The failure's message as well as its kind, so the page can say what went wrong in the extension's own
    // words (a missing school's Canvas, a school StudyBuddy does not support yet). Backward-compatible: a page from
    // before this reads only studybuddyExtLast (incident 2026-10-22).
    if (done && !last.ok && last.error) document.documentElement.dataset.studybuddyExtLastMessage = last.error;
  };
  chrome.runtime.sendMessage({ type: "token", token: meta.content, base: origin ? origin.content : "" }, (answer) => {
    mine = answer && answer.sendId;
    conn = answer && answer.conn;
    chrome.storage.local.get(["last", "busy", "step"]).then(show);
  });
  document.documentElement.dataset.studybuddyExtLast = "busy";
  chrome.storage.onChanged.addListener(() => chrome.storage.local.get(["last", "busy", "step"]).then(show));
}
