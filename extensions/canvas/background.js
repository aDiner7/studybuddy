// StudyBuddy for Canvas (decision 2026-10-12): once a day, read the student's Canvas with their own
// sign-in and send StudyBuddy the listing, then the files StudyBuddy asks for, then ask for a run.
// Nothing leaves the browser except to Canvas and to StudyBuddy.

const STUDYBUDDY = "https://app.studybuddy.example";     // StudyBuddy's one address (2026-10-05); other hosts redirect there
const EVERY_MS = 20 * 60 * 60 * 1000;

// A failure the popup can name: "signin" (Canvas signed the student out), "connect" (StudyBuddy does not know this
// browser), "throttled" (Canvas kept saying it was busy), or anything else. "busy" is never a failure: it is a
// send under way.
class Stop extends Error {
  constructor(kind, message) { super(message); this.kind = kind; }
}

// The one send under way, held here and nowhere else (Codex pass 5): { id, token, conn, beat, promise }.
// Every step of a send first checks it is still `current`; a send that is not stops at once and writes
// nothing, to storage or to StudyBuddy. A check and the write it guards never have an await between them.
let current = null;
const STALE_MS = 10 * 60 * 1000;      // ten minutes without a step: Chrome stopped it, or a request hung

class Superseded extends Error {}

function own(send) {
  if (current !== send) throw new Superseded();
}

// A step taken: proof of life for the popup (persisted, so it outlives this worker) and for joining.
// With a step (2026-10-24), also how far along: a percentage that never goes back and the step in words, named
// for this send and connection, for the Connect page and the popup to draw a bar. The send's end clears it.
function alive(send, pct, label) {
  own(send);
  send.beat = Date.now();
  if (pct === undefined) return chrome.storage.local.set({ busy: send.beat });
  send.pct = Math.max(send.pct || 0, Math.min(100, Math.round(pct)));
  return chrome.storage.local.set({ busy: send.beat,
                                    step: { pct: send.pct, label, id: send.id, conn: send.conn } });
}

// Elapsed time that a clock set back cannot make look fresh: negative counts as long ago.
function since(at) {
  const d = Date.now() - at;
  return d < 0 ? Infinity : d;
}

async function canvasGet(send, url) {
  let res;
  for (let tries = 0; ; tries++) {
    own(send);
    res = await fetch(url, { credentials: "include" });
    await alive(send);
    // Canvas throttles with a 403 that says so (or a 429): wait and ask again, never read it as a refusal.
    const throttled = res.status === 429 || (res.status === 403 && (await res.clone().text()).includes("Rate Limit Exceeded"));
    if (!throttled) break;
    if (tries === 3) throw new Stop("throttled", "Canvas is busy right now. StudyBuddy tries again later.");
    await new Promise((r) => setTimeout(r, 2000 * 2 ** tries));
  }
  if (!res.ok) return { status: res.status, items: null };
  const items = JSON.parse((await res.text()).replace(/^while\(1\);/, ""));
  const next = (res.headers.get("Link") || "").match(/<([^>]+)>;\s*rel="next"/);
  return { status: res.status, items, next: next && next[1] };
}

// Every page, or null when the course denies this (401/403/404 on the first page), which StudyBuddy reads as
// "keep yesterday's". Any other failure, or one past the first page, throws: a part of a listing would be
// taken as the whole and drop what is missing.
async function canvasAll(send, url) {
  let items = [];
  let first = true;
  const seen = new Set();            // a Link that points back is a broken listing, never an endless one
  while (url) {
    if (seen.has(url)) throw new Error("Canvas sent a listing that loops; nothing was sent.");
    seen.add(url);
    const page = await canvasGet(send, url);
    if (page.items === null) {
      if (first && [401, 403, 404].includes(page.status)) return null;
      throw new Error(`Canvas said ${page.status} part-way through a listing; nothing was sent.`);
    }
    items = items.concat(page.items);
    url = page.next;
    first = false;
  }
  return items;
}

async function readCanvas(send, base) {
  const api = base + "/api/v1";
  const me = await canvasGet(send, `${api}/users/self`);
  if (me.items === null) {
    if (me.status === 401) throw new Stop("signin", "Canvas signed you out.");
    throw new Error(`Canvas said ${me.status}.`);
  }
  const list = await canvasAll(send, `${api}/courses?enrollment_state=active&include[]=term&include[]=concluded&include[]=total_scores&include[]=teachers&include[]=syllabus_body&per_page=100`);
  if (!list || !list.length) throw new Error("Canvas listed no classes; nothing was sent.");
  // StudyBuddy picks this term's classes; only those are read in detail, so a finished course cannot fail a sync.
  // The bare fields term selection reads: a long history's syllabus pages would pass the server's ceiling.
  const bare = list.map(({ id, name, course_code, term, enrollments }) => ({ id, name, course_code, term, enrollments }));
  const chosen = await studybuddy(send, "/canvas/ext/courses", JSON.stringify({ courses: bare }));
  const keep = new Set(chosen.current);
  const since = new Date(Date.now() - 14 * 864e5).toISOString().slice(0, 10);
  const courses = [];
  const reading = list.filter((c) => keep.has(c.id));
  for (const [i, course] of reading.entries()) {
    const id = course.id;
    await alive(send, 5 + 65 * i / reading.length, `Reading class ${i + 1} of ${reading.length}`);
    const files = await canvasAll(send, `${api}/courses/${id}/files?per_page=100`);
    // The same includes the token's client asks for. Refused (null) is sent as such: StudyBuddy keeps yesterday's.
    let modules = await canvasAll(send, `${api}/courses/${id}/modules?include[]=items&include[]=content_details&per_page=100`);
    for (const m of modules || []) {    // Canvas leaves a large module's items out: ask for them
      if (m.items) continue;
      m.items = await canvasAll(send, `${api}/courses/${id}/modules/${m.id}/items?include[]=content_details&per_page=100`);
      if (m.items === null) { modules = null; break; }     // part of a listing is never sent as the whole
    }
    // File objects the listing lacks: module File items and files the syllabus page links.
    const listed = new Set((files || []).map((f) => f.id));
    const more = new Set((modules || []).flatMap((m) => m.items || []).filter((i) => i.type === "File" && i.content_id)
      .map((i) => i.content_id));
    for (const m of (course.syllabus_body || "").matchAll(/\/files\/(\d+)/g)) more.add(Number(m[1]));
    const assignments = await canvasAll(send, `${api}/courses/${id}/assignments?include[]=submission&per_page=100`);
    for (const a of assignments || []) {         // a reading linked only from an assignment
      for (const m of (a.description || "").matchAll(new RegExp(`/courses/${id}/files/(\\d+)`, "g"))) more.add(Number(m[1]));
    }
    // Slides posted on an announcement, often missing from Files: read through this course's own files, so
    // Canvas refuses a file of another course (Codex review, 2026-10-26).
    const announcements = await canvasAll(send, `${api}/announcements?context_codes[]=course_${id}&start_date=${since}&per_page=100`);
    const posted = new Set(((chosen.remembered || {})[id] || []).map(Number));   // asked again, so an edit is seen
    for (const a of announcements || []) {
      for (const f of a.attachments || []) if (f.id) posted.add(f.id);
      for (const m of (a.message || "").matchAll(new RegExp(`/courses/${id}/files/(\\d+)`, "g"))) posted.add(Number(m[1]));
    }
    const moduleFiles = [];
    const gone = [];                       // posted ids Canvas answered 404 for: StudyBuddy forgets them
    const locked = [];                     // and 403: StudyBuddy keeps them but leaves them out tonight
    for (const fid of new Set([...more, ...posted])) {
      if (listed.has(fid)) continue;
      const f = await canvasGet(send, more.has(fid) ? `${api}/files/${fid}` : `${api}/courses/${id}/files/${fid}`);
      if (f.items) moduleFiles.push(f.items);
      // Gone or not the student's to see is an answer; anything else would send a listing missing a file.
      else if (![401, 403, 404].includes(f.status)) throw new Error(`Canvas said ${f.status}; nothing was sent.`);
      // Signed out part-way: an announcement file is not answered, so nothing is sent (the token night holds it).
      else if (f.status === 401 && posted.has(fid)) throw new Error("Canvas signed you out; nothing was sent.");
      else if (f.status === 404 && posted.has(fid)) gone.push(fid);
      else if (posted.has(fid)) locked.push(fid);
    }
    const settings = await canvasGet(send, `${api}/courses/${id}/settings`);
    if (settings.items === null && ![401, 403, 404].includes(settings.status)) {
      throw new Error(`Canvas said ${settings.status}; nothing was sent.`);
    }
    courses.push({
      course, files, module_files: moduleFiles, modules, gone, locked,
      assignments,
      assignment_groups: await canvasAll(send, `${api}/courses/${id}/assignment_groups?include[]=assignments&per_page=100`),
      settings: settings.items,
      grading_standards: settings.items && settings.items.grading_standard_enabled
        ? await canvasAll(send, `${api}/courses/${id}/grading_standards?per_page=100`) : null,
      announcements,
    });
  }
  return { origin: base, user_id: me.items.id, courses };
}

// A failure the extension could not handle, sent to StudyBuddy so the admin's error count sees the extension
// as it sees the site's pages (pulse.py). Best-effort: only an unexpected error (not a Stop, which is an
// expected condition the popup already names), only with a token, and never allowed to throw itself.
async function reportError(send, e) {
  if (!send.token) return;
  try {
    await fetch(STUDYBUDDY + "/canvas/ext/error", {
      method: "POST", keepalive: true,
      headers: { Authorization: `Bearer ${send.token}`, "Content-Type": "application/json" },
      body: JSON.stringify({ message: String((e && e.message) || e).slice(0, 300), source: "Canvas extension" }),
    });
  } catch (_) {}
}

async function studybuddy(send, path, body, type = "application/json") {
  own(send);
  const res = await fetch(STUDYBUDDY + path, {
    method: "POST", body, headers: { Authorization: `Bearer ${send.token}`, "Content-Type": type },
  });
  const answer = await res.json().catch(() => ({}));
  if (res.status === 401) throw new Stop("connect", "StudyBuddy doesn't know this browser yet.");
  if (res.status === 409) throw new Stop("newer", answer.detail || "StudyBuddy already has a newer listing.");
  if (!res.ok) throw new Error(answer.detail || `StudyBuddy said ${res.status}.`);
  return answer;
}

// Install asks for StudyBuddy's own address alone (2026-10-24): broad Canvas hosts at install send the listing to the
// Web Store's manual review. The student's school, on Canvas's domain or its own (canvas.vu.nl, decision
// 2026-10-23), is granted at Connect for exactly that origin plus Canvas's file host, from the Allow press on
// grant.html (an extension page: Chrome takes the request only there, inside a click). Until then a send stops
// before any request leaves the browser, in words the Connect page and the popup show.
const wanted = (base) => [base.replace(/\/+$/, "") + "/*", "https://*.inscloudgate.net/*"];
const hostOf = (base) => { try { return new URL(base).hostname; } catch { return base; } };
const canRead = (base) => chrome.permissions.contains({ origins: wanted(base) });
const askFor = (base) => new Stop("permission", `StudyBuddy needs your OK to read ${hostOf(base)}. ` +
  "Press Allow in the StudyBuddy for Canvas tab, or on its icon in your toolbar.");

async function ensureCanRead(base) {
  if (!(await canRead(base))) throw askFor(base);
}

async function sync(send) {
  const { base } = await chrome.storage.local.get("base");
  if (!send.token) throw new Stop("connect", "Connect this browser to StudyBuddy first.");
  if (!base) throw new Stop("base", "StudyBuddy needs your school's Canvas address.");
  await ensureCanRead(base);
  // StudyBuddy's ticket first: its place in line, so a slower send replaced by this one can never land after it.
  // Another browser on this account sent a newer listing meanwhile (409): this browser cannot know that send
  // finished, so it takes a fresh ticket and sends again, once, rather than call the account done (Codex pass 8).
  for (let tries = 0; ; tries++) {
    try {
      return await sendOnce(send, base);
    } catch (e) {
      if (e.kind !== "newer" || tries === 1) throw e;
    }
  }
}

async function sendOnce(send, base) {
  const { ticket } = await studybuddy(send, "/canvas/ext/ticket", "{}");
  const snapshot = await readCanvas(send, base);
  await alive(send, 70, "Sending your classes to StudyBuddy");
  const { want } = await studybuddy(send, "/canvas/ext/snapshot", JSON.stringify({ ...snapshot, ticket }));
  let sent = 0;
  for (const [k, w] of want.entries()) {
    // One file that fails is asked for again by the next listing; it never stops the rest or the run.
    try {
      await alive(send, 70 + 28 * k / want.length, `Sending file ${k + 1} of ${want.length}`);
      const res = await fetch(w.url, { credentials: "include" });
      if (!res.ok) continue;
      await studybuddy(send, `/canvas/ext/file/${w.id}?key=${encodeURIComponent(w.key)}`, await res.arrayBuffer(),
                  "application/octet-stream");
      sent += 1;
      await alive(send);
    } catch (e) {
      if (e instanceof Superseded) throw e;
      continue;
    }
  }
  await alive(send, 98, "Finishing");
  await studybuddy(send, "/canvas/ext/run", "{}");
  return { courses: snapshot.courses.length, asked: want.length, sent };
}

// The send that carries a request for this connection: the one under way when it is for the same connection
// and took a step in the last ten minutes, else a new one, which supersedes whatever was running. Synchronous:
// two requests can never both decide to start.
// The connection Connect last handed over, set the moment its message arrives (before any await), so a
// storage read that began earlier can never start a send for the connection it replaced (Codex pass 6).
let latest = null;

function begin(force, token, conn) {
  if (current && current.conn === conn && since(current.beat) < STALE_MS) return current;
  const send = { id: crypto.randomUUID(), token, conn, beat: Date.now(), promise: null };
  current = send;
  send.promise = go(force, send);
  return send;
}

async function run(force) {
  const { token, conn } = await chrome.storage.local.get(["token", "conn"]);
  if (latest && conn !== latest) return current ? current.promise : null;   // read before a newer Connect
  return begin(force, token, conn).promise;
}

async function go(force, send) {
  const { last } = await chrome.storage.local.get("last");
  // Sent for this connection in the last twenty hours: nothing to do (a clock set back never counts as recent).
  if (!force && last && last.ok && last.conn === send.conn && since(last.at) < EVERY_MS) {
    if (current === send) {
      current = null;
      await chrome.storage.local.set({ busy: 0, step: null });   // a heartbeat left by a worker Chrome stopped
    }
    return last;
  }
  let result;
  try {
    await alive(send, 2, "Listing your classes");          // the popup says "Sending…" meanwhile
    const sent = await sync(send);
    result = { ...sent, ok: true, at: Date.now(), id: send.id, conn: send.conn };
  } catch (e) {
    if (e instanceof Superseded) return null;              // a newer send owns the state now: write nothing
    if (!(e instanceof Stop)) reportError(send, e);        // an unexpected error: let the admin's count see it
    // A failure keeps the last good send's time and counts, so the popup can still say what StudyBuddy has.
    const good = last && (last.ok ? last : last.good);
    // Never a success: not even "another browser was newer" (still so after a second try) proves StudyBuddy has it
    // all, so nothing here holds back the next hourly try.
    result = { ok: false, at: Date.now(), id: send.id, conn: send.conn, kind: e.kind || "other",
               error: String(e.message || e), good: good || null };
  }
  if (current !== send) return null;                       // superseded at the very end: still nothing
  current = null;
  await chrome.storage.local.set({ last: result, busy: 0, step: null });
  return result;
}

chrome.runtime.onInstalled.addListener((details) => {
  chrome.alarms.create("sync", { periodInMinutes: 60 });
  // Straight to StudyBuddy's Connect page: the student never has to find this extension's icon.
  if (details.reason === "install") chrome.tabs.create({ url: `${STUDYBUDDY}/canvas/ext/connect` });
});

// Signed out of Canvas: the moment a Canvas page finishes loading again, send.
chrome.tabs.onUpdated.addListener(async (_id, change, tab) => {
  if (change.status !== "complete" || !tab.url) return;
  const { last, base } = await chrome.storage.local.get(["last", "base"]);
  if (last && last.kind === "signin" && base && tab.url.startsWith(base)) run(true);
});
chrome.runtime.onStartup.addListener(() => run(false));
chrome.alarms.onAlarm.addListener(() => run(false));

// The student took back this school's access (chrome://extensions): say so now, not at the next hourly try.
// Asked of Chrome rather than matched against the removed patterns: a wider grant kept from before 0.3.0
// (*.instructure.com) covers the school without naming it. A send under way is superseded, so it writes
// nothing over this, "Sending…" included (Codex review 2026-10-24). The last good send stays, so the popup
// can still say what StudyBuddy has.
chrome.permissions.onRemoved.addListener(async () => {
  // What this removal is about: the send and the connection under way when it fired. A newer Connect, or a send
  // begun meanwhile (an Allow press), owns the state by the time Chrome answers, and this one stands aside
  // (Codex pass 2). No await between the check and the write below.
  const send = current, seen = latest;
  const { base, last } = await chrome.storage.local.get(["base", "last"]);
  if (!base || (await canRead(base))) return;
  if (current !== send || latest !== seen) return;
  current = null;
  const good = last && (last.ok ? last : last.good);
  const e = askFor(base);
  // The stopped send's own id and connection (a first send has no earlier result), so the Connect page that
  // follows it knows the stop is its own (connect.js).
  const who = send || last || {};
  await chrome.storage.local.set({ busy: 0, step: null, last: { ok: false, at: Date.now(), id: who.id, conn: who.conn,
                                                    kind: e.kind, error: e.message, good: good || null } });
});

chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
  if (msg.type === "token") {
    // StudyBuddy hands over the school's Canvas address with the token; a student never types it.
    // Each Connect is a new connection: a send for any earlier one is superseded, never joined.
    const conn = crypto.randomUUID();
    latest = conn;
    const keep = { token: msg.token, conn };
    if (msg.base) keep.base = msg.base;
    // Not yet allowed to read this school: open the Allow page. The send below stops at once with "permission",
    // which the Connect page shows; the Allow press starts it again ("granted").
    if (msg.base) canRead(msg.base).then((ok) => ok || chrome.tabs.create({
      url: chrome.runtime.getURL(`grant.html?base=${encodeURIComponent(msg.base.replace(/\/+$/, ""))}`) }));
    // The page follows the send carrying its own token, by id (connect.js), never by a clock.
    chrome.storage.local.set(keep).then(() => reply({ sendId: begin(true, msg.token, conn).id, conn }));
    return true;
  }
  if (msg.type === "granted") {
    // A send of its own: one already under way checked the grant before the press, and would stop on that
    // stale answer if this joined it (Codex review 2026-10-24). Superseded, it writes nothing.
    current = null;
    run(true).then(reply);
    return true;
  }
  if (msg.type === "sync") {
    run(true).then(reply);
    return true;
  }
});
