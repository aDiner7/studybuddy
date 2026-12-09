# jsrunner

Runs the dashboard's own progressive-enhancement script in jsdom and prints
what a browser would end up showing.

    node render.js ../../data/cache/dashboard.html events.json

It exists because a whole class of bug was invisible to every check the suite
had. The page renders TWICE: once from data baked in at build time, then again
in the browser from Google Calendar. Grepping the HTML only ever sees the
first render. Course codes came back in the SECOND one, and three separate
greps of the first all reported the page was clean -- so the bug was reported
as fixed, twice, while Ari was looking straight at it.

`npm install` here enables tests/test_live_render.py; without it those tests
skip, so a bare checkout still runs green.
