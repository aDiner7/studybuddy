// Run the dashboard's OWN progressive-enhancement script against fake calendar
// data and print what the page ends up showing.
//
// This exists because a whole class of bug was invisible to every check we
// had: the page renders TWICE -- once from data baked in at build time, then
// again in the browser from Google Calendar. Grepping the HTML only ever sees
// the first render. The course codes came back in the second one and three
// separate greps all reported the page was clean.
const fs = require("fs");
const { JSDOM } = require("jsdom");

const [, , pagePath, eventsPath] = process.argv;
const events = JSON.parse(fs.readFileSync(eventsPath, "utf8"));

// A clock the test controls, and a mode with no viewer at all.
//
// The next-class card is the one region that goes wrong by the CLOCK rather
// than by the data, so testing it needs a clock that is not the wall clock.
// OFFLINE drops window.claude entirely, which is the page opened from disk --
// the case where nothing corrects the baked card and the bug was visible.
const OFFLINE = process.env.OFFLINE === "1";
// Offline, but on the page's OWN baked class list rather than a fixture --
// the only way to ask whether the two renderers agree, since agreement is
// only meaningful when both are shown the same timetable.
const KEEP_BAKED = process.env.KEEP_BAKED === "1";
// The viewer's document store, for the Shabbat button. Absent: the viewer
// serves no db and claude.use("db") resolves null. "missing": a store with
// no decision saved yet. Anything else: the JSON body of prefs/study.
const DB_DOC = process.env.DB_DOC;
// Press the button once the page has settled, then read the page again.
const CLICK_SB = process.env.CLICK_SB === "1";
// Press one segment of the study-window control: CLICK_SW=morning|afternoon|evening.
const CLICK_SW = process.env.CLICK_SW;
const dbWrites = [];
let dbBody = null;                         // what the stubbed store holds
const H = 3600000;
let offset = Number(process.env.CLOCK_OFFSET_H || 0) * H;
const tickAt = process.env.TICK_OFFSET_H;

// Interval callbacks are captured rather than run: waiting a real minute in a
// test is not a test, and the question is whether the page re-reads the clock
// at all, not how long it waits before doing so.
const intervals = [];

// The baked class list, swapped for the fixture.
//
// It is REWRITTEN IN THE HTML rather than assigned in beforeParse, because
// the page sets it in an inline script of its own: anything assigned before
// parsing is overwritten a moment later by the real build data, and the test
// then silently measures this term's actual timetable instead of its fixture.
let source = fs.readFileSync(pagePath, "utf8");
if (OFFLINE && !KEEP_BAKED) {
  const baked = JSON.stringify(events
    .filter((e) => (e.start || {}).dateTime)
    .map((e) => ({s: e.start.dateTime, e: (e.end || {}).dateTime,
                  summary: e.summary, location: e.location || ""})));
  const before = source;
  source = source.replace(/window\.CLASS_EVENTS=\[.*?\];/,
                          "window.CLASS_EVENTS=" + baked + ";");
  if (source === before) {
    console.error("no window.CLASS_EVENTS payload in the page");
    process.exit(1);
  }
}

const dom = new JSDOM(source, {
  runScripts: "dangerously",
  beforeParse(window) {
    const RealDate = window.Date;
    function ShiftedDate(...args) {
      return args.length ? new RealDate(...args) : new RealDate(RealDate.now() + offset);
    }
    ShiftedDate.prototype = RealDate.prototype;
    ShiftedDate.now = () => RealDate.now() + offset;
    ShiftedDate.parse = RealDate.parse;
    ShiftedDate.UTC = RealDate.UTC;
    window.Date = ShiftedDate;
    window.setInterval = (fn) => { intervals.push(fn); return intervals.length; };

    if (OFFLINE) return;                       // no window.claude: opened from disk
    // The viewer capability the page asks for. watchTool hands back one data
    // event, which is exactly what a live calendar does on first response.
    //
    // The fixture is filtered to the window the PAGE asked for, exactly as
    // a real calendar would. Handing back every event regardless of the
    // query made the harness more generous than reality: the page queried
    // from today's midnight, so it never saw last Monday's class, while
    // this runner fed it one anyway. The previous-class panel passed here
    // and blanked itself on the real page a second after load.
    const inWindow = (ev, input) => {
      const when = (ev.start || {}).dateTime ||
                   String((ev.start || {}).date || "").slice(0, 10);
      if (!when) return false;
      const t = new Date(when).getTime();
      const lo = input.startTime ? new Date(input.startTime).getTime() : -Infinity;
      const hi = input.endTime ? new Date(input.endTime).getTime() : Infinity;
      return t >= lo && t <= hi;
    };
    // One document, last-writer-wins, snapshot listeners fired on every
    // set -- the slice of the db contract the page uses.
    dbBody = DB_DOC === undefined || DB_DOC === "missing" ? null : JSON.parse(DB_DOC);
    const listeners = [];
    const snap = () => ({ id: "study", exists: dbBody !== null,
                          data: () => (dbBody === null ? undefined : dbBody),
                          metadata: { fromCache: false, hasPendingWrites: false } });
    const db = DB_DOC === undefined ? null : {
      doc: (path) => ({
        path,
        get: () => Promise.resolve(snap()),
        set: (body) => { dbWrites.push({ path, body }); dbBody = body;
                         listeners.forEach((fn) => fn(snap())); return Promise.resolve(); },
        update: (body) => { dbWrites.push({ path, body }); dbBody = { ...dbBody, ...body };
                            listeners.forEach((fn) => fn(snap())); return Promise.resolve(); },
        onSnapshot: (fn) => { listeners.push(fn); fn(snap()); return () => {}; },
      }),
    };
    window.claude = {
      use: (name) => Promise.resolve(name === "mcp" ? {
        watchTool: (_server, _tool, input, handler) => {
          window.__calendarQuery = input;
          handler({ type: "data", result: {
            payload: { events: events.filter((e) => inWindow(e, input)) } } });
        },
      } : name === "db" ? db : null),
    };
  },
});

// The script renders inside a promise callback, so yield to the microtask
// queue before reading the DOM.
setTimeout(() => {
  const doc = dom.window.document;
  if (CLICK_SB) {
    const btn = doc.getElementById("sbbtn");
    if (!btn) { console.error("no #sbbtn to click"); process.exit(1); }
    btn.click();
  }
  if (CLICK_SW) {
    const seg = doc.querySelector(`.swbtn[data-window="${CLICK_SW}"]`);
    if (!seg) { console.error(`no .swbtn for ${CLICK_SW} to click`); process.exit(1); }
    seg.click();
  }
  // A known week painted through the page's own paintWeek(), so a test can
  // hold it against week_rows() in Python for the same seven days.
  if (process.env.WEEK_BASE_JSON) {
    dom.window.paintWeek(JSON.parse(process.env.WEEK_BASE_JSON), new dom.window.Date());
  }
  setTimeout(() => report(doc), 20);
}, 50);

function isHidden(el) {
  if (!el) return true;
  return el.ownerDocument.defaultView.getComputedStyle(el).display === "none";
}

function report(doc) {
  const text = (sel) => Array.from(doc.querySelectorAll(sel)).map(
    (el) => el.textContent.trim());
  const nextName = () => (doc.getElementById("nextname") || {}).textContent || "";
  // The page as it stands after load, then the same page once the clock has
  // moved under it -- an open tab, not a reload.
  const before = nextName();
  let afterTick = before;
  if (tickAt !== undefined) {
    offset = Number(tickAt) * H;
    intervals.forEach((fn) => fn());
    afterTick = nextName();
  }
  console.log(JSON.stringify({
    nextNameBeforeTick: before,
    nextNameAfterTick: afterTick,
    nextName: (doc.getElementById("nextname") || {}).textContent || "",
    nextMeta: (doc.getElementById("nextmeta") || {}).textContent || "",
    today: text("#today .what"),
    // Deadline rows in the Today card: class, text, and the Canvas link.
    todayDue: Array.from(doc.querySelectorAll("#today .crow.drow"), (r) =>
      r.className + " | " + r.textContent.trim() + " | " +
      ((r.querySelector("a.src") || {}).getAttribute
        ? r.querySelector("a.src").getAttribute("href") : "")),
    // The child ORDER of a calendar row, so the live re-render cannot
    // silently rebuild it in the old time/name/room shape.
    todayRowOrder: Array.from(doc.querySelectorAll("#today .crow"),
      (r) => Array.from(r.children, (c) => c.className).join(",")),
    // The class tint on each Today row and each week-grid class chip. The
    // baked render colours the name per course; a live render that drops
    // the inline colour falls back to --ink, which is white in dark mode.
    // Class chips only. A deadline chip is covered by weekDue below, and a
    // study chip is brass by the .chip.study rule, baked and live alike, so
    // it never carried a per-course tint to lose.
    todayTints: Array.from(doc.querySelectorAll("#today .what"),
      (el) => el.getAttribute("style") || ""),
    weekClassTints: Array.from(doc.querySelectorAll("#week .chip:not(.due):not(.study)"),
      (c) => Array.from(c.querySelectorAll("[style]"),
                        (el) => el.getAttribute("style")).join(";")),
    week: text("#week .chip"),
    // Deadline chips specifically, and the day row each landed in -- a chip
    // that renders on the wrong day is worse than one that does not render.
    weekDue: Array.from(doc.querySelectorAll("#week .dayrow"), (r) => Array.from(
      r.querySelectorAll(".chip.due"),
      (c) => r.querySelector(".dname").textContent.trim() + " | " +
             c.textContent.trim())).flat(),
    // Order inside the row: a deadline gates the day, so it leads it.
    // KINDS only (due / study / class): the course class each chip also
    // carries is the week filter's hook, not a kind, and it names a code.
    weekRowKinds: Array.from(doc.querySelectorAll("#week .dayrow"),
      (r) => Array.from(r.querySelectorAll(".chip"),
                        (c) => Array.from(c.classList)
                                 .filter((k) => !k.startsWith("c-")).join(" "))
                  .join(",")),
    due: text("#due .what"),
    // The link out to Canvas, AFTER the live pass has rebuilt the rows --
    // it is rendered twice (Python and JS) and only the second survives.
    dueLinks: Array.from(doc.querySelectorAll("#due .row .src"),
                         function (a) { return a.getAttribute("href"); }),
    // The due list is FILTERED by class, so what matters is not only
    // that a row rendered but that it carries the course class the
    // tab rules hide on, sits inside .list where those rules reach,
    // and is counted in the tab the reader clicks.
    dueClasses: Array.from(doc.querySelectorAll("#due .row"),
      (r) => r.className),
    // The spelled countdown on each urgent row -- the non-colour cue, and
    // the only part of the red block a text assertion can see.
    dueCountdowns: Array.from(doc.querySelectorAll("#due .row .cd"),
      (c) => c.textContent.trim()),
    dueInList: Array.from(doc.querySelectorAll("#due .list > .row")).length,
    // The "needs you to begin" line under a deadline that waits on Ari.
    dueNeeds: Array.from(doc.querySelectorAll("#due .row .needs"),
      (n) => n.textContent.trim()),
    // One-tap chat links into claude.ai, prefilled with the assignment.
    dueChat: Array.from(doc.querySelectorAll('#due .row a[href^="https://claude.ai/code?repo="]'),
      (a) => a.getAttribute("href")),
    dueApp: Array.from(doc.querySelectorAll('#due .row a[data-app]'),
      (a) => a.getAttribute("data-app")),
    dueTabbar: doc.querySelectorAll("#due .tabbar").length,
    // Inside .list only: the "drafts, not submissions" footer is a note
    // too, and must not be able to satisfy "the card never goes blank".
    dueNote: Array.from(doc.querySelectorAll("#due .list .note"),
      (n) => n.textContent.trim()).join(" ").slice(0, 60),
    // The draft state, AFTER the live pass: the Doc/workbook links, the
    // `Draft ready` marks, the footer, and each row's HTML for parity.
    dueDrafts: Array.from(doc.querySelectorAll("#due .row a.draft"),
      (a) => a.getAttribute("href")),
    dueDrafted: text("#due .row .drafted"),
    dueFooter: text("#due > .note.drafts").join(" "),
    dueRowsHTML: Array.from(doc.querySelectorAll("#due .row"),
      (r) => r.outerHTML),
    dueCounts: Array.from(doc.querySelectorAll("#due .tabbar .tab"),
      (t) => t.textContent.trim()),
    liveNote: (doc.getElementById("live") || {}).textContent || "",
    // What the page ASKED the calendar for. A window that does not reach
    // back cannot answer "what was the last class of this subject".
    calendarQuery: dom.window.__calendarQuery || null,
    pvLabel: (doc.getElementById("pvlabel") || {}).textContent || "",
    pvBody: (doc.getElementById("pvbody") || {}).textContent || "",
    pages: Array.from(doc.querySelectorAll("section[data-page]"),
                      (el) => el.dataset.page),
    navButtons: Array.from(doc.querySelectorAll(".pgbtn"),
                           (el) => el.textContent.trim()),
    // The Shabbat button: hidden until the viewer's store answers, then a
    // real control whose state is the saved decision, not the baked one.
    // Rendered visibility, not the attribute: a display rule on the element
    // beat the hidden attribute on the offline page once.
    sbHidden: isHidden(doc.getElementById("sbbtn")),
    sbPressed: (doc.getElementById("sbbtn") || {}).getAttribute
      ? doc.getElementById("sbbtn").getAttribute("aria-pressed") : null,
    sbText: (doc.getElementById("sbbtn") || {}).textContent || "",
    sbWrites: dbWrites,
    dbBody,                                // what the store holds after the run
    // The study-window control: hidden with the button, and exactly one
    // segment pressed -- the saved window, or the baked one.
    swHidden: isHidden(doc.getElementById("swctl")),
    swPressed: Array.from(doc.querySelectorAll('.swbtn[aria-pressed="true"]'),
                          (b) => b.dataset.window),
    sbCount: Array.from(doc.querySelectorAll(".sbnum"), (n) => n.textContent.trim()).join(""),
    sbStance: Array.from(doc.querySelectorAll(".sbwhy"), (n) => n.textContent.trim()).join(""),
    studyChips: text("#week .chip.study"),
    // A run of free days is one row; data-days lists the days it stands for.
    weekRuns: Array.from(doc.querySelectorAll("#week .dayrow.free[data-days]"),
      (r) => r.dataset.days),
    weekRows: doc.querySelectorAll("#week .dayrow").length,
    // The days each FREE row stands for: a day with a study block on it
    // must not be among them.
    weekFree: Array.from(doc.querySelectorAll("#week .dayrow.free"),
      (r) => r.dataset.days || r.dataset.day),
    // The shape of every week row, for the baked-vs-live parity test. Only
    // when that test asked for it: the bodies carry course classes, and the
    // no-codes test reads every extractor.
    weekShape: !process.env.WEEK_BASE_JSON ? [] :
      Array.from(doc.querySelectorAll("#week .dayrow"), (r) => [
      r.className, r.dataset.day, r.dataset.days || "",
      r.querySelector(".dname").textContent, r.querySelector(".dlist").innerHTML]),
  }, null, 1));
}
