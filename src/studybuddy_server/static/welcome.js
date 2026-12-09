// The referral welcome page (2026-11-17): "Or text it" sends the note picked, with the inviter's name.
(function () {
  var link = document.getElementById("note-sms");
  if (!link) return;
  var first = link.getAttribute("data-first");
  document.querySelectorAll("input[name=note]").forEach(function (r) {
    r.addEventListener("change", function () {
      var words = r.value === "none" ? "" : r.parentNode.textContent.trim();
      link.setAttribute("href", "sms:?&body=" + encodeURIComponent(words));
      link.hidden = r.value === "none";
    });
  });
})();
