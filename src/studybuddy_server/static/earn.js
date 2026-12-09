// Earn's Copy button (earn.py). The dashboard's studybuddy.js does this for the
// Earn tab; /earn wears the marketing site's look and does not load it, and
// the Content-Security-Policy allows no inline script.
document.addEventListener("click", function (e) {
  var b = e.target.closest("button[data-copy]");
  if (!b || !navigator.clipboard) return;
  var t = b.parentNode.querySelector("code,pre");
  if (b._was == null) b._was = b.textContent;   // a second click inside the 1.6 s must not keep "Copied"
  navigator.clipboard.writeText(t ? t.textContent : "").then(function () {
    b.textContent = "Copied";
    clearTimeout(b._back);
    b._back = setTimeout(function () { b.textContent = b._was; }, 1600);
  });
});
// "Saved" once after Save (the server comes back to /earn?saved=1), as on the
// dashboard: a note that rises, stays a second and a half and leaves. The
// address loses saved=1 at once, so a reload does not say it again. A screen
// reader hears it from a hidden status line written once the page is in.
(function () {
  var q = new URLSearchParams(location.search);
  if (q.get("saved") !== "1") return;
  q.delete("saved");
  history.replaceState(null, "", location.pathname + (q.toString() ? "?" + q : "") + location.hash);
  function show() {
    var t = document.createElement("div"), say = document.createElement("p");
    t.className = "toast"; t.setAttribute("aria-hidden", "true"); t.textContent = "Saved";
    say.className = "mstatus"; say.setAttribute("role", "status");
    document.body.appendChild(t); document.body.appendChild(say);
    setTimeout(function () { say.textContent = "Saved"; }, 400);
    setTimeout(function () {
      if (!window.matchMedia || matchMedia("(prefers-reduced-motion: reduce)").matches) { t.remove(); return; }
      t.classList.add("out");
      t.addEventListener("animationend", function () { t.remove(); }, { once: true });
      setTimeout(function () { t.remove(); }, 400);        // a hidden tab never ends the animation
    }, 1500);
  }
  if (document.body) show(); else document.addEventListener("DOMContentLoaded", show);
})();
