---
title: Coast is $4.99 a month after a 7-day free trial
date: 2026-11-12
status: accepted
owner: Ari
---

# Coast is $4.99 a month after a 7-day free trial

Supersedes the price in [Coast is $7.99 a month](2026-11-08-coast-is-seven-ninety-nine-a-month.md). Everything else in that decision stands: a 7-day free trial that needs no card and starts at the student's agent's first call, only Muse is called free, founders stay comped.

## Decision

Ari, 2026-11-12: Coast is $4.99 a month.

- **Stripe.** A new $4.99/month price on the existing Coast product (prod_VG8vAhO7uy5Pmw) and a new Payment Link with the same settings as the $7.99 one: no tax collection, no promotion codes, no Stripe trial, Subscribe, redirect to https://usecoast.app/onboarding (plink_1Ub4LlL3gj0KjS1ng5ZRv0sr). The site switches to it through COAST_PAYMENT_LINK and COAST_PAYMENT_LINK_ID when this change deploys, and the $7.99 link is deactivated then.
- **Current subscribers move to $4.99.** On the day there were none: Stripe showed no active subscriptions (two cancelled), and the $7.99 link had taken no payment.
- **Everywhere the price is said** moves to $4.99: the landing page and its Markdown, How it works, the AIApply comparison, the setup and Muse guides, onboarding, the signed-in pages, the answer and connector pages, shared notes, the structured data agents read, and the terms (effective 2026-11-12).
- **The referral free month** is a $4.99 credit, and the admin page counts revenue at $4.99 (`admin.PRICE_CENTS = 499`).

## What it costs

The creator commission stays $3 on a referred student's first charge and $1 on charges 2 to 12 (decision 2026-11-10). After Stripe's fee (about $0.44 at this price), a creator-referred first month now leaves about $1.55 instead of about $4.55, and later months about $3.55. If that margin is too thin the commission is the next thing to change, by a new decision.
