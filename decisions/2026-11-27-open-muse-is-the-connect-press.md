---
title: Pressing Open Muse, Use Claude or Use ChatGPT on Coast's page is the Connect press for that chat
date: 2026-11-27
status: accepted
owner: Ari
---

# Open Muse is the Connect press

## Decision

Ari, 2026-11-27, from the extension-first spec (`00-inbox/2026-11-27-extension-first-onboarding-spec.md`, part B).
Amends the **Kept** clause of 2026-11-26 (chat-first is the only way in): the Connect press on Coast's OAuth page
stays, but a press made a moment earlier on Coast's own page, for one named chat, can stand in for it.

1. **The chat buttons are a post.** On a signed-in Coast page, **Open Muse**, **Use Claude** and **Use ChatGPT**
   post to `/chat/open` with the CSRF token. It writes one `oauth_pregrants` row (student, chat, two minutes, unused; Ari chose two over the spec's ten)
   and then opens the chat's link as today (Muse prefilled, Claude's add-connector dialog, ChatGPT's connectors).
   This commit adds the route; the buttons that post to it come with extension-first (part A of the spec).
2. **Authorize goes by itself only for that chat.** `GET /oauth/authorize`, signed in, after `check_authorize`
   (client known, redirect URI registered for it), issues a code with no page when all of these hold:
   - the student has an unused, unexpired pregrant;
   - the redirect URI is the pregrant chat's own OAuth callback as production holds it (`oauth.PREGRANT_CALLBACKS`),
     not just any page on its host;
   - every redirect URI the client registered is that chat's (`oauth.chat_of`), so a client with one real callback
     and one of its own is not let through.
   The grant is spent before the code is issued. Anything else shows the Connect page as before.
3. **One try per press.** The first signed-in `GET /oauth/authorize` after the press spends the grant whether it
   matches or not, so a stray or planted authorize link cannot sit waiting for the right moment. A mismatch shows
   the Connect page.
4. **Hosts come from production.** Read from production `oauth_clients` on 2026-11-27 and pinned in
   `tests/server/test_pregrant.py`: Claude `https://claude.ai/api/mcp/auth_callback` (31 clients), Muse
   `https://agent.meta.ai/api/hatch/oauth/callback` (19; not muse.ai, which the spec guessed), ChatGPT
   `https://chatgpt.com/connector/oauth/<id>` (21, the last path segment is a per-connector id). Any other URI keeps the Connect press.
5. **Storage.** Migration 0191 `oauth_pregrants (student_id primary key, chat, generation, created_at, expires_at,
   used_at)`, row-level security like `oauth_codes` (`private_table`, so `test_schema` and `test_rls_coverage` hold
   it), a secret table for the account export. A new press replaces the student's last in one upsert, so the table
   needs no sweep.
6. **Revoking cancels it.** Disconnecting every connector deletes the press, and the press carries the grant
   generation it was made under: a press from before a revocation matches nothing, and a code issued on it carries
   that old generation, so a revocation landing in between still kills it at the token door (Codex gate pass 1).

## Why

The Connect press is one click and a page between the chat and the agent's first answer. The press on Coast's own
page already says which chat the student wants, a moment before the chat asks.

## Risk accepted

The pinned callback stops a client that is not the chat: its code can only land at the chat's own callback. It does
not stop a real chat flow started by someone else. If, within two minutes of pressing Open Muse, the student opens
another person's Muse authorize link (for example one sent in a message), that person's chat could get the
student's Coast with no click, if the chat's callback does not tie the state to the signed-in chat user. Two
minutes, one use, the first authorize spending the grant, and the chat-specific client check make this narrow; it
is not zero. The Connect page had the same exposure, behind one click.
