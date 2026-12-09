---
title: The welcome links the card, and the card shares with an invite
date: 2026-10-04
status: accepted
owner: Ari
---

Amends "The member welcome is an Inbox message" (2026-10-03) on its last
point, that a message is plain text and so names where the card is instead
of linking it (Ari, 2026-10-04).

- The welcome keeps its words and gains a link, See your card, under it.
  `messages.link` (migration 0088) holds a path on Coast only, so a message
  can never send a student off Coast; `claim_member_no` sends the welcome
  with `/member/card`, and every welcome already sent gets it.
- The card is a page in Claude: `/member/card` leaves the site-only list, so
  the welcome's link and Settings' Your card open it on the student's page,
  and its script rides with the page's own.
- Share, where the phone can share a picture, sends the card with "Join me"
  and the student's own `/r/<code>` link. Elsewhere Save stays. The card
  shows as that picture, meant so a long press saves it where a download does
  not land; a live press on a phone, inside Claude, is still owed.
- The card prints Coast's Instagram handle under the tagline, and no address.
  An Instagram story keeps the picture and drops the link, so a story names
  Coast without crediting the student; the personal link travels in
  Messages, WhatsApp and the like. No address until Coast has a domain of
  its own (Ari, 2026-10-04): `coast-school.fly.dev` reads as a test site,
  and saved cards keep whatever they printed.
- Still never on the card: the email and the total of members. Nothing is
  public: there is no card page for anyone but its student.
