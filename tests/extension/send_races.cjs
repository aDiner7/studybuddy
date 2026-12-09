// Codex pass-5 race scenarios, run against the real background.js with a fake chrome and fetch.
const fs = require("fs"), vm = require("vm"), assert = require("assert");
const SRC = fs.readFileSync(process.argv[2], "utf8");

function world() {
  const store = {}; const handlers = {}; const calls = []; const gates = {}; const refuse = [];
  let now = 1_800_000_000_000;
  const tick = () => new Promise((r) => setImmediate(r));
  const chrome = {
    storage: { local: {
      get: async (k) => { await tick(); const ks = Array.isArray(k) ? k : [k]; return Object.fromEntries(ks.filter((x) => x in store).map((x) => [x, store[x]])); },
      set: async (o) => { await tick(); Object.assign(store, o); },
    } },
    permissions: { contains: async () => true, onRemoved: { addListener() {} } },   // the school is granted
    runtime: { onMessage: { addListener: (f) => (handlers.msg = f) }, onInstalled: { addListener() {} }, onStartup: { addListener() {} } },
    alarms: { onAlarm: { addListener() {} }, create() {} },
    tabs: { onUpdated: { addListener() {} }, create() {} },
  };
  const json = (o) => ({ ok: true, status: 200, headers: { get: () => null }, clone() { return this; }, text: async () => JSON.stringify(o), json: async () => o });
  async function fetch(url, opts) {
    const who = opts && opts.headers && opts.headers.Authorization;
    calls.push({ url, who });
    const gate = Object.keys(gates).find((g) => url.includes(g) && gates[g]);
    if (gate) await gates[gate];
    if (url.includes("/users/self")) return json({ id: 7 });
    if (url.includes("/courses?")) return json([{ id: 1, name: "X", course_code: "X-1", term: { id: 1, name: "Fall 2026" } }]);
    if (url.endsWith("/canvas/ext/ticket")) return json({ ticket: calls.length });
    if (url.endsWith("/canvas/ext/courses")) return json({ current: [1] });
    if (url.endsWith("/canvas/ext/snapshot")) {
      if (refuse.length && refuse.shift()) return { ok: false, status: 409, headers: { get: () => null }, clone() { return this; },
        text: async () => "{}", json: async () => ({ detail: "A newer Canvas listing is already here." }) };
      return json({ want: [] });
    }
    if (url.endsWith("/canvas/ext/run")) return json({ queued: true });
    if (url.includes("/settings")) return json({});
    return json([]);
  }
  const ctx = { chrome, fetch, crypto: { randomUUID: (() => { let i = 0; return () => `id${++i}`; })() },
                console, setTimeout, Date: class extends Date { static now() { return now; } } };
  vm.createContext(ctx); vm.runInContext(SRC, ctx);
  const send = (msg) => new Promise((r) => { if (handlers.msg(msg, {}, r) !== true) r(); });
  const settle = async () => { for (let i = 0; i < 200; i++) await tick(); };
  return { store, calls, gates, refuse, send, settle, ctx, advance: (ms) => (now += ms), base: () => (store.base = "https://x.instructure.com") };
}

(async () => {
  // 1. Two accounts connect back to back: each page gets its own send; only the newest writes; B's never runs under A's id.
  { const w = world(); w.base();
    let release; w.gates["/users/self"] = new Promise((r) => (release = r));
    const a = w.send({ type: "token", token: "A", base: "https://x.instructure.com" });
    const b = w.send({ type: "token", token: "B", base: "https://x.instructure.com" });
    const [ra, rb] = await Promise.all([a, b]);
    assert.notStrictEqual(ra.sendId, rb.sendId, "each page its own send");
    w.gates["/users/self"] = null; release(); await w.settle();
    assert.strictEqual(w.store.last.id, rb.sendId, "only the newest send writes its result");
    const studybuddyCalls = w.calls.filter((c) => c.who);
    assert(studybuddyCalls.every((c) => c.who === "Bearer B"), "the superseded send posts nothing to StudyBuddy");
    console.log("1 ok: accounts never mix"); }

  // 2. Two presses at once for one connection: one send.
  { const w = world(); w.base(); await w.send({ type: "token", token: "A" }); await w.settle();
    const before = w.calls.filter((c) => c.url.includes("/users/self")).length;
    await Promise.all([w.send({ type: "sync" }), w.send({ type: "sync" })]); await w.settle();
    assert.strictEqual(w.calls.filter((c) => c.url.includes("/users/self")).length - before, 1, "joined, not doubled");
    console.log("2 ok: simultaneous presses join"); }

  // 3+4. A send that went silent is replaced; when its hung request finally returns it writes nothing, heartbeat included.
  { const w = world(); w.base(); await w.send({ type: "token", token: "A" }); await w.settle();
    let release; w.gates["/users/self"] = new Promise((r) => (release = r));
    w.send({ type: "sync" }); await w.settle();
    w.advance(11 * 60 * 1000); w.gates["/users/self"] = null;
    await w.send({ type: "sync" }); await w.settle();
    const done = w.store.last.id; assert.strictEqual(w.store.busy, 0);
    release(); await w.settle();
    assert.strictEqual(w.store.last.id, done, "the stale send never overwrites the result");
    assert.strictEqual(w.store.busy, 0, "nor brings back Sending");
    console.log("3+4 ok: a replaced send writes nothing"); }

  // 6. A clock set back: a heartbeat dated ahead is stale, and a future-dated result never suppresses a send.
  { const w = world(); w.base(); await w.send({ type: "token", token: "A" }); await w.settle();
    w.store.last = { ...w.store.last, at: Date.now() + 1e12 };
    const before = w.calls.filter((c) => c.url.includes("/users/self")).length;
    w.ctx.chrome.storage.local.get(["token", "conn"]).then(() => {});
    await w.send({ type: "sync" }); await w.settle();
    assert(w.calls.filter((c) => c.url.includes("/users/self")).length > before, "a forced send runs");
    console.log("6 ok: clock rollback does not freeze sends"); }
  // 5. A sync's settings read that began before a newer Connect never restarts the connection it replaced.
  { const w = world(); w.base(); await w.send({ type: "token", token: "A" }); await w.settle();
    const get = w.ctx.chrome.storage.local.get; let held = null;
    w.ctx.chrome.storage.local.get = (k) => {
      const ks = Array.isArray(k) ? k : [k];
      if (ks.includes("conn") && ks.includes("token") && !held) {
        const snap = { token: w.store.token, conn: w.store.conn };
        return new Promise((r) => (held = () => r(snap)));      // the old read, delivered late
      }
      return get(k);
    };
    const stale = w.send({ type: "sync" });
    await w.send({ type: "token", token: "B" }); await w.settle();
    held(); await stale; await w.settle();
    assert.strictEqual(w.store.last.conn, w.store.conn, "the newest connection's send is the one recorded");
    const last = w.calls.filter((c) => c.who).pop();
    assert.strictEqual(last.who, "Bearer B", "nothing goes to StudyBuddy as the replaced account");
    console.log("5 ok: a late read never revives the replaced connection"); }
  // 7. Another browser's newer listing (409): this browser sends again with a fresh ticket, and never calls a
  //    refused send done, so the hourly alarm still retries (Codex pass 8).
  { const w = world(); w.base(); await w.send({ type: "token", token: "A" }); await w.settle();
    const runs = () => w.calls.filter((c) => c.url.endsWith("/canvas/ext/run")).length;
    const before = runs();
    w.refuse.push(true);
    await w.send({ type: "sync" }); await w.settle();
    assert.strictEqual(w.store.last.ok, true, "the second try, with a fresh ticket, is the one recorded");
    assert.strictEqual(runs() - before, 1, "and it, not the refused try, runs the night");
    w.refuse.push(true, true);
    await w.send({ type: "sync" }); await w.settle();
    assert.strictEqual(w.store.last.ok, false, "refused twice: not sent, so nothing holds back the next try");
    console.log("7 ok: a newer listing elsewhere is never taken as done"); }
  console.log("all scenarios pass");
})().catch((e) => { console.error("FAIL", e.message); process.exit(1); });
