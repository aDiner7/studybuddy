// Session replay of the dashboard (decision 2026-09-17), to PostHog, so Ari
// can watch where the page fails a student. Everything a student could have
// written or been graded on is masked before it leaves the browser: all text
// becomes asterisks except the nav's own buttons (.pgbtn: the tab names),
// every input is masked, and the Settings tab (.ph-no-capture) is not
// recorded at all. Replay and nothing else: no autocapture, no pageviews,
// no heatmaps, no cookie. The student is their StudyBuddy id, never their email.
// posthog.js is posthog-js's array.full.no-external.js, served from here so
// the page loads no script from anywhere else.
(function () {
  var me = document.currentScript, ph = window.posthog;
  if (!me || !ph || !ph.init) return;
  ph.init(me.getAttribute("data-key"), {
    api_host: me.getAttribute("data-host"),
    disable_external_dependency_loading: true,
    autocapture: false, capture_pageview: false, capture_pageleave: false, capture_dead_clicks: false,
    capture_heatmaps: false, capture_exceptions: false, capture_performance: false,
    disable_surveys: true, disable_web_experiments: true,
    person_profiles: "identified_only", persistence: "sessionStorage",
    session_recording: {
      maskAllInputs: true, maskTextSelector: "*",
      maskTextFn: function (text, el) {
        return el && el.closest && el.closest(".pgbtn") ? text : "*".repeat(text.trim().length);
      }
    },
    bootstrap: { distinctID: me.getAttribute("data-id"), isIdentifiedID: true }
  });
})();
