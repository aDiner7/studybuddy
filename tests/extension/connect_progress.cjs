// The Connect page following a send's progress (Codex review 2026-10-24), run for real: the server's reading
// page in jsdom, the extension's connect.js against a fake chrome, the page's extension-connect.js, and a clock
// the scenarios move. Usage: node connect_progress.cjs <jsdom> <connect.js> <extension-connect.js> < page.html
const fs = require("fs"), assert = require("assert");
const { JSDOM } = require(process.argv[2]);
const CONNECT = fs.readFileSync(process.argv[3], "utf8");
const PAGE_JS = fs.readFileSync(process.argv[4], "utf8");
// The route's own head (app.py extension_connect): the token and the school's Canvas, which connect.js hands on.
// And which connection this page is (Codex pass 1): a listing sent with this page's token names it as `via`.
const CONN = "c0ffee0123456789";
const PAGE = "<meta name=studybuddy-extension-token content=t><meta name=studybuddy-canvas-origin content='https://x.instructure.com'>"
  + `<meta name=studybuddy-connection content='${CONN}'>` + fs.readFileSync(0, "utf8");
const MIN = 60 * 1000;

function world(store, status = { at: null, classes: [] }) {
  const dom = new JSDOM(PAGE, { url: "https://app.studybuddy.example/canvas/ext/connect", runScripts: "outside-only" });
  const w = dom.window;
  let now = 1_800_000_000_000;
  const timers = [];
  w.Date.now = () => now;
  w.setTimeout = (fn, ms) => { timers.push({ fn, at: now + (ms || 0) }); return timers.length; };
  w.clearTimeout = () => {};
  w.fetch = async () => ({ json: async () => status });
  const listeners = [];
  w.chrome = {
    runtime: { sendMessage: (_msg, cb) => cb({ sendId: "s1", conn: "C" }) },
    storage: {
      local: { get: async (keys) => Object.fromEntries(keys.filter((k) => k in store).map((k) => [k, store[k]])) },
      onChanged: { addListener: (f) => listeners.push(f) },
    },
  };
  const flush = () => new Promise((r) => setTimeout(r, 20));
  const world = {
    w, store,
    root: w.document.documentElement.dataset,
    bar: () => w.document.getElementById("extbar"),
    async start() { w.eval(CONNECT); w.eval(PAGE_JS); await flush(); },
    async set(patch) { Object.assign(store, patch); listeners.forEach((f) => f()); await flush(); },
    async advance(ms) {
      now += ms;
      for (const t of timers.splice(0).filter((t) => t.at <= now)) t.fn();
      timers.push(...[]);
      await flush();
    },
    now: () => now,
  };
  return world;
}

(async () => {
  // 1. A step left behind by a worker Chrome stopped (no heartbeat for over ten minutes) is not a send under way:
  // the page shows the result already there, here the stop before Allow, not a bar that never moves.
  { const t = world({});
    const at = 1_800_000_000_000;
    Object.assign(t.store, { last: { ok: false, kind: "permission", id: "s1", conn: "C" },
                             busy: at - 11 * MIN, step: { pct: 40, label: "Reading class 2 of 5", id: "s2", conn: "C" } });
    await t.start();
    assert.strictEqual(t.root.studybuddyExtLast, "permission", `a stale step hides nothing (saw ${t.root.studybuddyExtLast})`);
    assert.strictEqual(t.root.studybuddyExtPct, undefined, "and draws no bar");
    console.log("1 ok: a stale step is not a send under way"); }

  // 2. A send that goes silent while the page watches: once ten minutes pass with no step, the page lets go of
  // the bar by itself, though nothing in storage changes.
  { const t = world({});
    const at = 1_800_000_000_000;
    Object.assign(t.store, { last: { ok: false, kind: "permission", id: "s1", conn: "C" },
                             busy: at, step: { pct: 40, label: "Reading class 2 of 5", id: "s2", conn: "C" } });
    await t.start();
    assert.strictEqual(t.root.studybuddyExtPct, "40", "a fresh step draws the bar");
    await t.advance(11 * MIN);
    assert.strictEqual(t.root.studybuddyExtPct, undefined, "ten silent minutes and the bar goes");
    assert.strictEqual(t.root.studybuddyExtLast, "permission", "the result underneath shows again");
    console.log("2 ok: a silent send lets go of the bar"); }

  // 3. A second send on the same page starts its own bar: a resend at 2% never shows the first send's 98%.
  { const t = world({});
    const at = 1_800_000_000_000;
    Object.assign(t.store, { busy: at, step: { pct: 98, label: "Finishing", id: "s1", conn: "C" } });
    await t.start();
    assert.strictEqual(t.bar().getAttribute("aria-valuenow"), "98");
    await t.set({ step: null, busy: 0, last: { ok: false, kind: "other", id: "s1", conn: "C" } });
    await t.set({ busy: t.now(), step: { pct: 2, label: "Listing your classes", id: "s3", conn: "C" } });
    assert.strictEqual(t.bar().getAttribute("aria-valuenow"), "2", "the new send's own start");
    console.log("3 ok: each send starts its own bar"); }

  // 4. A retry after the page showed a stop (here the one before Allow) is seen: the page goes back to reading
  // and the bar is on screen, not filled inside a hidden block (Codex pass 2).
  { const t = world({ last: { ok: false, kind: "permission", id: "s1", conn: "C" } });
    await t.start();
    assert.strictEqual(t.w.document.getElementById("extread").dataset.state, "permission", "the stop shows first");
    await t.set({ busy: t.now(), step: { pct: 2, label: "Listing your classes", id: "s2", conn: "C" } });
    const box = t.w.document.getElementById("extread");
    assert.strictEqual(box.dataset.state, "busy", `the page reads again (saw ${box.dataset.state})`);
    let el = t.bar(), visible = true;
    for (; el && el !== box; el = el.parentElement) if (el.hidden) visible = false;
    assert(visible, "the bar and every block around it are shown");
    console.log("4 ok: a retry after a stop is seen"); }

  // 5. The classes are what the student waits for (walk 2026-11-27): a listing this page's own connection sent
  // says Canvas is connected at once, though the extension is still fetching files and has said nothing, and the
  // page takes the student back to setup by itself.
  { const t = world({}, { at: 1, via: CONN, classes: [{ code: "ECO 1010", name: "Principles of Economics" }], files: 0 });
    await t.start();
    const box = t.w.document.getElementById("extread");
    assert.strictEqual(box.dataset.state, "ok", `the classes show as connected (saw ${box.dataset.state})`);
    assert(t.w.document.getElementById("extclasses").textContent.includes("ECO 1010"), "and are listed");
    assert.strictEqual(box.dataset.go, undefined, "it does not leave before the student sees them");
    await t.advance(3000);
    assert.strictEqual(box.dataset.go, "/onboarding", `then goes back to setup (saw ${box.dataset.go})`);
    console.log("5 ok: this connection's classes are connected, and the page goes back to setup"); }

  // 6. A listing another connection sent (an earlier Connect, another browser) is not this one, however recent
  // (Codex pass 1: no clock decides it): the page keeps reading.
  { const t = world({}, { at: 1, via: "0000000000000000", classes: [{ code: "ECO 1010", name: "Principles of Economics" }], files: 3 });
    await t.start();
    assert.strictEqual(t.w.document.getElementById("extread").dataset.state, "busy", "another connection's listing");
    const u = world({}, { at: 1, classes: [{ code: "ECO 1010", name: "Principles of Economics" }], files: 3 });
    await u.start();
    assert.strictEqual(u.w.document.getElementById("extread").dataset.state, "busy", "a listing naming no connection");
    console.log("6 ok: only this connection's listing counts"); }

  // 7. The files the extension goes on fetching never take the success back (Codex pass 1): a step after the
  // classes landed leaves the page connected, and it still goes back to setup.
  { const t = world({}, { at: 1, via: CONN, classes: [{ code: "ECO 1010", name: "Principles of Economics" }], files: 0 });
    await t.start();
    await t.set({ busy: t.now(), step: { pct: 60, label: "Reading slides", id: "s1", conn: "C" } });
    const box = t.w.document.getElementById("extread");
    assert.strictEqual(box.dataset.state, "ok", `a file step leaves it connected (saw ${box.dataset.state})`);
    await t.advance(3000);
    assert.strictEqual(box.dataset.go, "/onboarding", "and it still goes back to setup");
    console.log("7 ok: file progress never undoes connected"); }

  console.log("all scenarios pass");
})().catch((e) => { console.error("FAIL", e.message); process.exit(1); });
