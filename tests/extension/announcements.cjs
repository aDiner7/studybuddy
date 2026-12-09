// Files posted on an announcement (2026-10-26): attached, or linked from its text to this course, are resolved
// into module_files so StudyBuddy can ask for them, through this course's own files endpoint, so a file of another
// course is refused by Canvas itself (Codex review); a link into another course is never fetched. Run against the real
// background.js with a fake chrome and fetch.
const fs = require("fs"), vm = require("vm"), assert = require("assert");
const SRC = fs.readFileSync(process.argv[2], "utf8");
const BASE = "https://x.instructure.com";

(async () => {
  const store = {}; const handlers = {}; let snapshot = null; const fetched = []; let fail500 = false; let fail401 = false;
  const tick = () => new Promise((r) => setImmediate(r));
  const chrome = {
    storage: { local: {
      get: async (k) => { await tick(); const ks = Array.isArray(k) ? k : [k]; return Object.fromEntries(ks.filter((x) => x in store).map((x) => [x, store[x]])); },
      set: async (o) => { await tick(); Object.assign(store, o); },
    } },
    permissions: { contains: async () => true, onRemoved: { addListener() {} } },
    runtime: { onMessage: { addListener: (f) => (handlers.msg = f) }, onInstalled: { addListener() {} },
               onStartup: { addListener() {} }, getURL: (p) => `chrome-extension://abc/${p}` },
    alarms: { onAlarm: { addListener() {} }, create() {} },
    tabs: { onUpdated: { addListener() {} }, create() {} },
  };
  const json = (o) => ({ ok: true, status: 200, headers: { get: () => null }, clone() { return this; },
                         text: async () => JSON.stringify(o), json: async () => o, arrayBuffer: async () => new ArrayBuffer(1) });
  async function fetch(url, init) {
    fetched.push(url);
    if (url.includes("/users/self")) return json({ id: 7 });
    if (url.includes("/courses?")) return json([{ id: 1, name: "C1", course_code: "C-1", term: { id: 1, name: "Fall 2026" } }]);
    if (url.endsWith("/canvas/ext/ticket")) return json({ ticket: 1 });
    if (url.endsWith("/canvas/ext/courses")) return json({ current: [1], remembered: { 1: [99] } });
    if (url.endsWith("/canvas/ext/snapshot")) { snapshot = JSON.parse(init.body); return json({ want: [] }); }
    if (url.endsWith("/canvas/ext/run")) return json({ queued: true });
    if (url.includes("/announcements?")) return json([{ id: 9, attachments: [{ id: 55 }, { id: 88 }, { id: 44 }],
      message: "<a href='/courses/1/files/66'>a</a> <a href='/courses/2/files/77'>b</a> <a href='/courses/1/files/55'>c</a>" }]);
    if (fail401 && url.endsWith("/courses/1/files/55")) return { ok: false, status: 401, headers: { get: () => null }, clone() { return this; }, text: async () => "" };
    if (fail500 && url.endsWith("/courses/1/files/55")) return { ok: false, status: 500, headers: { get: () => null }, clone() { return this; }, text: async () => "" };
    if (url.endsWith("/courses/1/files/44")) return { ok: false, status: 403, headers: { get: () => null }, clone() { return this; }, text: async () => "" };
    if (url.endsWith("/courses/1/files/88")) return { ok: false, status: 404, headers: { get: () => null }, clone() { return this; }, text: async () => "" };
    const f = url.match(/\/files\/(\d+)$/);
    if (f) return json({ id: Number(f[1]), display_name: `F${f[1]}.pdf` });
    if (url.includes("/settings")) return json({});
    return json([]);
  }
  const ctx = { chrome, fetch, crypto: { randomUUID: (() => { let i = 0; return () => `id${++i}`; })() },
                console, setTimeout, Date, URL, encodeURIComponent };
  vm.createContext(ctx); vm.runInContext(SRC, ctx);
  await new Promise((r) => { if (handlers.msg({ type: "token", token: "A", base: BASE }, {}, r) !== true) r(); });
  for (let i = 0; i < 300; i++) await tick();
  assert(snapshot, "a listing was sent");
  const ids = snapshot.courses[0].module_files.map((f) => f.id).sort();
  assert.deepStrictEqual(ids, [55, 66, 99], `attached, this course's linked and the remembered file, once each (got ${ids})`);
  assert.deepStrictEqual(snapshot.courses[0].gone, [88], "only a 404 is named gone, never a 403 or a 401");
  assert.deepStrictEqual(snapshot.courses[0].locked, [44], "a 403 is named locked: kept, not read tonight");
  // Signed out part-way (a 401 on an announcement file): nothing is sent, as the token path's night holds it.
  { snapshot = null; fail401 = true;
    await new Promise((r) => { if (handlers.msg({ type: "token", token: "A", base: BASE }, {}, r) !== true) r(); });
    for (let i = 0; i < 300; i++) await tick();
    assert.strictEqual(snapshot, null, "a 401 sends no listing"); fail401 = false; }
  assert(!fetched.some((u) => u.endsWith("/files/77")), "another course's file is never fetched");
  for (const id of [55, 66, 88, 99]) assert(fetched.includes(`${BASE}/api/v1/courses/1/files/${id}`), `file ${id} is read course-scoped`);
  // A 500 on an announcement file is not an answer: nothing is sent, nothing is named locked or gone.
  { snapshot = null; fail500 = true;
    await new Promise((r) => { if (handlers.msg({ type: "token", token: "A", base: BASE }, {}, r) !== true) r(); });
    for (let i = 0; i < 300; i++) await tick();
    assert.strictEqual(snapshot, null, "a 500 sends no listing"); }
  console.log("all scenarios pass");
})().catch((e) => { console.error("FAIL", e.message); process.exit(1); });
