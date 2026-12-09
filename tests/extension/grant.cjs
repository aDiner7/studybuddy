// The school's Canvas is granted at Connect, never at install (2026-10-24): run against the real background.js
// with a fake chrome whose permissions the scenario sets.
const fs = require("fs"), vm = require("vm"), assert = require("assert");
const SRC = fs.readFileSync(process.argv[2], "utf8");
const BASE = "https://x.instructure.com";

function world(granted) {
  const store = {}; const handlers = {}; const calls = []; const tabs = []; const asked = []; const gates = {};
  const tick = () => new Promise((r) => setImmediate(r));
  const chrome = {
    storage: { local: {
      get: async (k) => { await tick(); const ks = Array.isArray(k) ? k : [k]; return Object.fromEntries(ks.filter((x) => x in store).map((x) => [x, store[x]])); },
      set: async (o) => { await tick(); Object.assign(store, o); },
    } },
    permissions: {
      // The answer is taken when asked; a scenario may hold its delivery (granted.hold) to make it stale.
      contains: async ({ origins }) => { asked.push(origins); const v = granted.value; if (granted.hold) await granted.hold; return v; },
      onRemoved: { addListener: (f) => (handlers.removed = f) },
    },
    runtime: { onMessage: { addListener: (f) => (handlers.msg = f) }, onInstalled: { addListener() {} },
               onStartup: { addListener() {} }, getURL: (p) => `chrome-extension://abc/${p}` },
    alarms: { onAlarm: { addListener() {} }, create() {} },
    tabs: { onUpdated: { addListener() {} }, create: (o) => tabs.push(o.url) },
  };
  const json = (o) => ({ ok: true, status: 200, headers: { get: () => null }, clone() { return this; }, text: async () => JSON.stringify(o), json: async () => o });
  async function fetch(url) {
    calls.push(url);
    const gate = Object.keys(gates).find((g) => url.includes(g) && gates[g]);
    if (gate) await gates[gate];
    if (url.includes("/users/self")) return json({ id: 7 });
    if (url.includes("/courses?")) return json([{ id: 1, name: "X", course_code: "X-1", term: { id: 1, name: "Fall 2026" } }]);
    if (url.endsWith("/canvas/ext/ticket")) return json({ ticket: 1 });
    if (url.endsWith("/canvas/ext/courses")) return json({ current: [1] });
    if (url.endsWith("/canvas/ext/snapshot")) return json({ want: [] });
    if (url.endsWith("/canvas/ext/run")) return json({ queued: true });
    if (url.includes("/settings")) return json({});
    return json([]);
  }
  const ctx = { chrome, fetch, crypto: { randomUUID: (() => { let i = 0; return () => `id${++i}`; })() },
                console, setTimeout, Date, URL, encodeURIComponent };
  vm.createContext(ctx); vm.runInContext(SRC, ctx);
  const send = (msg) => new Promise((r) => { if (handlers.msg(msg, {}, r) !== true) r(); });
  const settle = async () => { for (let i = 0; i < 200; i++) await tick(); };
  return { store, calls, tabs, asked, handlers, gates, send, settle };
}

(async () => {
  // 1. Not granted: Connect opens the Allow tab for this school, and nothing reaches Canvas or StudyBuddy.
  { const g = { value: false }; const w = world(g);
    await w.send({ type: "token", token: "A", base: BASE }); await w.settle();
    assert.deepStrictEqual(w.tabs, [`chrome-extension://abc/grant.html?base=${encodeURIComponent(BASE)}`]);
    assert.strictEqual(w.store.last.ok, false);
    assert.strictEqual(w.store.last.kind, "permission");
    assert(/x\.instructure\.com/.test(w.store.last.error), "names the school");
    assert.deepStrictEqual(w.calls, [], "no request leaves the browser before the grant");
    console.log("1 ok: no grant, no request"); }

  // 2. It asks for exactly the school and Canvas's file host, nothing wider.
  { const g = { value: false }; const w = world(g);
    await w.send({ type: "token", token: "A", base: BASE + "/" }); await w.settle();
    assert(w.asked.length > 0);
    for (const o of w.asked) assert.deepStrictEqual([...o], [BASE + "/*", "https://*.inscloudgate.net/*"]);
    console.log("2 ok: the school and its file host only"); }

  // 3. Allowed in the tab: the send starts and reads Canvas.
  { const g = { value: false }; const w = world(g);
    await w.send({ type: "token", token: "A", base: BASE }); await w.settle();
    g.value = true;
    await w.send({ type: "granted" }); await w.settle();
    assert(w.calls.some((u) => u.startsWith(BASE + "/api/v1/users/self")), "reads Canvas once granted");
    assert.strictEqual(w.store.last.ok, true);
    console.log("3 ok: granted, then sent"); }

  // 4. Already granted: Connect opens no tab.
  { const g = { value: true }; const w = world(g);
    await w.send({ type: "token", token: "A", base: BASE }); await w.settle();
    assert.deepStrictEqual(w.tabs, []);
    assert.strictEqual(w.store.last.ok, true);
    console.log("4 ok: granted already, no tab"); }

  // 5. Access removed for the school: the popup's next look says to allow again. Another origin changes nothing.
  { const g = { value: true }; const w = world(g);
    await w.send({ type: "token", token: "A", base: BASE }); await w.settle();
    const good = w.store.last;
    await w.handlers.removed({ origins: ["https://elsewhere.example/*"] }); await w.settle();
    assert.strictEqual(w.store.last, good, "another origin leaves the result alone");
    g.value = false;                       // Chrome no longer holds the school
    await w.handlers.removed({ origins: [BASE + "/*"] }); await w.settle();
    assert.strictEqual(w.store.last.ok, false);
    assert.strictEqual(w.store.last.kind, "permission");
    assert.strictEqual(w.store.last.good.at, good.at, "keeps what StudyBuddy already has");
    console.log("5 ok: a removed grant is named"); }

  // 6. Access removed while a send is under way (Codex review 2026-10-24): the send stops writing, the removal
  // stands, and the popup is not left on "Sending…".
  { const g = { value: true }; const w = world(g);
    let release; w.gates["/canvas/ext/run"] = new Promise((r) => (release = r));
    const r = await w.send({ type: "token", token: "A", base: BASE }); await w.settle();
    assert(w.store.busy > 0, "the send is under way");
    g.value = false;
    await w.handlers.removed({ origins: [BASE + "/*"] }); await w.settle();
    w.gates["/canvas/ext/run"] = null; release(); await w.settle();
    assert.strictEqual(w.store.last.kind, "permission", "the late send never overwrites the removal");
    assert.strictEqual(w.store.busy, 0, "nor leaves Sending… behind");
    // A first send has no earlier result: the stop carries the stopped send's own id and connection, which is
    // how the Connect page (connect.js) knows it is this page's (Codex pass 2).
    assert.strictEqual(w.store.last.id, r.sendId, "the stopped send's id");
    assert.strictEqual(w.store.last.conn, r.conn, "and its connection");
    console.log("6 ok: a removal mid-send stands, as that send's result"); }

  // 9. A removal's check still out when a newer Connect brings another, granted school (Codex pass 2): the old
  // school's answer cancels nothing and writes nothing over the new send.
  { const OTHER = "https://y.instructure.com";
    const ok = { [BASE]: true, [OTHER]: true };
    const g = { get value() { return this.origin === undefined ? true : ok[this.origin]; } };
    const w = world(g);
    const fake = w.handlers;               // contains() sees the asked origin through g.origin
    await w.send({ type: "token", token: "A", base: BASE }); await w.settle();
    ok[BASE] = false; g.origin = BASE;
    let release; g.hold = new Promise((r) => (release = r));
    const removal = fake.removed({ origins: [BASE + "/*"] });
    for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r));   // its check is out, and waits
    g.hold = null; g.origin = OTHER;
    let releaseRun; w.gates["/canvas/ext/run"] = new Promise((r) => (releaseRun = r));
    const b = await w.send({ type: "token", token: "B", base: OTHER });
    for (let i = 0; i < 40; i++) await new Promise((r) => setImmediate(r));   // B's send is under way
    release(); await removal; await w.settle();
    w.gates["/canvas/ext/run"] = null; releaseRun(); await w.settle();
    assert.strictEqual(w.store.last.ok, true, "the new school's send finished");
    assert.strictEqual(w.store.last.conn, b.conn, "as the newer connection's result");
    console.log("9 ok: a stale removal leaves a newer Connect alone"); }

  // 7. Allow pressed while the first send's check is still out (Codex review 2026-10-24): the press starts a send
  // of its own rather than joining the one that is about to stop for want of the grant.
  { const g = { value: false }; const w = world(g);
    let release; g.hold = new Promise((r) => (release = r));
    await w.send({ type: "token", token: "A", base: BASE });
    for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r));   // the send has asked, and waits
    assert(w.asked.length >= 2, "the send's own check is out");
    g.value = true; g.hold = null;
    const granted = w.send({ type: "granted" });
    for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r));   // the press reaches the worker first
    release(); await granted; await w.settle();
    assert(w.calls.some((u) => u.startsWith(BASE + "/api/v1/users/self")), "the press reads Canvas");
    assert.strictEqual(w.store.last.ok, true, "and its result stands, not the stale permission stop");
    console.log("7 ok: Allow restarts, never joins a stale send"); }

  // 8. A wider grant taken back (an install that kept *.instructure.com from before 0.3.0): still named.
  { const g = { value: true }; const w = world(g);
    await w.send({ type: "token", token: "A", base: BASE }); await w.settle();
    g.value = false;
    await w.handlers.removed({ origins: ["https://*.instructure.com/*"] }); await w.settle();
    assert.strictEqual(w.store.last.kind, "permission");
    console.log("8 ok: a wildcard removal is named"); }

  console.log("all scenarios pass");
})().catch((e) => { console.error("FAIL", e.message); process.exit(1); });
