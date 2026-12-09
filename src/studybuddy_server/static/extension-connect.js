// StudyBuddy for Canvas (decision 2026-10-12). Two jobs, both on StudyBuddy's own pages.
// 1. Setup's Connect Canvas step: when this browser has the extension (its content script marks <html>
//    data-studybuddy-extension), "Add StudyBuddy to Chrome" gives way to "Connect".
// 2. The page after Connect: follow the first send. The server says when the listing arrived and what it
//    named (/canvas/ext/status); the extension says how its own send went (<html> data-studybuddy-ext-last).
(function () {
  var root = document.documentElement;

  function swapAddForConnect() {
    if (root.dataset.studybuddyExtension !== "1") return;
    document.querySelectorAll("[data-ext=add]").forEach(function (el) { el.hidden = true; });
    document.querySelectorAll("[data-ext=connect]").forEach(function (el) { el.hidden = false; });
  }
  swapAddForConnect();
  // 3. Connect, opened by the extension at install after the student pressed Add StudyBuddy to Chrome on setup
  //    (decision 2026-11-26): the server marks the form data-auto for that one press, and it goes by itself once the
  //    extension is here, once. No mark, or no extension: the button waits for the student.
  var sent = false;
  function autoConnect() {
    var form = document.querySelector("form[data-auto]");
    if (sent || !form || root.dataset.studybuddyExtension !== "1") return;
    if (!(Date.now() < Number(form.dataset.until))) return;      // the press has run out: the button waits
    sent = true;
    form.submit();
  }
  autoConnect();
  // Chrome may inject the extension's script late (the first page after install): swap when its mark lands.
  new MutationObserver(function () { swapAddForConnect(); autoConnect(); })
    .observe(root, { attributes: true, attributeFilter: ["data-studybuddy-extension"] });

  var box = document.getElementById("extread");
  if (!box) return;
  var started = Date.now();

  function show(state) {
    box.dataset.state = state;
    box.querySelectorAll("[data-when]").forEach(function (el) { el.hidden = el.dataset.when !== state; });
  }

  // How far along the send is (2026-10-24), from the step the extension publishes on <html> (connect.js):
  // the bar fills, never backwards, and names the step. No step yet, or an extension that sends none: no bar.
  var bar = document.getElementById("extbar"), stepText = document.getElementById("extstep"), shown = 0, of = null;
  function progress() {
    if (box.dataset.state === "ok" && box.dataset.connected) return;   // the classes landed: files never undo it
    var pct = parseInt(root.dataset.studybuddyExtPct, 10);
    if (!bar || isNaN(pct)) { if (bar) bar.hidden = true; if (stepText) stepText.textContent = ""; return; }
    // Never backwards within a send; a new send (another step id) starts its own bar (Codex review).
    if (root.dataset.studybuddyExtStepId !== of) { of = root.dataset.studybuddyExtStepId; shown = 0; }
    // A send under way is reading, whatever the page showed before (a retry after a stop, a slow first try): the
    // bar lives in the busy block, so that block comes back (Codex pass 2).
    if (box.dataset.state !== "busy") show("busy");
    shown = Math.max(shown, Math.min(100, pct));
    bar.hidden = false;
    bar.setAttribute("aria-valuenow", String(shown));
    bar.firstElementChild.style.transform = "scaleX(" + (shown / 100) + ")";
    stepText.textContent = root.dataset.studybuddyExtStep || "";
  }
  progress();
  new MutationObserver(progress).observe(root, { attributes: true, attributeFilter: ["data-studybuddy-ext-pct", "data-studybuddy-ext-step", "data-studybuddy-ext-step-id"] });

  function arrived(s) {
    var list = document.getElementById("extclasses");
    list.textContent = "";
    s.classes.forEach(function (c) {
      var li = document.createElement("li");
      var b = document.createElement("b");
      b.textContent = c.code;
      li.appendChild(b);
      li.appendChild(document.createTextNode(" " + c.name));
      list.appendChild(li);
    });
    list.hidden = s.classes.length === 0;
    var files = s.files ? ", and has " + s.files + " of their slides and readings." : ".";
    document.getElementById("extsum").textContent =
      "StudyBuddy found " + s.classes.length + " class" + (s.classes.length === 1 ? "" : "es") + " this term" + files;
    show("ok");
    box.dataset.connected = "1";
    // Then on by itself (walk 2026-11-27): the student has seen the classes, and setup's next step is the chat.
    var go = box.querySelector("[data-go]");
    if (go) setTimeout(function () { box.dataset.go = go.getAttribute("href"); location.assign(go.getAttribute("href")); }, 2500);
  }

  // Which connection this page is: a listing sent with the token it handed over is stamped with it, so its
  // classes mean Canvas is connected, whatever the extension still has to fetch (walk 2026-11-27: the classes
  // landed in 28 seconds, the files took minutes). Never a clock (Codex pass 1).
  var connMeta = document.querySelector("meta[name=studybuddy-connection]");
  var connection = connMeta ? connMeta.content : "";

  function tick() {
    // Whether the extension had said its send finished when this status was asked: an answer to an earlier
    // question can only hold the previous listing (no clock is compared).
    var askedAfterOk = root.dataset.studybuddyExtLast === "ok";
    fetch("/canvas/ext/status", { credentials: "same-origin" }).then(function (r) { return r.json(); }).then(function (s) {
      var last = root.dataset.studybuddyExtLast;
      // Only a send the extension itself says finished, after this page opened (connect.js publishes "ok" for
      // nothing older): the listing lands before the files and the run, and a send this page joined may have
      // listed before the page opened, so the listing's own time is not asked.
      // ...and only from a status asked after that: an answer already on its way holds the previous listing.
      if (askedAfterOk && s.at) return arrived(s);
      if (connection && s.via === connection && s.classes.length) return arrived(s);
      // Still no extension after a few seconds: say so, and keep listening in case it arrives late.
      if (!root.dataset.studybuddyExtension && Date.now() - started > 4000) { show("missing"); return setTimeout(tick, 3000); }
      if (last === "signin") {
        document.getElementById("extcanvas").href = s.canvas || "#";
        show("signin");
      } else if (last === "permission") {
        show("permission");                // waiting on the Allow tab the extension opened (2026-10-24)
      } else if (last && last !== "busy" && last !== "ok") {
        // The extension's own words for this failure (a "base" with no school's Canvas, a Refused school,
        // anything else), when a recent-enough extension sends them; the fixed copy stands for an older one.
        var msg = root.dataset.studybuddyExtLastMessage;
        var extmsg = document.getElementById("extmsg");
        if (msg && extmsg) extmsg.textContent = msg;
        show("other");
      }
      // No word from the extension for five minutes: say so, and keep listening, more slowly.
      var late = Date.now() - started > 5 * 60 * 1000;
      // A send still reporting steps is not slow, only long: its bar stays (2026-10-24).
      if (late && (!last || last === "busy") && !root.dataset.studybuddyExtPct) show("slow");
      setTimeout(tick, late ? 10000 : 2000);
    }).catch(function () { setTimeout(tick, 4000); });
  }
  tick();
})();
