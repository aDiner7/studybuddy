---
title: The landing page is the Muse-first redesign, and it waits on paid billing to go live
date: 2026-11-08
status: accepted
owner: Ari
---

Ari, 2026-11-08, handing over Grok's mock-up (`coast-landing-handoff.zip`):
"The copy is final." Then: "keep the copy but improve the design", "change
the italic and underlined words to a bolder font that's strong and
masculine", "add the underline and motion back to the hero", and "port it".

## Decision

`/` for a signed-out visitor is the redesign: "The AI that lives in your
Canvas and applies to 100s of internships in one click." It sells Coast as
running on Muse (decision 2026-11-08, Muse first), quotes a 7-day free trial
then $7.99/month, and calls only Muse free.

- Grok's words are kept. The exceptions are lines that only made sense in a
  mock-up: "Preview only", "Unpublished design preview", "Mockup only —
  … placeholders", the FAQ's "still need to be verified" sentence, the
  placeholder "How do I cancel?" answer (the question is dropped until
  billing gives it a real answer), and the disabled email form.
- "Email me the Mac link" (Ari, 2026-11-08: point it at the Chrome extension)
  is "Get Coast for Chrome", a link to the Coast for Canvas Web Store item.
  The closing section offers that link and the trial; it collects nothing.
- Every trial button goes to `/signup`; Sign in is `/auth/google`.
- The page carries its own bar and footer, its own `landing.css` and
  `landing.js`, and three self-hosted faces (Bricolage Grotesque, Geist,
  Archivo). The other public pages keep `SiteChrome` and `site.css`.
- The member number, Finn on the card, the demo video, the real week and
  the rewriter box leave the page. `/member/next` still answers, and Finn's
  perch for `/finn/perch` moves to `finn-perch.html`.

## It does not deploy before billing

Coast has been free since 2026-10-03, so the page's price is not yet true.
This change merges, but master is not deployed with it until paid billing is
back: a decision superseding 2026-10-03-coast-is-free, a $7.99 Payment Link
set on Fly, a 7-day trial, and expiry and purge switched back on.

`/llms.txt` still describes the free community; it changes with billing.
