"""The connector pages: the consent screen an agent opens when the student
adds StudyBuddy, the handoff back to it, and the refusal.

Same world as the dashboard and the marketing page (DESIGN.md): the brand
on its own line, one narrow column, the question as the headline, what the
agent may do as hairline rows, one filled accent button. No inline style;
studybuddy.css carries the .connect rules.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

import html

from studybuddy_server import assets

from studybuddy_server.oauth import MAC_CLIENT_ID
from studybuddy_server.onboarding import CREATOR_TERMS, FRIEND_TERMS

esc = html.escape

FOOT = "<p class=foot><a href='/privacy'>Privacy</a><a href='/terms'>Terms</a></p>"


def _shell(body: str) -> str:
    return f"<section class=connect><a class=brand href='/'>StudyBuddy</a>{body}{FOOT}</section>"


def consent(client_name: str, email: str, hidden: str, fields: str, redirect_uri: str = "", client_id: str = "") -> str:
    """The question, the three facts, Connect and Cancel, the account. The
    host the code is handed to is shown under the name: any https client
    may register under any name, so the host is the fact a student can
    check (security audit 2026-09-14)."""
    name = esc(client_name or "this app")
    host = urlsplit(redirect_uri).hostname or ""      # hostname, never netloc: userinfo could spell claude.ai@evil
    goes = f"<p class=host>After you connect, {name} receives its key at <b>{esc(host)}</b>. If that is not where your agent lives, cancel.</p>" if host else ""
    if client_id == MAC_CLIENT_ID:
        # The app is StudyBuddy itself on the student's Mac, so this says what it can really do.
        lede = f"<p class=lede>{name} is StudyBuddy on this Mac: it opens your whole StudyBuddy account here.</p>"
        terms = ("<ul class=terms><li><b>It can do</b> everything you can do on StudyBuddy, signed in as you.</li>"
                 "<li><b>It sees your screen</b> only when you ask it to, and sends that one picture to be explained.</li>"
                 "<li><b>Only approve this</b> if you just opened StudyBuddy for Mac yourself.</li></ul>")
    else:
        lede = (f"<p class=lede>{name} will work on your account when you ask: read what is staged for it, "
                "write the notes, quizzes and drafts back, and report what it did.</p>")
        terms = ("<ul class=terms>"
                 "<li><b>It reads</b> your courses, calendar, grades and the work staged for it.</li>"
                 "<li><b>It writes</b> notes, quizzes and homework drafts to your account, for you to review.</li>"
                 # The whole grant, said here since the page has no choice (security review, 2026-11-19).
                 "<li><b>It also</b> works in Careers, hides or shows a class and saves your setup. You can narrow "
                 "what it may do in Settings.</li>"
                 "<li><b>It never sees</b> your Canvas token, and nothing it writes reaches Canvas.</li>"
                 "</ul>")
    return _shell(
        f"<h1>Connect {name} to StudyBuddy?</h1>"
        # The account first (Ari, 2026-10-04): the browser's signed-in account is the one connected,
        # and a reconnect after ending a test account quietly connected his main one.
        f"<p class=account>Signed in as <b>{esc(email)}</b>. {name} connects to this account. "
        "<button class=quiet form=switch>Use another account</button></p>"
        f"{lede}{terms}{goes}"
        f"<form method=post action='/oauth/authorize'>{hidden}{fields}"
        f"<button class=primary name=decision value=approve>Connect {name}</button>"
        "<button class=quiet name=decision value=deny>Cancel</button></form>"
        f"<form id=switch method=post action='/oauth/switch'>{hidden}{fields}</form>"
        f"<p class=who>You can disconnect {name} any time from Settings.</p>")


def handoff(client_name: str, url: str) -> str:
    name = esc(client_name)
    return _shell(f"<h1>Returning to {name}.</h1><p class=lede>If this page stays, "
                  f"<a href='{esc(url, quote=True)}'>continue</a>.</p>")


def chooser() -> str:
    """A signed-out connect while a reviewer password is set (decision 2026-11-03): Google, as every
    student signs in, or the directory reviewer's account. Both come back to the connect question."""
    return _shell("<h1>Sign in to StudyBuddy</h1>"
                  "<p class=lede>Sign in to connect your agent to your StudyBuddy account.</p>"
                  "<p class=lede><a class='btn primary' href='/auth/google'>Continue with Google</a></p>"
                  "<p class=lede>Reviewing StudyBuddy for a directory? <a href='/reviewer'>Sign in with the reviewer "
                  "account</a>.</p>")


def reviewer_form(token: str, error: str = "") -> str:
    """The reviewer's email and password, from the directory submission's test credentials."""
    said = f"<p class=lede role=alert>{esc(error)}</p>" if error else ""
    return _shell("<h1>Reviewer sign-in</h1>"
                  "<p class=lede>For app directory reviewers. Students sign in with Google.</p>" + said +
                  f"<form class='pick signin' method=post action='/reviewer'><input type=hidden name=csrf value='{esc(token, quote=True)}'>"
                  "<label>Email <input type=email name=email autocomplete=username required></label>"
                  "<label>Password <input type=password name=password autocomplete=current-password required></label>"
                  "<p class=actions><button class=primary>Sign in</button><a class=quiet href='/auth/google'>Use Google instead</a></p>"
                  "</form>")


@dataclass
class Account:
    """What the signed-in page shows that the setup view does not hold (decision 2026-11-09)."""
    email: str
    name: str
    member_no: int | None          # claimed at the agent's first call (0105), so not the order of sign-up
    since: date | None             # the day that number was claimed
    agent: str                     # the client that last called: Muse, Claude, ChatGPT
    last_call: datetime | None
    canvas_at: datetime | None     # the newest Canvas snapshot, by token or by Chrome
    now: datetime


CANVAS_STALE = timedelta(days=1)
AGENT_QUIET = timedelta(hours=48)  # two nights without a call


def agent_name(label: str | None) -> str:
    """One of StudyBuddy's own names for the client that last called, never the client's words: the label is the
    agent's own (calls._label), so it only picks among these."""
    low = (label or "").lower()
    return next((n for k, n in (("muse", "Muse"), ("chatgpt", "ChatGPT"), ("claude", "Claude")) if k in low), "")


def _ago(at: datetime, now: datetime) -> str:
    s = max(0, int((now - at).total_seconds()))
    n, unit = ((s // 86400, "day") if s >= 86400 else (s // 3600, "hour") if s >= 3600 else (max(1, s // 60), "minute"))
    return f"{n} {unit}{'' if n == 1 else 's'} ago"


def _status(dot: str, name: str, sub: str, act: str = "") -> str:
    return f"<li><div><span class='dot {dot}'></span><b>{esc(name)}</b><div class=sub>{sub}</div></div>{act}</li>"


def account_page(a: Account, v, hidden: str) -> str:
    """/ for a student in a browser (decision 2026-11-09): the member card, the referral link and the people it
    brought, whether StudyBuddy is working, sign out and delete. Never coursework, which is Muse's chat and Drive.
    `v` is the setup view (onboarding.Setup): the link, the friends and the plan, as Settings computes them."""
    agent = a.agent or "your agent"
    since = f"Member since {a.since.day} {a.since:%b %Y}" if a.since else ""
    card = (f"<div class=acard><div><div class=tag>StudyBuddy member</div><div class=no>#{int(a.member_no)}</div></div>"
            if a.member_no else
            f"<div class=acard><div><div class=tag>StudyBuddy member</div><p>Your number comes with {esc(agent)}'s first call.</p></div>"
            ) + f"<div class=who><b>{esc(a.name or a.email)}</b>{since}</div></div>"
    out = ["<h1>Your StudyBuddy</h1>",
           # No page in any chat (decision 2026-11-22): the work is in the chat.
           f"<p class=lede>Your work happens in {esc(agent)}. This page is your membership and whether StudyBuddy is running.</p>",
           card]
    if v.referral:
        out.append("<h2>Your link</h2>"
                   f"<div class=copy><code>{esc(v.referral)}</code><button type=button class=copybtn data-copy>Copy</button></div>"
                   + f"<p class=note>{CREATOR_TERMS if v.creator else FRIEND_TERMS}</p>")
        friends = v.friends or []
        paying = sum(1 for f in friends if f["paid"])
        months = v.owed_months + v.given_months
        rows = "".join(
            f"<li><div>{esc(f['email'])}</div><span class='chip{' paying' if f['paid'] else ''}'>"
            + ("Paying" if f["paid"] else "Signed up") + "</span></li>" for f in friends)
        out.append("<h2>People you brought</h2>"
                   f"<div class=count><div><b>{len(friends)}</b>signed up</div><div><b>{paying}</b>paying</div>"
                   + (f"<div><b>${(v.owed + v.paid) / 100:.0f}</b>earned</div></div>" if v.creator else
                      f"<div><b>{months}</b>free month{'' if months == 1 else 's'} earned</div></div>")
                   + (f"<ul class=rows>{rows}</ul>" if rows else "<p class=note>No one yet.</p>"))
    if a.canvas_at is None:
        canvas = _status("warn", "Canvas", "StudyBuddy has not read Canvas yet.",
                         "<a class='btn' href='/onboarding'>Check Canvas</a>")
    elif a.now - a.canvas_at > CANVAS_STALE:
        canvas = _status("warn", "Canvas", f"Last read {_ago(a.canvas_at, a.now)}.",
                         "<a class='btn' href='/onboarding'>Check Canvas</a>")
    else:
        canvas = _status("ok", "Canvas", f"Read {_ago(a.canvas_at, a.now)}.")
    name = a.agent or "Your agent"
    if a.last_call is None or a.now - a.last_call > AGENT_QUIET:
        said = f"Last called StudyBuddy {_ago(a.last_call, a.now)}." if a.last_call else "Has not called StudyBuddy yet."
        agent_row = _status("warn", name, said, "<a class='btn' href='/onboarding'>Set up nightly runs</a>")
    else:
        agent_row = _status("ok", name, f"Last called StudyBuddy {_ago(a.last_call, a.now)}.")
    drive = _status("none", "Drive", "Your notes, quizzes and drafts.",
                    "<a class='btn' href='https://drive.google.com/' target=_blank rel=noopener>Open Drive</a>")
    plan = ""
    if v.plan is not None:
        subscribe = bool(v.checkout) and (v.state != "active" or bool(v.trial_ends and v.no_card))
        plan = _status("warn" if v.state == "expired" else "ok", "Plan", esc(f"StudyBuddy: {v.plan}")
                       + ("" if v.founding or v.unlocked or not v.checkout else
                          ", then $4.99 a month" if v.trial_ends else ", $4.99 a month"),
                       f"<a class='btn primary' href='{esc(v.checkout, quote=True)}'>Subscribe</a>" if subscribe else
                       "<a class='btn primary' href='/earn'>Bring 3 friends</a>"
                       if v.referrals and not (v.founding or v.unlocked) and (v.state == "expired" or v.trial_ends) else "")
    out.append(f"<h2>Is StudyBuddy working</h2><ul class='rows status'>{canvas}{agent_row}{drive}{plan}</ul>")
    out.append("<h2>Account</h2><div class=acct>"
               f"<div class=arow><span>Signed in as {esc(a.email)}.</span><form method=post action='/auth/signout'>{hidden}"
               "<button>Sign out</button></form></div>"
               "<details class=delacct><summary class='btn danger'>Delete my account</summary>"
               "<p>This is permanent: every grant to StudyBuddy is revoked, the Canvas token destroyed, and your coursework, "
               "grades and preferences removed. Course data stays pooled.</p>"
               f"<form method=post action='/settings/delete'>{hidden}"
               "<input type=hidden name=confirm value=yes><button>Yes, delete my account</button></form> "
               "<a href='/'>Cancel</a></details></div>")
    return f"<section class='connect account'><a class=brand href='/'>StudyBuddy</a>{''.join(out)}{FOOT}</section>"


def refusal(description: str) -> str:
    return _shell(f"<h1>Cannot connect.</h1><p class=lede>{esc(description)}</p>"
                  "<p class=lede><a href='/onboarding'>Back to setup</a></p>")


def extension_consent(email: str, canvas: str, hidden: str, auto: str = "", until: int = 0) -> str:
    """Connect Chrome (decision 2026-10-12), which the extension opens itself the moment it is installed: the
    question, what it reads, sends and never sees as three rows, one button (mock-up approved 2026-10-13).
    `auto`: the student's signed press of Add StudyBuddy to Chrome on setup, so the form goes by itself once the
    extension is here, until `until` (ms since the epoch), and the post proves the press (decision 2026-11-26)."""
    where = f" at {esc(canvas.removeprefix('https://'))}" if canvas else ""
    return _shell(
        "<h1>Connect Chrome to StudyBuddy?</h1>"
        "<p class=lede>The StudyBuddy extension will read your Canvas once a day, signed in as you, and send what is "
        "new to your StudyBuddy.</p>"
        "<ul class=terms>"
        f"<li><b>It reads</b> your classes, slides and assignments{where}.</li>"
        "<li><b>It sends</b> them to your StudyBuddy account only, kept private to you.</li>"
        "<li><b>It never sees</b> your Canvas password, and changes nothing in Canvas.</li>"
        "</ul>"
        f"<form method=post action='/canvas/ext/connect'"
        + (f" data-auto data-until={int(until)}>{hidden}<input type=hidden name=auto value='{esc(auto)}'>" if auto
           else f">{hidden}") +
        "<button class=primary>Connect</button><a class='btn quiet' href='/'>Cancel</a></form>"
        f"<p class=who>Signed in to StudyBuddy as {esc(email)}.</p>"
        + (f"<script src='{assets.url('extension-connect.js')}'></script>" if auto else ""))


def extension_school(email: str, schools: list[tuple[str, str, bool]], hidden: str, error: str = "",
                     query: str = "", truncated: bool = False) -> str:
    """Before Connect can hand the extension the school's Canvas address, a student who never chose a school
    picks one (incident 2026-10-22: a no-school student pressed Connect Chrome and the extension stopped with
    an empty Canvas address). StudyBuddy seeds ~1700 schools (migration 0138), so the chooser is a search, not a
    wall of radios: the student types their school's name, StudyBuddy shows the matches (`schools`, already capped),
    and `truncated` says more were cut so they should narrow. The search form is a plain GET, so it works with
    no JavaScript. And because no student should ever be stuck behind the list (decision 2026-10-23), the
    "my school isn't listed" form is always there to give a Canvas address StudyBuddy proves and adds. Saving
    returns to Connect and proceeds."""
    alert = f"<p role=alert>{esc(error)}</p>" if error else ""
    q = (query or "").strip()
    search = (
        "<form method=get action='/canvas/ext/school' class=find role=search>"
        f"<label>Find your school<input name=school type=search value='{esc(q, quote=True)}' "
        "autocomplete=off autocapitalize=off spellcheck=false "
        "placeholder='Start typing your school name'></label>"
        "<div class=actions><button class=primary>Search</button></div></form>")
    if not q:
        results = "<p class=hint>Search for your school by name, or add it below.</p>"
    elif schools:
        rows = "".join(
            f"<li><label><input type=radio name=university value='{esc(slug, quote=True)}'"
            f"{' checked' if i == 0 else ''}> <b>{esc(name)}</b>"
            # A self-serve school is named by its Canvas host and has not been vetted; say so (text is a fixed
            # literal, and the host-derived name beside it is escaped) so nobody reads it as a verified school.
            f"{' <span class=added-by-student>added by a student</span>' if added else ''}</label></li>"
            for i, (slug, name, added) in enumerate(schools))
        more = "<p class=hint>Showing the first matches — type more of the name to narrow.</p>" if truncated else ""
        results = (f"<form method=post action='/canvas/ext/school' class=pick>{hidden}"
                   f"<ul class=schools>{rows}</ul>{more}"
                   "<div class=actions><button class=primary>Continue</button>"
                   "<a class='btn quiet' href='/'>Cancel</a></div></form>")
    else:
        results = f"<p class=hint>No school matches “{esc(q)}”. Add yours below.</p>"
    body = ("<p class=lede>Pick your school so StudyBuddy knows which Canvas the extension reads.</p>"
            + alert + search + results)
    return _shell(f"<h1>Choose your school</h1>{body}{_custom_school(hidden, True)}"
                  f"<p class=who>Signed in to StudyBuddy as {esc(email)}.</p>")


def _custom_school(hidden: str, have_list: bool) -> str:
    """The "my school isn't listed" form (decision 2026-10-23): the student's Canvas address only. StudyBuddy proves
    it is a genuine Canvas instance server-side, then names the school by its Canvas host and flags it as added
    by a student — no name is asked for, so nobody can give a self-serve school an institution's name it hasn't
    earned (anti-impersonation)."""
    lead = ("Not in the list? " if have_list else "")
    return (
        "<details class=custom-school>"
        f"<summary class='btn quiet'>{lead}My school isn't listed</summary>"
        "<form method=post action='/canvas/ext/school/add' class=pick>"
        f"{hidden}"
        "<p class=lede>Enter the address you open Canvas at — for example "
        "<code>canvas.yourschool.edu</code> or <code>yourschool.instructure.com</code>.</p>"
        "<label>Your Canvas address<input name=canvas_url type=text inputmode=url autocapitalize=off "
        "autocomplete=off spellcheck=false placeholder='canvas.yourschool.edu' required></label>"
        "<div class=actions><button class=primary>Add my school</button>"
        "<a class='btn quiet' href='/'>Cancel</a></div></form></details>")


def extension_reading(back: tuple[str, str] | None = None, chats: str = "") -> str:
    """After Connect: the first send, followed live by extension-connect.js, which polls /canvas/ext/status and
    reads how the extension's own send went (connect.js sets it on the page). Without the extension the page
    says so after a few seconds."""
    return _shell(
        "<div id=extread data-state=busy role=status aria-live=polite>"
        "<h1 data-when=busy>Reading your Canvas…</h1>"
        "<h1 data-when=ok hidden>Canvas is connected</h1>"
        "<h1 data-when=signin hidden>Sign in to Canvas</h1>"
        "<h1 data-when=missing hidden>Add the extension first</h1>"
        "<h1 data-when=permission hidden>Allow StudyBuddy to read Canvas</h1>"
        "<h1 data-when=other hidden>Canvas didn't answer</h1>"
        "<h1 data-when=slow hidden>Still reading your Canvas</h1>"
        "<p class=lede data-when=busy>The extension is listing your classes, slides and assignments. This takes "
        "a minute; you can leave it running.</p>"
        # How far along (2026-10-24): an extension from 0.3.1 reports each step; the bar stays hidden for an older
        # one, which reports none, and the lede above stands alone.
        "<div data-when=busy><div class=extbar id=extbar hidden role=progressbar aria-label='Reading your Canvas' "
        "aria-valuemin=0 aria-valuemax=100 aria-valuenow=0><span></span></div>"
        "<p class=extstep id=extstep aria-live=polite></p></div>"
        "<p class=lede data-when=ok hidden><span id=extsum></span> Your agent starts on them tonight.</p>"
        "<p class=lede data-when=signin hidden>Canvas signed you out in this browser. Open Canvas and sign in; "
        "StudyBuddy sends the moment you do.</p>"
        "<p class=lede data-when=missing hidden>This browser doesn't have StudyBuddy for Canvas yet. Add it, and it "
        "brings you back here.</p>"
        # The school is granted at Connect, not at install (2026-10-24): the extension opened its Allow tab.
        "<p class=lede data-when=permission hidden>Press Allow in the StudyBuddy for Canvas tab Chrome just opened, "
        "then come back here: your classes show the moment they arrive. Closed it? Press the extension's icon "
        "in your toolbar.</p>"
        # The extension's own words for what went wrong (a Stop's "base", a Refused school, anything else):
        # extension-connect.js fills #extmsg from data-studybuddy-ext-last-message when the extension reports one,
        # and falls back to this copy for an older extension that sends only the kind (incident 2026-10-22).
        "<p class=lede data-when=other hidden><span id=extmsg>The extension couldn't read Canvas this time.</span> "
        "Try again from the extension's icon in your toolbar, or <a href='/canvas/ext/connect?pick=1'>pick your "
        "school again</a> if StudyBuddy has the wrong one.</p>"
        "<p class=lede data-when=slow hidden>This is taking longer than usual. You can close this page: the "
        "extension finishes on its own, and its icon in the toolbar says how it went.</p>"
        "<ul class=terms id=extclasses hidden></ul>"
        # Back to the chat the student came from, Set me up typed in (decision 2026-11-26), in its own tab and only on a
        # press. None connected yet: on to setup, which shows the chat step, by itself a moment after the classes show
        # (walk 2026-11-27).
        + (f"<p class=lede data-when=ok hidden><a class='btn primary' href='{esc(back[1])}' target=_blank "
           f"rel=noopener>Back to {esc(back[0])}</a></p>" if back else
           f"<div data-when=ok hidden>{chats}</div>" if chats else
           "<p class=lede data-when=ok hidden><a class='btn primary' href='/onboarding' data-go>Continue</a></p>") +
        "<p class=lede data-when=signin hidden><a class='btn primary' id=extcanvas href='#' target=_blank rel=noopener>Open Canvas</a></p>"
        "</div>")
