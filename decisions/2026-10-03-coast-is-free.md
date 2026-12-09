---
title: Coast is free; the student brings a Claude or ChatGPT account
date: 2026-10-03
status: accepted
owner: Ari
---

# Coast is free; the student brings a Claude or ChatGPT account

Supersedes [Coast is fifteen dollars a month](2026-09-14-coast-is-fifteen-dollars-a-month.md), and with it the free trial and the referral rewards that rode on payment.

**Context.** Since Muse was retired the same day, the writing happens in the student's own Claude (Pro, Max or Team) or ChatGPT (Plus) account, which the student already pays for. Ari, 2026-10-03: Coast is free, and you need a Claude or ChatGPT account. The marketing page was rewritten in the brand kit's voice to say so (plan `00-inbox/2026-10-03-coast-is-free-plan.md`, approved).

**Decision.**
- Billing is off by configuration: `COAST_PAYMENT_LINK`, `COAST_PAYMENT_LINK_ID` and `COAST_BILLING_PORTAL` are unset on Fly. Drafting never waits for a trial, no checkout is offered, and Earn says "Coast is free now."
- With billing off, no account runs out and none is purged. The nightly expiry and the 30-day purge run only while a Payment Link is set. Migration 0085 reopens any account that had expired.
- The sign-up page and the terms say Coast is free and name the paid AI plan the student needs. The terms drop the referral and refund sections.
- The billing, referral and Stripe code stay. Charging can come back by setting the link again, with a new decision.

**Cost.** Coast earns nothing from students. The student still pays Claude or OpenAI about $20 a month, and the page and FAQ say so plainly.
