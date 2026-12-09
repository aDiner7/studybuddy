// The Allow page (2026-10-24), opened by the background when Connect hands over a school this browser may not
// read yet. Chrome takes a host request only from an extension page, inside a click: this is that click. It
// asks for the one school Connect named and Canvas's file host, nothing wider.
const $ = (id) => document.getElementById(id);
const wanted = (base) => [base.replace(/\/+$/, "") + "/*", "https://*.inscloudgate.net/*"];

let base = null;
try {
  const u = new URL(new URLSearchParams(location.search).get("base") || "");
  if (u.protocol === "https:") base = u.origin;     // an origin and nothing else: no path, no other scheme
} catch (_) {}

if (!base) {
  $("title").textContent = "Open Connect again";
  $("lede").textContent = "This page needs your school's Canvas address from StudyBuddy's Connect page.";
} else {
  $("lede").textContent = `StudyBuddy reads your classes, slides and assignments at ${new URL(base).host}, signed in as you.`;
  $("act").hidden = false;
  $("act").onclick = () => {
    // The request first, with nothing awaited before it, or Chrome no longer counts the click.
    chrome.permissions.request({ origins: wanted(base) }).then((ok) => {
      if (!ok) {
        $("lede").textContent = "StudyBuddy can't read Canvas without this. Press Allow when you're ready.";
        return;
      }
      chrome.runtime.sendMessage({ type: "granted" });
      window.close();
    });
  };
}
