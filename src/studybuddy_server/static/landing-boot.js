/* Arms the landing page's entrances before first paint (site.html loads it in the head, not deferred).
   If landing.js has not run three seconds later, the arming is undone so nothing stays hidden. */
document.documentElement.classList.add("js");
setTimeout(function () { if (!window.studybuddyLanding) document.documentElement.classList.remove("js"); }, 3000);
