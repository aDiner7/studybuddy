// A script error on the dashboard is reported to StudyBuddy with its place and the
// browser's own message, never anything from the page (pulse.py). First, so
// it hears the blocks below; five a page, so a loop does not flood.
(function () {
  var sent = 0;
  function report(message, source, line, col) {
    var field = document.querySelector("footer.foot input[name=csrf]"), csrf = field && field.value;
    if (!csrf || !message || sent >= 5) return;
    sent += 1;
    var on = document.querySelector("input.pgin:checked");
    try {
      fetch("/client-error", { method: "POST", credentials: "same-origin", keepalive: true,
        headers: { "X-CSRF": csrf, "Content-Type": "application/json" },
        body: JSON.stringify({ message: String(message), source: source || "", line: line, col: col,
                               tab: on ? on.id.replace("pg-", "") : "" }) }).catch(function () {});
    } catch (e) {}
  }
  addEventListener("error", function (e) { report(e.message, e.filename, e.lineno, e.colno); });
  addEventListener("unhandledrejection", function (e) {
    var r = e.reason; report(r && (r.stack ? String(r.name) + ": " + r.message : r), "", null, null);
  });
})();
// Motion (decision 2026-09-29, from transitions.dev): the helpers the blocks
// below share. Nothing moves for a student who asked for less motion.
window.studybuddyMotion = (function () {
  function still() { return !window.matchMedia || matchMedia("(prefers-reduced-motion: reduce)").matches; }
  // A label changes in place, at once: on a button pressed often a word
  // that waits reads as lag (Ari, 2026-09-29). The span stays so callers
  // that read or set the text keep working.
  function swap(el, text) {
    var s = el.querySelector(":scope>.tswap");
    if (!s) { s = document.createElement("span"); s.className = "tswap"; el.textContent = ""; el.appendChild(s); }
    s.textContent = text;
  }
  function shake(el) {
    if (still()) return;
    el.classList.remove("tshake"); void el.offsetWidth; el.classList.add("tshake");
    el.addEventListener("animationend", function () { el.classList.remove("tshake"); }, { once: true });
  }
  return { still: still, swap: swap, shake: shake };
})();
// Instant theme on the Settings card, and text size when the slider is let go; the form still saves them.
(function () {
  var root = document.documentElement;
  // The connector handoff page: navigate to the client's callback at once.
  var next = root.getAttribute("data-next");
  if (next) { location.replace(next); return; }
  var size = document.querySelector("input[name=text_size]");
  // On release, not while it is dragged (Ari, 2026-10-01): the Settings card is 44rem wide, so a
  // new size mid-drag moved the slider out from under the pointer.
  if (size) size.addEventListener("change", function () { root.setAttribute("data-type", String(size.value)); });
})();
(function () {
  // The setup page's copy buttons: the text of the sibling code or pre.
  document.addEventListener("click", function (e) {
    var b = e.target.closest("button[data-copy]");
    if (!b) return;
    var t = b.parentNode.querySelector("code,pre"), was = b.textContent, words = t ? t.textContent : "";
    if (b._was == null) b._was = was;           // a second click inside the 1.6 s must not keep "Copied"
    var done = function () {
      window.studybuddyMotion.swap(b, "Copied"); b.classList.add("did");
      clearTimeout(b._back);
      b._back = setTimeout(function () { window.studybuddyMotion.swap(b, b._was); b.classList.remove("did"); }, 1600);
    };
    // Inside the click first, as [data-copies] does: the page inside ChatGPT may not write the clipboard
    // (two "Write permission denied" page errors, 2026-10-10), and a selection copy still works there.
    var a = document.createElement("textarea"), copied = false;
    a.value = words; a.setAttribute("readonly", ""); a.style.position = "fixed"; a.style.opacity = "0";
    document.body.appendChild(a); a.select();
    try { copied = document.execCommand("copy"); } catch (err) { copied = false; }
    document.body.removeChild(a);
    if (copied) return done();
    // Refused both ways (STUDYBUDDY-SERVER-7): select the text to copy by hand.
    var byHand = function () { if (t) getSelection().selectAllChildren(t); };
    if (navigator.clipboard) navigator.clipboard.writeText(words).then(done, byHand); else byHand();
  });
})();
(function () {
  // A link that also copies its words (set me up, 2026-10-03), then opens as a link does, or a
  // button that only copies (the words to paste beside a file, 2026-10-04). The copy is the
  // synchronous one, inside the click: once the new tab takes focus a clipboard write is
  // refused (live, 2026-09-16).
  document.addEventListener("click", function (e) {
    var a = e.target.closest("[data-copies]");
    if (!a) return;
    var t = document.createElement("textarea"), copied = false;
    t.value = a.getAttribute("data-copies"); t.setAttribute("readonly", "");
    t.style.position = "fixed"; t.style.opacity = "0";
    document.body.appendChild(t); t.select();
    try { copied = document.execCommand("copy"); } catch (err) { copied = false; }
    document.body.removeChild(t);
    if (!copied && navigator.clipboard) navigator.clipboard.writeText(a.getAttribute("data-copies")).catch(function () {});
    // The step has no copy box since 2026-11-24, so a refused copy would open the chat with nothing to paste
    // (Codex gate pass 4 P2): the first press then shows the words, selected, under the link and stays on the page;
    // the next press opens as a link does.
    if (!copied && a.tagName === "A" && !a._shown) {
      e.preventDefault();
      a._shown = true;
      var box = document.createElement("p"), code = document.createElement("code");
      box.className = "copyhand"; code.textContent = a.getAttribute("data-copies"); box.appendChild(code);
      var host = a.closest("p") || a;
      host.parentNode.insertBefore(box, host.nextSibling);
      try { getSelection().selectAllChildren(code); } catch (err) { /* selection is a convenience */ }
      return;
    }
    if (a.tagName !== "BUTTON") return;
    if (a._was == null) a._was = a.textContent;
    window.studybuddyMotion.swap(a, "Copied"); a.classList.add("did");
    clearTimeout(a._back);
    a._back = setTimeout(function () { window.studybuddyMotion.swap(a, a._was); a.classList.remove("did"); }, 1600);
  });
})();
(function () {
  // The setup page's token field (decision 2026-09-16): a paste is the
  // whole gesture, so it submits. Typing still needs Enter or the button.
  document.addEventListener("paste", function (e) {
    var f = e.target;
    if (!f.matches || !f.matches("form.tokenform input[name=token]") || !f.form) return;
    setTimeout(function () { if (f.value.trim()) f.form.requestSubmit(); }, 0);
  });
})();
(function () {
  // Add to Google Calendar opens Google in a new tab, and this one comes
  // back showing the feed made (2026-09-25). The tab is opened inside the
  // click, before the fetch: one opened after it is a popup Safari blocks.
  // No tab (the desktop app's pane, some in-app browsers) and Google loads
  // here, as the form did; the fetch failing, the form posts as it always
  // did. The page after the Canvas paste is a POST's answer, so it goes to
  // the setup page rather than reloading.
  document.addEventListener("submit", function (e) {
    var f = e.target;
    if (!f.matches || !f.matches("form[data-feed-tab]")) return;
    e.preventDefault();
    var w = window.open("", "_blank");
    fetch(f.action, {method: "POST", body: new URLSearchParams(new FormData(f)),
                     headers: {Accept: "application/json"}, credentials: "same-origin"})
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (d) {
        if (!w) { location.assign(d.url); return; }
        w.opener = null; w.location = d.url;
        if (location.pathname === "/onboarding/canvas") location.assign("/onboarding"); else location.reload();
      })
      .catch(function () { if (w) w.close(); f.submit(); });
  });
})();
(function () {
  // The setup page's agent menu: a change shows that agent's steps in place
  // and saves the choice behind them (2026-09-25: a posted form brought the
  // page back jumped). The save failing, the form posts as it always did.
  document.addEventListener("change", function (e) {
    var sel = e.target;
    if (!sel.matches || !sel.matches("select[data-pick-agent]") || !sel.form) return;
    var blocks = document.querySelectorAll("div.agent[data-agent]");
    for (var i = 0; i < blocks.length; i++) blocks[i].hidden = blocks[i].getAttribute("data-agent") !== sel.value;
    var none = document.querySelector("[data-agent-none]");
    if (none) none.hidden = true;
    // Only the chosen agent's clip runs.
    var clips = document.querySelectorAll("div.agent[data-agent] .clipbox video");
    for (var j = 0; j < clips.length; j++) {
      if (clips[j].closest("[hidden]")) clips[j].pause();
      else if (clips[j].autoplay) { var p = clips[j].play(); if (p && p.catch) p.catch(function () {}); }
    }
    var f = sel.form;
    fetch(f.action, {method: "POST", body: new URLSearchParams(new FormData(f)), credentials: "same-origin",
                     redirect: "manual"})
      .then(function (r) { if (r.type !== "opaqueredirect" && !r.ok) throw new Error(r.status); })
      .catch(function () { f.submit(); });
  });
})();
(function () {
  // The mail count under the picture: the report is a closed fold, so the
  // tap opens it before the jump.
  document.addEventListener("click", function (e) {
    var a = e.target.closest("a.act[href='#mail']");
    if (!a) return;
    var d = document.querySelector("#mail details");
    if (d) d.open = true;
  });
})();
(function () {
  // The tabs: the radio switches the sections; keep the address and the
  // aria-current in step so a reload or a shared link lands on the same tab.
  // On the class page the address names the tab (?tab=quizzes), and the
  // class picked is the current nav item (decision 2026-09-29).
  function sync() {
    var pg = document.querySelector("input.pgin:checked");
    if (!pg) return;
    var tab = pg.id.slice(3), cl = document.querySelector("input[name=cl]:checked");
    // All classes is Assignments alone, whatever tab was last open, so the address says so.
    if (tab === "classes" && cl && cl.id === "cl-all") tab = "assignments";
    else if (tab === "classes") {
      var f = document.querySelector("input[name=clf]:checked");
      if (f) tab = f.id.slice(4);
    }
    history.replaceState(null, "", "/?tab=" + tab);
    var labels = document.querySelectorAll("label.pgbtn");
    for (var k = 0; k < labels.length; k++) {
      var l = labels[k], on = l.classList.contains("rcl")
        ? pg.id === "pg-classes" && !!cl && l.classList.contains("k" + cl.id.slice(3))
        : l.classList.contains("clsbtn") ? pg.id === "pg-classes" && !!cl && cl.id !== "cl-all"
        : l.getAttribute("for") === pg.id;
      if (on) l.setAttribute("aria-current", "page"); else l.removeAttribute("aria-current");
    }
  }
  document.addEventListener("change", function (e) {
    var t = e.target;
    if (!t.classList) return;
    if (t.classList.contains("pgin")) window.scrollTo(0, 0);
    if (t.classList.contains("pgin") || t.name === "clf" || t.name === "cl") sync();
  });
})();
(function () {
  // The setup page while a run is open or the agent has not called (page map
  // 2026-10-07): every 20 s it asks /stamp/setup and reloads only when the
  // answer differs from the key it was drawn with. It was a meta refresh, and a
  // screen reader started over at each one. Never while a field has focus, so
  // the questions beside a queued run are not lost half typed. The page after
  // the Canvas paste is a POST's answer: it goes to the setup page instead.
  var main = document.querySelector("main[data-watch]");
  if (!main) return;
  var seen = main.getAttribute("data-watch"), busy = false;
  // Asked again when the answer comes back (Codex, 2026-10-08): a field focused,
  // or the tab hidden, while it was on its way waits for the next tick.
  function away() {
    var a = document.activeElement;
    return document.hidden || (a && /^(INPUT|SELECT|TEXTAREA)$/.test(a.tagName));
  }
  function check() {
    if (busy || away()) return;
    busy = true;
    fetch("/stamp/setup", { cache: "no-store", credentials: "same-origin" }).then(function (r) {
      return r.ok ? r.text() : seen;
    }).then(function (now) {
      busy = false;
      if (!now || now === seen || away()) return;
      if (location.pathname === "/onboarding/canvas") location.assign("/onboarding"); else location.reload();
    }, function () { busy = false; });
  }
  setInterval(check, 20000);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) check(); });
})();
(function () {
  // A tab left open shows the run it was rendered after. Every five minutes,
  // and whenever the tab comes back into view, ask the server for its stamp
  // and reload when the data has moved since this page was built. Never
  // while a form field has focus: a half-edited Settings form is not lost.
  var seen = document.body && document.body.getAttribute("data-stamp");
  if (seen === null || seen === undefined) return;
  var busy = false;
  function check() {
    if (busy || document.hidden) return;
    var a = document.activeElement;
    if (a && /^(INPUT|SELECT|TEXTAREA)$/.test(a.tagName)) return;
    busy = true;
    fetch("/stamp", { cache: "no-store", credentials: "same-origin" }).then(function (r) {
      return r.ok ? r.text() : seen;
    }).then(function (now) {
      busy = false;
      if (now && now !== seen) location.reload();
    }, function () { busy = false; });
  }
  setInterval(check, 5 * 60 * 1000);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) check(); });
})();
(function () {
  // The Classes reader: the notes are fetched the first time a chapter
  // opens, so the page carries the library, not every chapter's text.
  // Until they come, a skeleton of lines holds the place (the text stays
  // the words for a page without script); they fade in.
  var SKEL = "<div class=skel role=status aria-label='Loading the notes'><i></i><i></i><i></i><i></i></div>";
  document.querySelectorAll(".nbody[data-src], .qs[data-src]").forEach(function (b) { b.innerHTML = SKEL; });
  function fill(box, html) {
    box.innerHTML = html;
  }
  document.addEventListener("toggle", function (e) {
    var d = e.target;
    if (!d.open || !d.classList || !d.classList.contains("rdr")) return;
    var box = d.querySelector(".nbody[data-src], .qs[data-src]");
    if (!box) return;
    var src = box.getAttribute("data-src");
    box.removeAttribute("data-src");
    fetch(src, { credentials: "same-origin" }).then(function (r) {
      if (!r.ok) throw new Error(String(r.status));
      return r.text();
    }).then(function (html) { fill(box, html); }, function () {
      fill(box, "<p class=dim>The notes could not be loaded. Reload the page and try again.</p>");
    });
  }, true);
})();
(function () {
  // The theme control on Settings: the page changes at once; the form's
  // save is what keeps it (Ari, 2026-09-14: the switch left the header).
  // Page-wide: the radios sit in Appearance, tied to #prefs by form=, not inside it (2026-09-29).
  // Three radios, a segmented control, since 2026-09-29.
  document.querySelectorAll("input[name=theme]").forEach(function (r) {
    r.addEventListener("change", function () {
      if (r.value === "system") document.documentElement.removeAttribute("data-theme");
      else document.documentElement.setAttribute("data-theme", r.value);
    });
  });
})();
(function () {
  // The ask box (decision 2026-09-16, ask the agent from every page): the
  // nav's ask button opens it; a task button (Ask on School mail) opens it
  // with the task in the field,
  // so the student sees what is handed over before it goes. Escape or a
  // click elsewhere closes it.
  function parts() {
    var box = document.getElementById("askbox"), btn = document.querySelector(".askbtn");
    return box && btn ? {box: box, btn: btn} : null;
  }
  function open(p, text) {
    p.box.hidden = false; p.btn.setAttribute("aria-expanded", "true");
    var q = p.box.querySelector("input[name=q]");
    if (!q) return;
    if (text != null) q.value = text;
    q.focus();
  }
  function close(p) {
    p.box.hidden = true; p.btn.setAttribute("aria-expanded", "false");
    var f = p.box.querySelector("form.chat");
    if (f) once(f, "");                               // a task's own agent lasts until the box closes
  }
  // A task's own agent, and the send button says where it goes (Codex
  // pass 3, 2026-09-28): an edited question still goes there until closed.
  var NAMES = {claude: "Claude", chatgpt: "ChatGPT"};
  // The send button's own label, kept before a send or a task can change
  // it (Codex pass 4: a close inside the copy message saved that message).
  document.querySelectorAll("form.chat button").forEach(function (b) { b.setAttribute("data-label", b.textContent); });
  function once(f, agent) {
    var b = f.querySelector("button");
    f.setAttribute("data-once", agent);
    b.textContent = NAMES[agent] ? "Send to " + NAMES[agent] : b.getAttribute("data-label");
  }
  document.addEventListener("click", function (e) {
    var p = parts();
    if (!p) return;
    var t = e.target.closest("button.ask[data-task]");
    if (t) {
      // A task button may name its own agent: the next send goes there, once.
      var f = p.box.querySelector("form.chat");
      if (f) once(f, t.getAttribute("data-agent") || "");
      open(p, t.getAttribute("data-task")); return;
    }
    if (e.target.closest(".askbtn")) { p.box.hidden ? open(p) : close(p); return; }
    // The window on a page in Claude or ChatGPT (claude-ask.js) is not modal: a click on the page leaves it open.
    if (!p.box.hidden && !p.box.classList.contains("btw") && !e.target.closest("#askbox")) close(p);
  });
  document.addEventListener("keydown", function (e) {
    var p = parts();
    if (e.key === "Escape" && p && !p.box.hidden) close(p);
  });
})();
(function () {
  // The ask box's hand-off: the text goes to the agent the student chose,
  // prefixed so it reaches for the StudyBuddy connector. Claude and ChatGPT
  // open a chat with the prompt in the box, nothing sent. The
  // CSP's form-action keeps the form on this page, so the hand-off is
  // here, not in the form's action.
  var LINKS = {claude: "https://claude.ai/new?q=", chatgpt: "https://chatgpt.com/?q="};
  document.addEventListener("submit", function (e) {
    var f = e.target.closest("form.chat");
    if (!f) return;
    e.preventDefault();
    var q = (f.q.value || "").trim();
    if (!q) { window.studybuddyMotion.shake(f.q); f.q.focus(); return; }
    // A task's own agent holds until the box closes (Codex pass 2, 2026-09-28).
    var task = "Using my StudyBuddy connector: " + q, agent = f.getAttribute("data-once") || f.getAttribute("data-agent");
    window.open((LINKS[agent] || LINKS.claude) + encodeURIComponent(task), "_blank", "noopener");
  });
})();
(function () {
  // A "review" link on Today's Weekend review opens the Review tab AND
  // its Quizzes folder AND its class rail set to that course: a label
  // reaches one control, so the others, named in data-rail, are checked here.
  // A class's tabs are a pill bar (decision 2026-09-30), a dropdown on a
  // phone. Where the bar is narrower than its pills, the open tab's pill is
  // brought into the bar's view, on load and when another is picked. Only
  // the bar scrolls, never the page.
  function showTab() {
    var r = document.querySelector(".foldin:checked"), l = r && document.querySelector(".ftabs label[for='" + r.id + "']");
    var bar = l && l.parentNode;
    if (!bar || !bar.clientWidth) return;
    if (l.offsetLeft < bar.scrollLeft || l.offsetLeft + l.offsetWidth > bar.scrollLeft + bar.clientWidth) bar.scrollLeft = Math.max(0, l.offsetLeft - 12);
  }
  document.addEventListener("change", function (e) { if (e.target.matches && e.target.matches(".foldin,.railin,.pgin")) showTab(); });
  showTab();

  document.addEventListener("click", function (e) {
    var l = e.target.closest("label[data-rail]");
    if (!l) return;
    var ids = l.getAttribute("data-rail").split(/\s+/);
    for (var i = 0; i < ids.length; i++) {
      var r = ids[i] && document.getElementById(ids[i]);
      if (r) { r.checked = true; r.dispatchEvent(new Event("change", { bubbles: true })); }
    }
  });
})();
(function () {
  // The chosen pill slides (decision 2026-09-30, after transitions.dev's
  // sliding tabs): one .slide in each bar, sized to the chosen label. It
  // moves only on a pick; on load, on a resize and when a bar comes into
  // view it is put in place at once. The stylesheet holds the 150 ms and
  // drops it for a student who asked for less motion. Registered after the
  // tabs' own listener, so aria-current is already in step when this reads it.
  var BARS = ".ibf,.seg,.ftabs,.tabs", bars = document.querySelectorAll(BARS);
  function place(bar, go) {
    var ls = bar.querySelectorAll(":scope>label"), s = bar._slide, nav = bar.classList.contains("tabs"), on = null;
    for (var i = 0; i < ls.length && !on; i++) {
      if (ls[i].offsetWidth && (nav ? ls[i].hasAttribute("aria-current") : ls[i].control && ls[i].control.checked)) on = ls[i];
    }
    var at = on ? [on.offsetLeft, on.offsetTop, on.offsetWidth, on.offsetHeight].join() : "";
    if (at === bar._at) return;                       // a resize that moved nothing leaves a slide under way alone
    s.classList.toggle("go", !!(go && on && bar._at));
    bar._at = at;
    bar.classList.toggle("sliding", !!on);
    if (!on) return;
    s.style.transform = "translate(" + on.offsetLeft + "px," + on.offsetTop + "px)";
    s.style.width = on.offsetWidth + "px";
    s.style.height = on.offsetHeight + "px";
  }
  var ro = window.ResizeObserver && new ResizeObserver(function (es) {
    for (var i = 0; i < es.length; i++) place(es[i].target.closest(BARS));
  });
  bars.forEach(function (bar) {
    var s = bar._slide = document.createElement("span");
    s.className = "slide"; s.setAttribute("aria-hidden", "true");
    bar.insertBefore(s, bar.firstChild);
    place(bar);
    if (ro) { ro.observe(bar); bar.querySelectorAll(":scope>label").forEach(function (l) { ro.observe(l); }); }
  });
  document.addEventListener("change", function () { bars.forEach(function (bar) { place(bar, true); }); });
})();
(function () {
  // The class menu, the Settings menu on a phone and the feedback box: a pick closes them,
  // so does a tap outside. The buttons and the labels work without this;
  // only the closing is script.
  function shut(except) {
    var open = document.querySelectorAll("input.openin:checked");
    for (var i = 0; i < open.length; i++) if (open[i] !== except) open[i].checked = false;
  }
  document.addEventListener("change", function (e) {
    var t = e.target;
    if (t.classList && (t.classList.contains("railin") || t.classList.contains("pgin"))) shut();
    else if (t.classList && t.classList.contains("openin") && t.checked) shut(t);
  });
  // Escape closes them too; out of the feedback box, focus goes back to its
  // toggle rather than the page, and a word being composed is left alone.
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape" || e.isComposing) return;
    var say = document.getElementById("say"), a = document.activeElement;
    var inBox = say && say.checked && a && a.closest && a.closest(".saybox");
    shut();
    if (inBox) say.focus();
  });
  document.addEventListener("click", function (e) {
    if (!e.target.closest(".openin,.menubtn,.menu,.saybox,.clsbtn,.clpanel,.fcur")) shut();   // a label click also clicks its box
  });
})();
// The setup clip: a Pause button (WCAG 2.2.2), and still on its first frame for a
// student who asked for less motion.
(function () {
  var still = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  document.querySelectorAll(".clipbox").forEach(function (box) {
    var v = box.querySelector("video"), b = box.querySelector(".clipctl");
    if (!v || !b) return;
    function show() { b.textContent = v.paused ? "Play clip" : "Pause clip"; }
    if (still) v.removeAttribute("autoplay");
    if (still || v.closest("[hidden]")) v.pause();
    v.addEventListener("play", show);
    v.addEventListener("pause", show);
    b.addEventListener("click", function () {
      if (!v.paused) { v.pause(); return; }
      var p = v.play();
      if (p && p.catch) p.catch(function () {});
    });
    b.hidden = false;
    show();
  });
})();
(function () {
  // The rest of the motion (decision 2026-09-29): the switch, Done on a
  // mail line, the Canvas token refused, and the current tab's mark.
  var M = window.studybuddyMotion;
  // The switch bounces only once touched, so a page does not open bouncing.
  document.addEventListener("change", function (e) {
    if (e.target.matches && e.target.matches("input[role=switch]")) e.target.classList.add("moved");
  });
  // A refused Canvas token shakes the field it came from.
  var bad = document.querySelector("form.tokenform ~ p[role=alert], form.tokenform p[role=alert]");
  var field = bad && document.querySelector("form.tokenform input[name=token]");
  if (field) M.shake(field);
  // Done on a mail line: the line is marked here and a check draws where the
  // button was, then the line folds away and the count drops. The save
  // failing, the form posts as it always did. A status line, there from the
  // start so a screen reader is listening, says it was done.
  var status = null;
  if (document.querySelector("form.mdone")) {
    status = document.createElement("p"); status.className = "mstatus"; status.setAttribute("role", "status");
    document.body.appendChild(status);
  }
  var CHECK = "<span class=tcheck role=img aria-label=Done><svg viewBox='0 0 16 16'><path d='M3 8.5l3.2 3L13 4.5'/></svg></span>";
  // The count in the line's own header, where a section has one, one fewer,
  // and its other messages' line too when it is one of those. So do the
  // Inbox's All tab and the line's own source tab (the Inbox is a dense
  // list, 2026-09-30). Another section's count is never touched.
  function recount(row) {
    var rest = row && row.closest("details.mrest"), sec = row && row.closest("section"), src = row && row.getAttribute("data-src");
    [rest && rest.querySelector(":scope>summary"), sec && sec.querySelector(".shead span"),
     src && sec && sec.querySelector("label[for=ibf-all] b"), src && sec && sec.querySelector("label[for=ibf-" + src + "] b")].forEach(function (line) {
      if (line) line.textContent = line.textContent.replace(/\d+/, function (n) { return String(Math.max(0, +n - 1)); });
    });
  }
  // A done line fades and goes.
  function fold(row) {
    if (M.still()) { row.remove(); return; }
    row.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 150, easing: "ease-out", fill: "forwards" }).onfinish = function () { row.remove(); };
  }
  function down() {
    document.querySelectorAll(".pgbtn[for=pg-inbox] .badge").forEach(function (b) {     // Assignments has a badge of its own
      var n = Math.max(0, (parseInt(b.textContent, 10) || 0) - 1);
      if (!n) {
        var a = !M.still() && b.animate([{ opacity: 1, transform: "none" }, { opacity: 0, transform: "scale(.6)" }],
                                        { duration: 180, easing: "cubic-bezier(.4,0,.2,1)" });
        if (a) a.onfinish = function () { b.remove(); }; else b.remove();
        return;
      }
      b.textContent = String(n); b.setAttribute("aria-label", n + " to read");
      if (!M.still()) b.animate([{ opacity: 0, transform: "translateY(4px)" }, { opacity: 1, transform: "none" }],
                                { duration: 200, easing: "cubic-bezier(.22,1,.36,1)" });
    });
  }
  document.addEventListener("submit", function (e) {
    var f = e.target;
    if (!f.matches || !f.matches("form.mdone")) return;
    e.preventDefault();
    var btn = f.querySelector("button"), row0 = f.closest(".row");
    // Where the keyboard goes when this line leaves: the next line's Done, or
    // the Inbox heading (Codex review: the focused button vanished).
    var held = function () { var a = document.activeElement; return !a || a === document.body || (row0 && row0.contains(a)); };
    var next = function () {
      var rows = row0 && row0.parentNode ? row0.parentNode.querySelectorAll(":scope>.row form.mdone button") : [], before = null;
      for (var i = 0; i < rows.length; i++) {
        if (row0.contains(rows[i])) continue;
        if (row0.compareDocumentPosition(rows[i]) & Node.DOCUMENT_POSITION_FOLLOWING) return rows[i];
        before = rows[i];
      }
      // No other line: the section's own fold or first control, on whichever tab this is.
      var sec = row0 && row0.closest("section");
      return before || (sec && sec.querySelector("details.mfold>summary, a[href], button:not([aria-disabled])"));
    };
    if (f._sent) return;
    // The same message can show on Today and on the Inbox tab (review pass 4):
    // it is one message, so its copies are marked with it and count down once.
    var keyIn = f.querySelector("input[name=key],input[name=id]"), key = keyIn ? f.getAttribute("action") + " " + keyIn.value : "";
    var twins = Array.prototype.filter.call(document.querySelectorAll("form.mdone"), function (g) {
      var k = g.querySelector("input[name=key],input[name=id]");
      return g !== f && k && key && g.getAttribute("action") + " " + k.value === key;
    });
    [f].concat(twins).forEach(function (g) {
      g._sent = true;
      var b = g.querySelector("button");
      if (b) b.setAttribute("aria-disabled", "true");      // not disabled: that drops the focus at once
    });
    fetch(f.action, {method: "POST", body: new URLSearchParams(new FormData(f)), credentials: "same-origin", redirect: "manual"})
      .then(function (r) { if (r.type !== "opaqueredirect" && !r.ok) throw new Error(r.status); })
      // Only a failed save posts the form; a slip after the check is drawn must not post it emptied.
      .then(function () {
        var row = row0;
        // The rail's Inbox number counts every line with Done
        // (dashboard._inbox_count): one gone, it counts down in place
        // instead of waiting for a reload.
        down();
        // The keyboard moves on before the button goes, never through the page
        // (review pass 2: focus fell to body for the second the line folded).
        var go = held() && next();
        if (go) go.focus();
        // Emptied first, so a second Done is announced again.
        if (status) { status.textContent = ""; clearTimeout(status._t); status._t = setTimeout(function () { status.textContent = "Marked done."; }, 120); }
        f.innerHTML = CHECK;
        recount(row);
        if (row) setTimeout(function () { fold(row); }, M.still() ? 400 : 700);
        twins.forEach(function (g) {
          var r = g.closest(".row");
          g.innerHTML = CHECK;
          recount(r);
          if (r) setTimeout(function () { fold(r); }, M.still() ? 400 : 700);
        });
      }, function () { f.submit(); });
  });
})();
(function () {
  // Settings on a phone: the way back is a link for a page without script;
  // with it, the list comes back in place, without a reload.
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a.stback"), home = document.getElementById("st-home");
    if (!a || !home || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button) return;
    var sec = a.closest("section[id]"), from = sec && document.getElementById("st-" + sec.id);
    e.preventDefault();
    home.checked = true;
    home.dispatchEvent(new Event("change", { bubbles: true }));
    history.replaceState(null, "", "/?tab=settings");
    // The keyboard comes back to the category it left, in the list.
    if (from) from.focus();
  });
  // On a phone the list, and the radio holding the focus, hide as a category
  // opens: the keyboard goes to the category's title (Codex, 2026-09-29).
  document.addEventListener("change", function (e) {
    if (e.target.name !== "st" || e.target.id === "st-home") return;
    var h = window.matchMedia && matchMedia("(max-width: 899px)").matches
      && document.querySelector("section#" + e.target.id.slice(3) + " h2");
    if (h) { h.setAttribute("tabindex", "-1"); h.focus(); }
  });
})();
(function () {
  // Your day's blocks and deadline tags carry their full text as a title;
  // for a mouse it shows in one tooltip after a short wait, and moving to
  // the next block carries the tooltip across rather than closing it. A
  // student who asked for less motion keeps the browser's own title.
  var M = window.studybuddyMotion, tip = null, cur = null, showT = 0, hideT = 0;
  function place(el) {
    tip.style.left = "0px";                            // measured at its full width, not squeezed by the edge
    var r = el.getBoundingClientRect(), w = tip.offsetWidth / 2, below = r.top < 48;
    tip.classList.toggle("below", below);
    tip.style.left = Math.min(Math.max(r.left + r.width / 2, w + 8), innerWidth - w - 8) + "px";
    tip.style.top = (below ? r.bottom + 6 : r.top - 6) + "px";
  }
  document.addEventListener("pointerover", function (e) {
    if (e.pointerType !== "mouse" || M.still() || !e.target.closest) return;
    var el = e.target.closest(".day [title], .day [data-tip]");
    if (!el || el === cur) return;
    if (el.hasAttribute("title")) {
      // Ours replaces the browser's; the text stays a description for a screen reader.
      el.setAttribute("data-tip", el.getAttribute("title")); el.setAttribute("aria-description", el.getAttribute("title"));
      el.removeAttribute("title");
    }
    if (!tip) { tip = document.createElement("div"); tip.className = "ttip"; tip.setAttribute("aria-hidden", "true"); document.body.appendChild(tip); }
    clearTimeout(showT); clearTimeout(hideT);
    cur = el;
    if (tip.classList.contains("on")) { tip.textContent = el.getAttribute("data-tip"); tip.classList.add("glide"); place(el); return; }
    showT = setTimeout(function () { tip.textContent = el.getAttribute("data-tip"); tip.classList.remove("glide"); place(el); tip.classList.add("on"); }, 80);
  });
  document.addEventListener("pointerout", function (e) {
    if (!cur || !e.target.closest || e.target.closest(".day [data-tip]") !== cur) return;
    if (e.relatedTarget && cur.contains(e.relatedTarget)) return;
    cur = null; clearTimeout(showT);
    hideT = setTimeout(function () { if (tip) tip.classList.remove("on", "glide"); }, 60);
  });
  // A scroll or a tab switch leaves the block behind: the tooltip goes with it.
  function away() { cur = null; clearTimeout(showT); if (tip) tip.classList.remove("on", "glide"); }
  addEventListener("scroll", away, { passive: true });
  document.addEventListener("change", function (e) { if (e.target.classList && e.target.classList.contains("pgin")) away(); });
})();
(function () {
  // A study day's pill (decision 2026-09-29, motion): its check pops in only
  // when the student picks it, not every time the page opens.
  document.addEventListener("change", function (e) {
    var l = e.target.closest && e.target.closest(".days label");
    if (l) l.classList.toggle("picked", e.target.checked);
  });
  // "Saved" once after any Save (the server adds saved=1 to the way back): a
  // note that rises, stays a second and a half and leaves. The address loses
  // saved=1 at once, so a reload does not say it again.
  var q = new URLSearchParams(location.search);
  if (q.get("saved") !== "1") return;
  q.delete("saved");
  history.replaceState(null, "", location.pathname + (q.toString() ? "?" + q : "") + location.hash);
  var HOLD = 1500;
  // The note shows "Saved" from its first frame (Ari, 2026-09-29: it opened
  // as a small blank pill). A screen reader hears it from a hidden status
  // line written a moment later, once it has taken in the fresh page.
  var t = document.createElement("div"), say = document.createElement("p");
  t.className = "toast"; t.setAttribute("aria-hidden", "true"); t.textContent = "Saved";
  say.className = "mstatus"; say.setAttribute("role", "status");
  document.body.appendChild(t); document.body.appendChild(say);
  setTimeout(function () { say.textContent = "Saved"; }, 400);
  setTimeout(function () {
    if (window.studybuddyMotion.still()) { t.remove(); return; }
    t.classList.add("out");
    t.addEventListener("animationend", function () { t.remove(); }, { once: true });
    setTimeout(function () { t.remove(); }, 400);        // a hidden tab never ends the animation
  }, HOLD);
})();
(function () {
  // Upload (2026-09-30): the picker and a drop send the form at once, the
  // sheet lights up while a file is dragged over the page, and a phone's
  // one-line guess follows its controls. With script off the page is two
  // plain form posts and none of this is needed.
  var form = document.querySelector("form.upform");
  if (form) {
    var input = form.querySelector("input[type=file]"), sheet = form.closest(".upsheet"), page = form.closest("section");
    form.setAttribute("data-js", "");
    var send = function () {
      var n = input.files.length, head = form.querySelector(".updrop h2"), size = 0;
      if (!n) return;
      for (var i = 0; i < n; i++) size += input.files[i].size;
      // Over the server's ceiling on a request (app.MAX_BODY): say so without sending it.
      if (size > 25000000) { location.href = "/?tab=upload&up=big"; return; }
      sheet.classList.add("busy");
      if (head) head.textContent = "Reading " + n + (n === 1 ? " file" : " files");
      form.submit();
    };
    input.addEventListener("change", send);
    var files = function (e) { return e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types || [], "Files") > -1; };
    var depth = 0;
    page.addEventListener("dragenter", function (e) { if (files(e)) { e.preventDefault(); depth += 1; sheet.classList.add("over"); } });
    page.addEventListener("dragover", function (e) { if (files(e)) e.preventDefault(); });
    page.addEventListener("dragleave", function (e) { if (files(e) && --depth <= 0) { depth = 0; sheet.classList.remove("over"); } });
    page.addEventListener("drop", function (e) {
      if (!files(e)) return;
      e.preventDefault(); depth = 0; sheet.classList.remove("over");
      var open = form.closest("details");
      if (open) open.open = true;
      input.files = e.dataTransfer.files;
      send();
    });
  }
  document.addEventListener("change", function (e) {
    var row = e.target.closest && e.target.closest(".uprow");
    if (!row) return;
    var words = row.querySelector(".upsum span"), kind = row.querySelector("select[name^=kind-]"),
        cls = row.querySelector("select[name^=course-]"), day = row.querySelector("input[type=date]");
    if (!words || !kind || !cls) return;
    var parts = [kind.options[kind.selectedIndex].text, cls.options[cls.selectedIndex].text];
    if (kind.value === "lecture" && day && day.valueAsDate) {
      parts.push(day.valueAsDate.getUTCDate() + " " +
        "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ")[day.valueAsDate.getUTCMonth()]);
    }
    words.textContent = parts.join(" \u00b7 ");
  });
})();
(function () {
  // The flashcard page: Space shows or hides the answer, 1 to 4 grade it; in a deck
  // gone through again the arrow keys are Previous and Next. The page
  // works without this: Show answer is a <details> and the grades a form.
  var fc = document.querySelector(".fc"), d = fc && fc.querySelector(".fcd");
  if (!d) return;
  document.addEventListener("keydown", function (e) {
    if (e.metaKey || e.ctrlKey || e.altKey || e.target.closest("input, textarea, select")) return;
    if (e.key === " ") {
      if (!e.target.closest("button, summary, a")) { e.preventDefault(); d.open = !d.open; }
      return;
    }
    var b = d.open && fc.querySelectorAll(".fcg button")[Number(e.key) - 1];
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") b = fc.querySelector(e.key === "ArrowRight" ? ".fcnext" : ".fcprev");
    if (b) b.click();
  });
})();

// The admin's account list: the header's box ticks every account shown, and
// the message form says how many are ticked. The page works without this:
// each row's box posts with the form, ticked one at a time.
(function () {
  var all = document.getElementById("selall"), said = document.getElementById("seln");
  if (!all || !said) return;
  var boxes = Array.prototype.slice.call(document.querySelectorAll("input[name=to][form=sel]"));
  function say() {
    var n = boxes.filter(function (b) { return b.checked; }).length;
    said.textContent = n ? n + " selected" : "None selected";
    all.checked = n > 0 && n === boxes.length;
    all.indeterminate = n > 0 && n < boxes.length;
  }
  all.addEventListener("change", function () { boxes.forEach(function (b) { b.checked = all.checked; }); say(); });
  boxes.forEach(function (b) { b.addEventListener("change", say); });
  say();
})();
// Setup hands over to Today (decision 2026-10-01, transitions.dev's thinking
// states): the line changes every 1.6 s, the old one leaving upward as the
// next comes in from below 50 ms behind it. Less motion: the words change at
// once. Five seconds in, the page goes on to data-go; it was a meta refresh,
// which axe rates critical (page map 2026-10-07), and is now one only without script.
(function () {
  var go = document.querySelector(".opening[data-go]");
  if (go) setTimeout(function () { location.assign(go.getAttribute("data-go")); }, 5000);
})();
(function () {
  var box = document.querySelector(".t-think[data-lines]");
  if (!box) return;
  var lines = box.getAttribute("data-lines").split("|"), still = window.studybuddyMotion.still();
  function next() {
    var old = box.querySelector(".t-think-text:not(.is-exit)"), text = lines.shift();
    if (!old || !text) return;
    var el = old.cloneNode(false);
    el.textContent = text;
    el.setAttribute("data-text", text);
    if (still) { box.replaceChild(el, old); }
    else {
      el.classList.add("is-enter-start");
      box.appendChild(el);
      old.classList.add("is-exit");
      setTimeout(function () { void el.offsetWidth; el.classList.remove("is-enter-start"); }, 50);
      setTimeout(function () { old.remove(); }, 200);
    }
    if (lines.length) setTimeout(next, 1600);
  }
  setTimeout(next, 1600);
})();
(function () {
  // On a laptop the day scrolls in its own sheet, flush with the right column (decision
  // 2026-10-03): open it an hour above now, so now is in sight however late it is.
  var day = document.querySelector("#yourday .day"), now = day && day.querySelector(".nowat span");
  if (!now || day.scrollHeight <= day.clientHeight) return;
  day.scrollTop = Math.max(0, now.getBoundingClientRect().top - day.getBoundingClientRect().top - 60);
})();
(function () {
  // Finn answers to the name it is given (Ari, 2026-10-14): a hop when the student pauses typing it.
  var input = document.querySelector(".questions input[name=agent_name]"), meet = input && input.form.querySelector(".finnmeet"), wait;
  if (!meet) return;
  input.addEventListener("input", function () {
    clearTimeout(wait);
    wait = setTimeout(function () { meet.classList.remove("named"); void meet.offsetWidth; meet.classList.add("named"); }, 450);
  });
})();
(function () {
  // Careers (redesign 2026-10-26): every job and message is a row that opens in place. A link that names one (New
  // since you last looked, a save that comes back to it) opens it and brings it into sight.
  var page = document.getElementById("careers");
  if (!page) return;
  function open() {
    var row = location.hash && document.getElementById(location.hash.slice(1));
    var fold = row && row.classList.contains("cjob") && row.querySelector("details.cjd");
    if (!fold) return;
    fold.open = true;
    for (var up = row.parentElement; up; up = up.parentElement) if (up.tagName === "DETAILS") up.open = true;
    row.scrollIntoView({block: "start"});
  }
  open();
  window.addEventListener("hashchange", open);
  // New jobs, one at a time (decision 2026-10-26): A applies, S skips, L puts it off, as the buttons say.
  var act = page.querySelector(".cxtact");
  if (act) document.addEventListener("keydown", function (e) {
    if (e.metaKey || e.ctrlKey || e.altKey || e.target.closest("input, textarea, select, [contenteditable]")) return;
    var b = act.querySelector("button[value='" + ({a: "yes", s: "no", l: "later"})[e.key.toLowerCase()] + "']");
    if (b) { e.preventDefault(); b.click(); }
  });
  // Apply to ticked: Tick all, and the count on the button.
  var all = page.querySelector("[data-tickall]"), go = page.querySelector("#applyall .cxp");
  function count() {
    var on = page.querySelectorAll("input[form=applyall]:checked").length;
    if (go) go.textContent = on ? "Apply to " + on + " ticked" : "Apply to ticked";
  }
  if (all) all.addEventListener("change", function () {
    page.querySelectorAll("input[form=applyall]").forEach(function (b) { b.checked = all.checked; });
    count();
  });
  page.addEventListener("change", function (e) { if (e.target.matches && e.target.matches("input[form=applyall]")) count(); });
})();
