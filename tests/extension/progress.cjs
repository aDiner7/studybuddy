// The send's progress (2026-10-24): every step the background takes is written with how far along it is, for
// the Connect page and the popup to draw a bar. Run against the real background.js with a fake chrome and fetch.
const fs = require("fs"), vm = require("vm"), assert = require("assert");
const SRC = fs.readFileSync(process.argv[2], "utf8");
const BASE = "https://x.instructure.com";

function world({ classes = 3, files = 2 } = {}) {
  const store = {}; const handlers = {}; const gates = {}; const steps = [];
  const tick = () => new Promise((r) => setImmediate(r));
  const chrome = {
    storage: { local: {
      get: async (k) => { await tick(); const ks = Array.isArray(k) ? k : [k]; return Object.fromEntries(ks.filter((x) => x in store).map((x) => [x, store[x]])); },
      set: async (o) => { await tick(); if ("step" in o) steps.push(o.step); Object.assign(store, o); },
    } },
    permissions: { contains: async () => true, onRemoved: { addListener() {} } },
    runtime: { onMessage: { addListener: (f) => (handlers.msg = f) }, onInstalled: { addListener() {} },
               onStartup: { addListener() {} }, getURL: (p) => `chrome-extension://abc/${p}` },
    alarms: { onAlarm: { addListener() {} }, create() {} },
    tabs: { onUpdated: { addListener() {} }, create() {} },
  };
  const json = (o) => ({ ok: true, status: 200, headers: { get: () => null }, clone() { return this; },
                         text: async () => JSON.stringify(o), json: async () => o, arrayBuffer: async () => new ArrayBuffer(1) });
  const ids = Array.from({ length: classes }, (_, i) => i + 1);
  async function fetch(url) {
    const gate = Object.keys(gates).find((g) => url.includes(g) && gates[g]);
    if (gate) await gates[gate];
    if (url.includes("/users/self")) return json({ id: 7 });
    if (url.includes("/courses?")) return json(ids.map((id) => ({ id, name: `C${id}`, course_code: `C-${id}`, term: { id: 1, name: "Fall 2026" } })));
    if (url.endsWith("/canvas/ext/ticket")) return json({ ticket: 1 });
    if (url.endsWith("/canvas/ext/courses")) return json({ current: ids });
    if (url.endsWith("/canvas/ext/snapshot")) return json({ want: Array.from({ length: files }, (_, i) => ({ id: i, key: `k${i}`, url: `${BASE}/files/${i}` })) });
    if (url.endsWith("/canvas/ext/run")) return json({ queued: true });
    if (url.includes("/settings")) return json({});
    return json([]);
  }
  const ctx = { chrome, fetch, crypto: { randomUUID: (() => { let i = 0; return () => `id${++i}`; })() },
                console, setTimeout, Date, URL, encodeURIComponent };
  vm.createContext(ctx); vm.runInContext(SRC, ctx);
  const send = (msg) => new Promise((r) => { if (handlers.msg(msg, {}, r) !== true) r(); });
  const settle = async () => { for (let i = 0; i < 300; i++) await tick(); };
  return { store, gates, steps, send, settle };
}

(async () => {
  // 1. A send under way says where it is: classes counted out of this term's, then files, never going backwards,
  // and each step carries the send's own id and connection so a page follows only its own.
  { const w = world({ classes: 3, files: 2 });
    let release; w.gates["/canvas/ext/run"] = new Promise((r) => (release = r));
    const r = await w.send({ type: "token", token: "A", base: BASE }); await w.settle();
    const live = w.store.step;
    assert(live && live.id === r.sendId && live.conn === r.conn, "the step names its send");
    const seen = w.steps.filter(Boolean);
    const labels = seen.map((s) => s.label);
    for (const want of ["Listing your classes", "Reading class 1 of 3", "Reading class 3 of 3", "Sending file 2 of 2"]) {
      assert(labels.includes(want), `says "${want}" (saw ${JSON.stringify(labels)})`);
    }
    const pcts = seen.map((s) => s.pct);
    assert(pcts.every((p, i) => i === 0 || p >= pcts[i - 1]), `never goes backwards (${pcts})`);
    assert(pcts.every((p) => p >= 0 && p <= 100), "a percentage");
    w.gates["/canvas/ext/run"] = null; release(); await w.settle();
    assert.strictEqual(w.store.last.ok, true);
    assert.strictEqual(w.store.step, null, "a finished send leaves no bar behind");
    console.log("1 ok: steps counted, in order, then cleared"); }

  // 2. No files to send: the bar still reaches the end, no "file 0 of 0".
  { const w = world({ classes: 1, files: 0 });
    await w.send({ type: "token", token: "A", base: BASE }); await w.settle();
    assert(!w.steps.filter(Boolean).some((s) => /file/.test(s.label)), "no file step without files");
    assert.strictEqual(w.store.step, null);
    console.log("2 ok: nothing to send, no empty file count"); }

  // 3. A send that fails clears the bar too.
  { const w = world({ classes: 2, files: 0 });
    w.gates["/canvas/ext/snapshot"] = Promise.reject(new Error("boom")); w.gates["/canvas/ext/snapshot"].catch(() => {});
    await w.send({ type: "token", token: "A", base: BASE }); await w.settle();
    assert.strictEqual(w.store.last.ok, false);
    assert.strictEqual(w.store.step, null, "a failed send leaves no bar behind");
    console.log("3 ok: a failure clears the bar"); }

  console.log("all scenarios pass");
})().catch((e) => { console.error("FAIL", e.message); process.exit(1); });
