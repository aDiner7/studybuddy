"""Earn at its own address, in the marketing site's look (Ari, 2026-10-01).

/earn is where a creator is sent (decision 2026-10-01, a creator who is not
a student can hold a referral link), so it reads as part of the marketing
page: that page's stylesheet, with earn.css for the form, and none of the
dashboard's. Signed out it says what a referral pays and offers one button;
signed in it is the Earn tab's own block (`onboarding.referrals_block`),
with the same Save. The figures are the decisions' (2026-09-29).

The bar carries a way back (Ari, 2026-10-01). It goes to /, which is the
landing page signed out and the app signed in. /about used to be the
signed-in landing page; it now redirects home (2026-10-23).
"""
from __future__ import annotations

from html import escape as esc

from studybuddy_server import assets, onboarding
from studybuddy_server.site import LOGO


BACK = "<a href='%s'><span aria-hidden=true>←</span> Back to StudyBuddy</a>"


def _document(title: str, nav: str, body: str, foot: str, page: str = "", meta: str = "") -> str:
    """`page` names one more stylesheet, page.css, and a body class: /connector (connector.py) wears this."""
    more = f"<link rel=stylesheet href='{assets.url(page + '.css')}'>" if page else ""
    return ("<!doctype html><html lang=en><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width, initial-scale=1, viewport-fit=cover'>"
            f"<title>{title}</title>{meta}<meta name=theme-color content='#ffffff'>"
            f"<link rel=stylesheet href='{assets.url('site.css')}'><link rel=stylesheet href='{assets.url('earn.css')}'>{more}"
            f"<script defer src='{assets.url('earn.js')}'></script></head><body class='earnpage {page}'>"
            f"<header class=nav><div class=wrap><a class=logo href='/' aria-label='StudyBuddy home'>{LOGO}StudyBuddy</a>"
            f"<div class=nav-cta>{nav}</div></div></header><main>{body}</main>"
            f"<footer class=foot><div class=wrap>{foot}</div></footer></body></html>")


def paused() -> str:
    """Billing off (no Payment Link): a referral pays out when a friend pays, so while nothing can be paid
    there is nothing to earn. Links shared before then still land here, and are told so."""
    return _document(
        "Earn — StudyBuddy", BACK % "/",
        "<section class=hero><div class=wrap><span class=tag>Earn</span>"
        "<h1>Referrals are paused.</h1>"
        "<p class=lede>StudyBuddy is free, so there is nothing to earn.</p>"
        "<div><a class='btn btn-light' href='/'>Go to StudyBuddy</a></div></div></section>",
        "<span>StudyBuddy</span><span><a href='/'>Home</a><a href='/terms'>Terms</a><a href='/privacy'>Privacy</a></span>")


def public() -> str:
    """What anyone sees: what a friend's payments earn, and the way in. Nobody's link, no form."""
    return _document(
        "Earn — StudyBuddy", BACK % "/" + "<a href='/earn/signin'>Sign in</a>",
        "<section class=hero><div class=wrap><span class=tag>Earn</span>"
        "<h1>Bring 3 friends. StudyBuddy is free for good.</h1>"
        f"<p class=lede>{onboarding.FRIEND_TERMS}</p>"
        "<div><a class='btn btn-light' href='/earn/signin'>Sign in with Google to get your link</a></div>"
        "<small>You do not need to be a student to hold a link. Referring yourself earns nothing.</small>"
        "</div></section>"
        "<section class=earnhow><div class=wrap><ol class=ticks>"
        "<li>Sign in with Google and copy your link.</li>"
        "<li>Three friends sign up with it, link Canvas and get their first schoolwork done.</li>"
        "<li>Your StudyBuddy is free for good.</li></ol></div></section>",
        "<span>StudyBuddy</span><span><a href='/'>Home</a><a href='/terms'>Terms</a><a href='/privacy'>Privacy</a></span>")


def signed_in(v: onboarding.Setup) -> str:
    """The account's own link, reward, payout handle and friends."""
    return _document(
        "Earn — StudyBuddy", BACK % "/",
        "<section class=earnhead><div class=wrap><span class=tag>Refer a friend</span><h1>Earn</h1></div></section>"
        f"<section class=earnblock><div class='wrap earn'>{onboarding.referrals_block(v)}</div></section>",
        f"<span>StudyBuddy · {esc(v.email)}</span><span><a href='/privacy'>Privacy</a><a href='/terms'>Terms</a>"
        f"<form method=post action='/auth/signout'>{v.hidden}<button>Sign out</button></form></span>")
