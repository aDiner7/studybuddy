// The popup is a glance (the approved mock-up, 2026-10-13): how the last send went, the school's Canvas, and
// at most one thing to press. It redraws whenever the background's state changes.
const STUDYBUDDY = "https://app.studybuddy.example";
const EVERY_MS = 20 * 60 * 60 * 1000;
const $ = (id) => document.getElementById(id);

function ago(at) {
  const m = Math.round((Date.now() - at) / 60000);
  if (m < 1) return "just now";
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  return h < 24 ? `${h} h ago` : `${Math.round(h / 24)} d ago`;
}

function sentLine(r) {
  const files = r.sent ? ` · ${r.sent} new file${r.sent === 1 ? "" : "s"}` : "";
  return `Sent ${ago(r.at)} · ${r.courses} class${r.courses === 1 ? "" : "es"}${files}`;
}

function action(label, primary, onClick) {
  const b = $("act");
  b.hidden = false;
  b.disabled = false;
  b.textContent = label;
  b.classList.toggle("primary", primary);
  b.onclick = onClick;
}

// No school ships granted (2026-10-24): the student's own, on Canvas's domain or its own (canvas.vu.nl, decision
// 2026-10-23), is granted for exactly that origin plus Canvas's file host, from a click (the user gesture Chrome
// requires): on grant.html at Connect, or here when it was missed or taken back.
const wanted = (base) => [base.replace(/\/+$/, "") + "/*", "https://*.inscloudgate.net/*"];

async function draw({ token, base, last, busy, step }) {
  const state = $("state");
  state.className = "state";
  $("progress").hidden = true;
  $("act").hidden = true;
  $("edit").hidden = true;
  $("note").textContent = "Reads as you. Never your password.";
  $("rows").hidden = !token;
  $("base").textContent = base ? base.replace(/^https:\/\//, "") : "not set";
  $("extraRow").hidden = true;
  const extra = (label, value) => { $("extraRow").hidden = false; $("extraLabel").textContent = label; $("extra").textContent = value; };

  // busy is refreshed at every step of a send; ten minutes silent (or dated ahead by a clock set back) is a send
  // that stopped. A send under way, or one that stopped, outranks anything an earlier send left behind.
  const age = busy ? Date.now() - busy : Infinity;
  const sending = token && busy && age >= 0 && age < 10 * 60 * 1000;
  const stopped = token && busy && !sending;
  if (sending) {
    // An open popup ages a silent send into "Send stopped" by itself (Codex pass 6).
    clearTimeout(draw.timer);
    draw.timer = setTimeout(refresh, 10 * 60 * 1000 - age + 1000);
    state.classList.add("busy");
    $("title").textContent = "Sending…";
    $("lede").textContent = "Reading your Canvas. You can close this.";
    // How far along (2026-10-24): the step the send published, drawn as a bar with the step in words.
    if (step) {
      $("progress").hidden = false;
      $("bar").setAttribute("aria-valuenow", String(step.pct));
      $("fill").style.transform = `scaleX(${step.pct / 100})`;
      $("stepText").textContent = step.label;
    }
    return;
  }
  if (stopped) {
    const good = last && (last.ok ? last : last.good);
    state.classList.add("wait");
    $("title").textContent = "Send stopped";
    $("lede").textContent = "The last send stopped partway, so StudyBuddy may be missing today's changes. Send again.";
    if (good) extra("Last sent", ago(good.at));
    action("Send now", true, send);
    return;
  }
  if (!token || (last && !last.ok && last.kind === "connect")) {
    $("title").textContent = "Not connected";
    $("lede").textContent = "Connect this browser to your StudyBuddy account, once.";
    $("rows").hidden = true;
    action("Connect to StudyBuddy", true, () => chrome.tabs.create({ url: `${STUDYBUDDY}/canvas/ext/connect` }));
    return;
  }
  if (!base || (last && !last.ok && last.kind === "base")) {
    state.classList.add("wait");
    $("title").textContent = "Which Canvas?";
    $("lede").textContent = "Enter the address you open Canvas at.";
    $("edit").hidden = false;
    return;
  }
  // Read nothing until Chrome grants this school, asked from this click.
  if (base) {
    const origins = wanted(base);
    const granted = await chrome.permissions.contains({ origins }).catch(() => true);
    if (!granted) {
      state.classList.add("wait");
      $("title").textContent = "Allow Canvas access";
      $("lede").textContent = `StudyBuddy needs your permission to read ${base.replace(/^https:\/\//, "")}.`;
      action("Allow access", true, async () => {
        if (await chrome.permissions.request({ origins })) send();
      });
      return;
    }
  }
  if (!last) {
    $("title").textContent = "Connected";
    $("lede").textContent = "The first send starts in a moment.";
    action("Send now", false, send);
    return;
  }
  if (last.ok) {
    state.classList.add("ok");
    $("title").textContent = "Up to date";
    $("lede").textContent = sentLine(last);
    const left = Math.max(0, last.at + EVERY_MS - Date.now());
    extra("Next send", left < 3600000 ? "within the hour" : `in about ${Math.round(left / 3600000)} h`);
    action("Send now", false, send);
    return;
  }
  state.classList.add("wait");
  if (last.good) extra("Last sent", `${ago(last.good.at)}, ${last.good.courses} classes`);
  if (last.kind === "signin") {
    $("title").textContent = "Sign in to Canvas";
    $("lede").textContent = "Canvas signed you out, so today's send is waiting. Sign in once and StudyBuddy sends straight away.";
    action("Open Canvas", true, () => chrome.tabs.create({ url: base }));
    $("note").textContent = "Your notes keep what was sent before.";
    return;
  }
  $("title").textContent = "Not sent";
  $("lede").textContent = last.error;
  action("Try again", false, send);
}

function send() {
  $("act").disabled = true;
  chrome.runtime.sendMessage({ type: "sync" });
}

const refresh = () => chrome.storage.local.get(["token", "base", "last", "busy", "step"]).then(draw);

$("change").onclick = () => {
  $("edit").hidden = false;
  $("baseInput").value = $("base").textContent === "not set" ? "" : `https://${$("base").textContent}`;
  $("baseInput").focus();
};
$("edit").onsubmit = (e) => {
  e.preventDefault();
  let v = $("baseInput").value.trim().replace(/\/+$/, "");
  if (!/^https:\/\//.test(v)) v = "https://" + v.replace(/^http:\/\//, "");
  $("edit").hidden = true;
  chrome.storage.local.set({ base: v }).then(send);
};

chrome.storage.onChanged.addListener(refresh);
refresh();
