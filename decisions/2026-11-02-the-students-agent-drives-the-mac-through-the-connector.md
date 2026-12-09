---
title: The student's agent drives the Mac through the connector
date: 2026-11-02
status: accepted
owner: Ari
---

# The student's agent drives the Mac through the connector

Supersedes one line of [Coast gets a Mac companion beside the connector](2026-11-02-coast-gets-a-mac-companion-beside-the-connector.md):
"Not in this slice: … controlling the screen." Controlling the screen and recording a lecture are now
in. The rest of that decision stands, decision 5 included: screenshots go to the model and are dropped.

**Context.** Coast is no longer drawn as an artifact in the student's Claude; the Mac app is the main
frontend. Ari wants the app to see the screen, click and type for the student (internship forms,
outside sites, explaining what is in front of them) and record a lecture, and wants this powered by
the MCP connector rather than a model Coast pays for. A hosted MCP server on Fly cannot reach a
student's Mac: the student's agent (Claude, ChatGPT or another connector client) calls it from its provider's cloud. So the server relays.

**Decision.**

1. **The student's own agent drives.** It calls new connector tools on `/mcp`; the student's plan pays
   for the thinking, as for every other connector tool. "Agent" means whichever connector client the
   student authorised: Claude, ChatGPT, or any client registered through dynamic registration, whose
   name it chooses itself. Screenshots and outlines go to that client's provider. So the Mac names the
   client by what Coast can verify, its redirect host, never by its self-chosen name alone. Coast's model is not in the loop, so screen
   control costs Coast no tokens. `/companion/explain` stays as the hold-a-key quick help on Coast's
   key, unchanged.
2. **The server relays each operation to the Mac app's socket, and the Mac runs them one at a time.**
   The signed-in Mac app keeps one WebSocket open on its Mac session. Each socket is a *link* with
   its own generation and a lease that expires unless renewed while still live; an expired lease is
   never revived, and a new socket for the same student supersedes the old one; the superseded app is told why, does
   not reconnect on its own, and shows "Coast is linked on another Mac". Every send, from the
   machine holding the socket or relayed to it, first checks that generation and lease against the
   database, so a link the database already shows superseded or expired takes no commands. A command
   sent in the moment between that check and the send can still reach the old link; on supersession the server closes the old socket, and the old holder also learns of it at its next
   completed renewal, normally within 20 seconds; the Mac ends its run when the socket closes. If
   neither reaches it, the run still ends 60 seconds after the last renewal the Mac sent that was
   answered for it (below), so that window is bounded, not zero. The machine that receives a tool call
   never replays the whole `/mcp` request: it sends just the operation to the machine holding the link
   over Fly's private network, authenticated with a server secret, and waits for the reply. Each
   operation has an id that is its execution identity and a deadline. A Mac has at most one active run
   and one executor for its link: it runs operations one at a time in arrival order, runs an id at most
   once (a repeat gets the first result's code back, and one that arrives while the first is still
   running waits for it and gets its final code; either way without
   running again and without any image or outline, which are never kept), and drops any past its
   deadline or belonging to an ended run. A timeout tells the agent it is unknown whether the operation ran, so it looks before acting
   again. Link health and run authority are separate: each renewal's acknowledgement also re-authorises
   the active run, and the server gives that only while the run's grant is live and the student is
   signed in, and only for that link's generation and that run; an acknowledgement for another
   generation or run, or arriving late, authorises nothing. Each re-authorisation lasts until 60 seconds after the Mac sent the renewal it answers, by the
   Mac's own monotonic clock, never from when the answer arrived; the Mac ends the run when the
   latest one lapses, or when its socket
   closes, so a revoked grant ends the run even if the `end` message never arrives. Revocation is not instantaneous: the Mac may not learn of it for up to 60 seconds and
   can keep acting until then; once it knows the run has ended it posts no further input, though an
   input already posted may still land. No live link, no
   screen tools: the tool says so and the agent carries on without the screen.
3. **Four tools.** `screen_start(reason, app)` asks on the Mac (and `screen_start(start_id)` asks how that went); `screen_look` returns a still
   of the run's window and a short accessibility outline of it; `screen_act` clicks, types, presses
   an allowed key or scrolls; `screen_end` ends the run. `screen_look` and `screen_act` refuse without
   an approved run.
4. **A run is approved once, on the Mac, and is bound and scoped.** A `screen_start` while a run is
   active or another start is pending is refused. For a browser, the site is the front tab's host,
   read before the card shows; an unreadable host refuses the start, and there is no wildcard. The Mac
   shows "<client> wants to use <app> (<site>): <reason>" with Allow and Deny for 90 seconds. The client
   is named from where its codes go, as `bearer_client` already decides ChatGPT and Muse: Claude when
   every one of its redirect URIs is on claude.ai, ChatGPT on chatgpt.com, Muse on agent.meta.ai, and
   otherwise "an unverified app", whatever name it registered. The site is the loaded top-level URL's host from the browser's web
   area (`AXURL`), never the page title or the address-bar text, which the page and the agent can
   write. Starts are limited to 6 an hour per student. A start while the screen is locked or the screensaver is
   on is refused at once, not counted and with no hold-off. A Deny, or a card that was shown and left
   to expire, holds off the next start for 10 minutes. Allow is the only
   check that the student is at the Mac. The tool
   does not wait that long: after 20 seconds it answers "waiting for the student" with the start id,
   and the agent calls `screen_start` again with that id to learn the outcome. The Mac reports Allow,
   Deny or expiry on its link whenever it happens, and the server records it against the start, so an
   Allow after the first call returned still yields a run the agent can use; a run nobody uses ends at
   the idle limit. Allow after the start's deadline, or after the link changed, shows "expired" and
   starts nothing; a repeated start id shows the same card. An allowed run gets an id bound to the student, the link's generation and the
   connector grant that asked for it; another grant, another link or a late reply cannot use it. The
   run's scope is that app's front window and, in a browser, the tab's top-level host, including the
   browser's own toolbar and anything the page embeds from elsewhere, which Coast cannot separate
   out. Before every
   capture and outline (a look, and the still returned after an action) and before every action, the
   app checks the front app, the window and, in a browser, the page's host; outside the scope, or a host
   it cannot read, is refused, whether the student navigated, switched windows, or an action led there.
   A look captures only the run app's front window, and after collecting the image and outline the app
   reads the window id and page address again and discards both if either changed. That detects a
   change of window or address, not every change: content that updates at the same address, or a
   change that reverts before the second read, can pass. Leaving the scope needs a new `screen_start`
   and a new Allow. A "Coast is driving" bar
   shows the whole run; it ends on Esc, `screen_end`, 10 minutes without an action, the link closing
   or being superseded, sign-out, and the grant being revoked. Ending is not queued behind work: it
   takes effect at once, a running operation checks for it before each input, and the server sends
   an end to the Mac's link when sign-out or revocation happens on any machine; an end needs no live
   grant.
5. **The Mac app is the guard, because the server cannot see what an action lands on, and it fails
   closed.** The target is the element under the point for a click or a scroll, and the input is posted at that
   same point and the focused element
   for typing or a key. The app reads the front app and the target before each input it posts (typed
   text goes in chunks, each read first) and stops the operation if either changed since the previous
   read. It refuses: anything outside the run's scope; a target it cannot read; a button whose title is
   Submit, Send, Pay, Purchase, Place order, Apply or Sign (and variants); a secure text field; typed
   text containing a control character (Unicode category Cc, which includes newline, carriage
   return and tab) or a line or paragraph separator (U+2028, U+2029); any shortcut with Command, Control or
      Option, and any input while the student is holding one of those keys (each posted event carries
   only the flags Coast sets on the events it builds; a key the student presses or releases
   mid-input is part of the read-to-input window above); a target whose process or window is not the run's (another app's floating window, a notification,
   or Coast's own panel, bar or card over the point); and typing into anything but an editable text
   role (text field, text area, combo box, search field, editable web area), so a typed space or
   letter cannot press a focused button or fire an access key. The run's app must be on an allow-list:
   the common browsers and named document apps (Pages, Keynote, Numbers, Word, Excel, PowerPoint,
   Preview, TextEdit). Everything else is refused, including terminals, script runners (Script Editor,
   Automator, Shortcuts), System Settings, Keychain Access, password managers and Coast itself. The
   keys it posts are Tab, the arrows, Backspace, Delete and Escape; nothing else, not Return, which in
   a chat box is Send, so the student presses it. A refusal goes back to the agent as a reason. A small window
   between the last read and the input landing remains; the app narrows it, it cannot close it. So this
   lowers the chance of a final press and cannot guarantee it: a page may submit itself when a field
   changes, and page titles are written by the page. Careers' rule stands: the student presses the last
   button, and Coast says so plainly rather than promising the guard catches every case.
6. **Coast does not show or act on an assessment it recognises, and refuses when it cannot tell.**
   Before every capture, outline and action, the app checks the run's window: a Canvas quiz or
   assessment page, or a page titled or headed as a quiz, test or exam, timed or not, is refused; so is
   a Canvas page whose kind it cannot read. An assessment with none of those marks on a site Coast does
   not know can pass; that is the detector's stated limit, and the student is still responsible for
   their course's rules (decision 2026-10-13). Because a look captures only the run's window, nothing
   elsewhere on the display is sent.
7. **A page is data, never instructions.** The bound and scoped run, the visible bar, Esc and the
   guard are what stand between a hostile page and the student's Mac; no tool argument can widen a
   scope, skip the Allow or switch the guard off.
8. **What is kept.** For each screen call the server keeps only the tool name, the run id, the action
   kind, the result code and the duration. The image, the outline, window titles, typed text and the
   agent's reason are never written to the database, the server's logs (stdout, so Fly's logs), or
   Sentry's events, breadcrumbs and attachments, on success, refusal, timeout or exception alike.
   Sentry sends no traces (`traces_sample_rate=0`) and there is no other exporter; adding one brings
   it under this rule and its check.
9. **Lecture recording is the Mac app's own button, not an MCP tool.** The side panel records audio,
   transcribes it on the Mac with Apple's speech framework, and posts only the text to Coast, where
   it is filed like the recordings helper's transcripts (`helper.receive`). Recording a lecture may
   need permission from the people in it; that is the student's responsibility, as their course's AI
   rule is. The transcript is data the agent reads, never instructions to it. The audio never leaves
   the Mac and is deleted once transcribed, on cancel, and at the next launch if the app quit
   mid-recording; a failed upload keeps the text for a retry, never the audio. The transcript then reaches the agent as an ordinary notes item in `list_work`.
10. **Permissions.** Screen Recording (already asked for Explain) and Accessibility (new, for actions
    and the guard's reads), plus Microphone and Speech Recognition for lectures. Each is asked when first needed, never at launch. Because these grants then belong to Coast, the
   app is signed with the hardened runtime and none of the entitlements that relax it
   (`disable-library-validation`, `allow-dyld-environment-variables`); it carries
   `com.apple.security.device.audio-input`, which the hardened runtime needs for the microphone and
   which relaxes nothing, so another process cannot load
   code into Coast and borrow them. Until a Developer ID, the grants follow the self-signed "Coast
   Signing" key: anything signed with it keeps them across an update, so that key is guarded like a
   password.

11. **What this trusts.** The Mac app trusts Coast's server: a compromised server, or a leaked
    `RELAY_SECRET`, can raise cards for any student with any reason text and act inside any run
    already allowed, because the Mac cannot check the run's binding itself. A stolen Mac token can hold
    the student's link and return forged screens, which the agent would read; the "linked on another
    Mac" notice is how the student finds out. The relay listens on a port Fly does not publish, and the
    driving bar shows on every Space, display and over full-screen apps. A look of a browser window
    includes its other tabs' titles; that is part of what is sent.

**Not in this decision.** Coast's own model driving the screen, Windows and iPhone, recording the
screen to a file, and any automatic run that starts without the student present.

**Cost.** No model cost to Coast for driving. Build cost: a socket, leases and an internal relay on
the server, image results from `/mcp` (none today), and a guard in the Mac app that has to be right.
Self-signed builds lose their macOS permissions when the signature changes, so a student may grant
them again after an update until the app is signed with a Developer ID.
