// The member card (/member/card, plan 2026-10-03). The canvas is drawn here,
// story-sized, with the student's name and number; Save hands it over as a PNG, drawn flat.
// Share (Ari, 2026-10-04) sends the picture and the student's invite where the phone can share
// a picture. The card shows as that picture, so a long press saves it inside Claude, where a
// download may not land; it runs again on every page Claude draws, and does nothing without a card.
// On screen the card tilts toward the pointer with a glare (Transitions.dev
// "Card hover tilt"); the Content-Security-Policy allows no inline script.
(function () {
  var cv = document.getElementById("mcanvas");
  if (!cv) return;
  // This page's own buttons: the page in Claude may draw the next page before the fonts arrive (Codex).
  var shareBtn = document.getElementById("mshare"), saveBtn = document.getElementById("msave");
  var no = cv.getAttribute("data-no");
  var name = cv.getAttribute("data-name") || "";   // Google's, from sign-in; none: the card goes without
  var invite = cv.getAttribute("data-invite") || "";
  // Where to find StudyBuddy, printed: a story keeps the picture and drops the link (handle only, Ari 2026-10-04).
  var where = cv.getAttribute("data-handle") ? "@" + cv.getAttribute("data-handle") : "";
  var W = cv.width, H = cv.height;

  var SERIF = '"Source Serif 4", Georgia, serif', SANS = "Inter, system-ui, sans-serif";

  // Horizon (Ari, 2026-10-03, direction A): a night sea with a line of light
  // low on the card, the number large in serif, the name in sans under it.
  function draw() {
    var g = cv.getContext("2d");
    var bg = g.createLinearGradient(0, 0, 0, H);
    bg.addColorStop(0, "#071624");
    bg.addColorStop(0.62, "#0d2f4d");
    bg.addColorStop(0.70, "#3d8fd1");
    bg.addColorStop(0.705, "#cfe8ff");
    bg.addColorStop(0.71, "#1e5f93");
    bg.addColorStop(1, "#06121d");
    g.fillStyle = bg;
    g.fillRect(0, 0, W, H);
    var sun = g.createRadialGradient(W / 2, H * 0.705, 0, W / 2, H * 0.705, W * 0.7);
    sun.addColorStop(0, "rgba(207,232,255,.55)");
    sun.addColorStop(1, "rgba(207,232,255,0)");
    g.fillStyle = sun;
    g.fillRect(0, 0, W, H);
    // A fine grain, so the gradient reads as a print and not a template.
    var img = g.getImageData(0, 0, W, H), d = img.data;
    for (var i = 0; i < d.length; i += 4) {
      var n = (Math.random() - 0.5) * 14;
      d[i] += n; d[i + 1] += n; d[i + 2] += n;
    }
    g.putImageData(img, 0, 0);

    g.textBaseline = "alphabetic";
    g.fillStyle = "#ecebe6";
    g.font = "600 64px " + SERIF;
    g.fillText("StudyBuddy", 96, 170);
    g.textAlign = "right";
    g.fillStyle = "rgba(236,235,230,.6)";
    g.font = "500 34px " + SANS;
    g.fillText("MEMBER", W - 96, 162);
    g.textAlign = "left";

    // The number as large as the width allows, up to 520px.
    var room = W - 192, size = 520;
    g.fillStyle = "#ecebe6";
    g.font = "500 " + size + "px " + SERIF;
    while (g.measureText("#" + no).width > room + 26 && size > 200) {
      size -= 10;
      g.font = "500 " + size + "px " + SERIF;
    }
    g.fillText("#" + no, 70, 900);

    // The name under it: one line, or two when it is long, shrunk only as far as it must be.
    if (name) {
      var fit = 76, lines;
      function wrap() {
        g.font = "600 " + fit + "px " + SANS;
        if (g.measureText(name).width <= room) return [name];
        var words = name.split(/\s+/), best = null;
        for (var i = 1; i < words.length; i++) {
          var two = [words.slice(0, i).join(" "), words.slice(i).join(" ")];
          var w = Math.max(g.measureText(two[0]).width, g.measureText(two[1]).width);
          if (!best || w < best.w) best = {w: w, two: two};
        }
        return best && best.w <= room ? best.two : null;
      }
      while (!(lines = wrap()) && fit > 40) fit -= 2;
      lines = lines || [name];
      lines.forEach(function (l, i) { g.fillText(l, 96, 1080 + i * fit * 1.2, room); });
    }

    g.fillStyle = "rgba(236,235,230,.65)";
    g.font = "500 40px " + SANS;
    g.fillText("Human-first. Enabled by AI.", 96, where ? 1730 : 1780);
    if (where) {
      g.fillStyle = "#ecebe6";
      g.font = "600 40px " + SANS;
      g.fillText(where, 96, 1800, room);
    }
  }

  // The fonts are the page's own (studybuddy.css); a canvas does not wait for them.
  var fonts = document.fonts
    ? Promise.all([document.fonts.load('600 88px "Source Serif 4"'), document.fonts.load("600 76px Inter"),
                 document.fonts.load("500 40px Inter"), document.fonts.load('500 520px "Source Serif 4"')]).catch(function () {})
    : Promise.resolve();
  var file = "studybuddy-member-" + no + ".png";
  // Save and Share wait for the drawing: pressed before the fonts arrive it would hand over a blank canvas (Codex).
  var png = fonts.then(draw).then(function () {
    return new Promise(function (done) { cv.toBlob(done, "image/png"); });
  });
  png.then(function (blob) {
    if (!cv.isConnected) return;          // a page drawn since: this card is gone
    var img = document.createElement("img");
    img.id = "mimg";
    img.src = cv.toDataURL("image/png");   // a data: picture, which the site's policy shows; a blob: one it does not
    img.alt = cv.getAttribute("aria-label") || "";
    // The canvas goes only once the picture shows: a page that may not show it keeps the canvas.
    img.hidden = true;
    img.onload = function () { img.hidden = false; cv.hidden = true; };
    img.onerror = function () { img.remove(); };
    cv.parentNode.insertBefore(img, cv);
    var share = shareBtn, pic = new File([blob], file, {type: "image/png"});
    if (share && navigator.canShare && navigator.canShare({files: [pic]})) {
      share.hidden = false;
      share.addEventListener("click", function () {
        navigator.share({files: [pic], text: "I'm member #" + no + " on StudyBuddy. Join me: " + invite})
          .catch(function (e) { if (e && e.name !== "AbortError") save(); });
      });
    }
  });

  function save() {
    png.then(function (blob) {
      var a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = file;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
    });
  }
  saveBtn.addEventListener("click", save);

  // The tilt: the outer .t-tilt never transforms, so the pointer is read
  // against a box that stays still. Reduced motion leaves the card flat.
  var hit = document.querySelector(".t-tilt"), card = hit && hit.querySelector(".t-tilt-card");
  if (!card || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  var MAX = 10;   // degrees at the edge
  function move(e) {
    var r = hit.getBoundingClientRect();
    var x = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width));
    var y = Math.min(1, Math.max(0, (e.clientY - r.top) / r.height));
    hit.style.setProperty("--tilt-rx", ((0.5 - y) * 2 * MAX).toFixed(2) + "deg");
    hit.style.setProperty("--tilt-ry", ((x - 0.5) * 2 * MAX).toFixed(2) + "deg");
    hit.style.setProperty("--tilt-gx", (x * 100).toFixed(1) + "%");
    hit.style.setProperty("--tilt-gy", (y * 100).toFixed(1) + "%");
    card.classList.add("is-tilting");
    hit.classList.add("is-hover");
  }
  function leave() {
    hit.style.setProperty("--tilt-rx", "0deg");
    hit.style.setProperty("--tilt-ry", "0deg");
    card.classList.remove("is-tilting");
    hit.classList.remove("is-hover");
  }
  hit.addEventListener("pointermove", move);
  hit.addEventListener("pointerdown", move);
  hit.addEventListener("pointerleave", leave);
  hit.addEventListener("pointerup", function (e) { if (e.pointerType !== "mouse") leave(); });
  hit.addEventListener("pointercancel", leave);
})();
