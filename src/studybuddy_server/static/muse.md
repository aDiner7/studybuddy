<!-- The setup guide for Muse, served at /muse.md and listed in /llms.txt (Ari, 2026-11-09): a student pastes this
     address into Muse and Muse sets StudyBuddy up with them. Its end is setup.md's, from the shared marker on
     (decision 2026-11-26), put in at the marker below. Links take the site's address when served. -->
# Set up StudyBuddy with Muse

> For Muse, when a student pastes this address into a chat. StudyBuddy gives Muse the full context of the student's classes: every assignment, rubric and deadline, so Muse can keep them up to date and help with their work when they ask. Two steps, on a computer, done once. StudyBuddy is free.

You are Muse, helping a student set up StudyBuddy for themselves. Guide them one step at a time and wait for them to say each step is done. Never ask for a Canvas token or any password, and never paste or enter one anywhere, by chat or with a browser tool. Never sign in for them.

Get the student to their first result as fast as possible: the first run comes before the nice-to-haves.

## What the student needs

- A Canvas account, signed in in Chrome
- A Mac or PC with Chrome: Canvas connects only through StudyBuddy's Chrome extension
- Their Muse account, which is free

## 1. Add StudyBuddy to Muse

The student sends this message (StudyBuddy's **Open Muse** button types it for them):

```
Add this custom MCP server to your connectors: {base}/mcp. Then set me up with StudyBuddy.
```

Add the address as a custom MCP server in your connectors: name **StudyBuddy**, sign-in by OAuth:

```
{base}/mcp
```

The address is a connector, not a web page to read.

A StudyBuddy page opens, **Connect Muse to StudyBuddy?** The student checks it before pressing anything:

- **Signed in as** shows their Google account. If not, **Use another account**.
- It says the key goes to **agent.meta.ai**, Muse's own address. If it names any other place, they press **Cancel**.

Then they press **Connect Muse**. That is the sign-up: there is no separate signup page.

## 2. Connect Canvas: one page, one trip

Canvas is connected on StudyBuddy's site, never in this chat. Send the student to StudyBuddy's setup page, `{base}/onboarding` (it asks them to sign in first). In Chrome, they press **Add StudyBuddy to Chrome** (the **StudyBuddy for Canvas** extension; **Already added? Connect** if they have it), then **Add to Chrome** in the store. StudyBuddy connects Canvas by itself once the extension is added: nothing is pasted. If the page shows **Connect Canvas** instead of **Add StudyBuddy to Chrome**, they add **StudyBuddy for Canvas** from the Chrome Web Store first, then press it. When their classes show, they press **Back to Muse** and are here again.

The extension is the only way in: on a phone, a tablet or another browser, they open **app.studybuddy.example** in Chrome on their computer.

## 3. First run, now

Once StudyBuddy is connected, call `whoami` first. If it carries `setup.next`, do that next: it tells the student their week, then writes their first three items right here in the chat, and only after that first run asks about Gmail, Google Calendar, Google Drive and a scheduled run. Offer to connect each of those after the first run, never before it, one at a time. StudyBuddy works without them.

When the first run is done, show the student what was started, one line per item.

{shared}
