"""The setup page: one step to a working account per page; and the public
signup page that leads to it.

One step per page (decision 2026-09-28): /onboarding shows the first step
the account has not passed (current_step) and nothing else, and moves on
by itself when it is done. The options (Google, recordings, the plan) are
Settings rows, rendered from the same blocks. The dashboard's shape
(DESIGN.md): the brand line on top with the account at its right, "Set up
StudyBuddy" as a heading on a rule with "Step n of N" beside it, the step as a
hairline row carrying the weight, the dashboard's footer. A step that sends the student elsewhere leads with
the button that opens the other site and numbers what to press there;
every URL and prompt sits behind a copy button (studybuddy.js). The agent step
is a menu of Muse, ChatGPT and Claude with none picked (decision 2026-11-22): the choice is saved on change
(studybuddy.js submits the form) and only the chosen chat's steps are shown. Nothing else is asked here: the chat
says the week, writes the first notes and asks its few questions after them. No inline style: studybuddy.css carries
the .setup rules.
"""
from __future__ import annotations

import html
import os
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from dataclasses import dataclass, field
from urllib.parse import quote

from studybuddy_server import agentpath, assets, finn, follow, naming, oauth

# StudyBuddy for Canvas on the Chrome Web Store (decision 2026-10-12), the only way to connect Canvas since 2026-11-27.
# Unset (a test, the sandbox), the Connect Canvas step names the extension without a store link.
EXTENSION_URL = os.environ.get("STUDYBUDDY_EXTENSION_URL", "").strip()


# The night's hour, StudyBuddy's own, from the study time (G1): the agent drafts an hour later (mcp.agent_hour), so the
# work is there well before a morning studier wakes; later for an evening one, from fresher Canvas.
NIGHT_HOURS = {"morning": 1, "afternoon": 2, "evening": 3}


def night_hour(window: str) -> int:
    return NIGHT_HOURS.get(window, 2)


PHONE_MARKS = ("Mobile", "Android", "iPhone", "iPad", "CriOS")


def is_phone(user_agent: str | None) -> bool:
    """A phone or tablet: no browser there installs StudyBuddy for Canvas (2026-11-27). An iPad asking for the desktop
    site says Macintosh and is not caught here; the Canvas step still tells it Chrome on a computer."""
    ua = user_agent or ""
    return any(m in ua for m in PHONE_MARKS)


def is_chrome(user_agent: str | None) -> bool:
    """Desktop Chrome or a browser that installs from the Chrome Web Store (Edge, Brave and Opera say Chrome/
    too). Not a phone or tablet: Chrome there takes no extensions. Firefox and Safari do not say Chrome/."""
    ua = user_agent or ""
    return "Chrome/" in ua and not is_phone(ua)


def on_a_computer() -> str:
    """What a phone sees at /signup, and at setup before Canvas is connected (decision 2026-11-27): StudyBuddy for Canvas
    is the only way in, and it runs in Chrome on a computer."""
    step = _step("now", 1, "Start StudyBuddy on your computer",
                 f"<p>{NEEDS_CHROME} Open <b>app.studybuddy.example</b> in Chrome on your Mac or PC to start.</p>"
                 "<p class=dim>Once you are set up, StudyBuddy works in your chat on your phone too.</p>")
    return (f"<div class='setup wizard'><section><div class=shead><h1>Start StudyBuddy</h1><span>On a computer</span></div>"
            f"<ol class=steps>{step}</ol></section></div>")

esc = html.escape
CAMPUS = ZoneInfo("America/New_York")


@dataclass
class Setup:
    email: str
    state: str
    base_url: str
    hidden: str                       # the CSRF field
    canvas_user_id: int | None
    canvas_origin: str | None         # the university's Canvas (a token student's, for POST /onboarding/canvas)
    error: str = ""                   # a message under the token form
    token_lapse: bool = False         # the stored token is about to lapse or Canvas refused it (token_health.lapsing)
    feed_once: str | None = None      # the feed URL, shown this once
    has_feed: bool = False
    connections: int = 0              # live connector grants
    clients: list[str] = field(default_factory=list)   # the connected agents, as they named themselves
    grants: list = field(default_factory=list)   # oauth.grants rows: family, client_id, name, scopes (Settings' scope form)
    agent_called: datetime | None = None   # the last real call from any of them (oauth.last_agent_call)
    agent_calls: list[tuple[str, datetime | None]] = field(default_factory=list)   # each agent's own last call
    first_call: datetime | None = None     # the agent's first tool call ever (milestone agent_connected)
    added_here: bool = False               # Canvas linked before that first call: the student saw Add StudyBuddy (2026-10-08)
    waiting: int = 0                  # work items queued for the agent
    first_artifact: bool = False      # the agent has written at least one thing (a submission exists): G2 activation
    agent: str = "claude"             # the saved preference: claude or chatgpt
    agent_chosen: bool = True         # the student picked one: step 2 shows no app's steps until they do (2026-10-11)
    run_hour: int = 2                 # StudyBuddy's own hour (Settings); the agent's is the one after
    run_tz: str = "America/New_York"  # the student's zone, else the university's
    google: str = ""                  # "ok", "broken" or ""
    google_email: str | None = None
    google_extras: bool = False       # the grant carries Calendar as well as Docs
    helper_once: str | None = None
    helpers: int = 0
    plan: str | None = None           # None when billing is off
    referral: str = ""                # the link the student shares: their code, no account
    checkout: str = ""                # their own subscribe button: the account that presses it
    portal: str = ""                  # Stripe's customer portal, where the subscription is cancelled
    support: str = ""                 # the support address: the cancel route when there is no portal
    owed: int = 0                     # cash, in cents; a free month is counted below, not here
    paid: int = 0
    owed_months: int = 0
    given_months: int = 0
    creator: bool = False             # cash per paying student (decision 2026-11-10)
    payout: str = ""
    reward: str = "month"             # a free month, the only reward since 2026-11-08
    founding: bool = False            # an account from before billing came back: comped for good (0166)
    unlocked: bool = False            # three activated friends: free for good (decision 2026-11-16)
    referrals: bool = False           # STUDYBUDDY_REFERRALS: off, StudyBuddy is totally free (decision 2026-11-21)
    charged: bool = False             # has paid StudyBuddy at least once, so may still hold a Stripe subscription
    subscribed: bool = False          # Stripe opened something for them, $0 or not: it can still bill (Codex pass 1)
    friends: list = field(default_factory=list)   # billing.friends: masked, with paid charges and rewards
    trial_ends: date | None = None    # the free week's last day, while it runs (decision 2026-09-25)
    no_card: bool = False             # that week opened at sign-up: no subscription yet (decision 2026-09-29)
    trial_ended: date | None = None   # that week's last day, once it is over and nothing was paid (decision 2026-09-30)
    run: dict | None = None           # the student's latest job, with its run (jobs.latest_run_job)
    courses: list[str] = field(default_factory=list)   # the classes, the second the paste lands
    classes: list = field(default_factory=list)   # (course id, name, finn_on), this term's: the ones Finn may work on (plan 2026-10-08)
    hide_list: list = field(default_factory=list)   # (course id, name, hidden), this term's, the hidden ones too (COAST-60)
    back: str = ""                    # the surface these blocks are rendered on: "" the wizard, "settings" Settings
    goal: str | None = None           # None until the Meet Finn page is answered or skipped; setup writes improve, Settings changes it (2026-10-04)
    agent_name: str | None = None     # what the student calls their agent; None is Finn (naming)
    instagram: str | None = None      # the student's Instagram handle (the follow gate)
    feed_skipped: bool = False        # Skip pressed on the calendar page (decision 2026-10-01)
    study_window: str = "evening"
    ready: list = field(default_factory=list)   # the first run's items, (title), oldest first, at most three
    ready_more: int = 0               # queued beyond those three
    due: list = field(default_factory=list)     # (title, "tomorrow") for the next seven days, soonest first
    replay: bool = False              # Settings' Replay setup: every step, done or not
    agent_path: bool = False          # on the agent-path switch: set up inside Claude (plan 2026-10-02)
    in_claude: bool = False           # drawn on the page in Claude, where Run Finn now runs on Today (audit 2026-10-04)
    chrome: bool = False              # the browser says it is desktop Chrome: the extension is offered first (G1)
    canvas_slug: str = "yu"           # the student's university, from their account or email domain (G1)


def _copy(text: str, label: str = "Copy", pre: bool = False) -> str:
    tag = "pre" if pre else "code"
    return (f"<div class=copy><{tag}>{esc(text)}</{tag}>"
            f"<button type=button class=copybtn data-copy>{label}</button></div>")


def _step(state: str, n: int, title: str, body: str, key: str = "") -> str:
    """`key` is the anchor when it is not step<n>: the free week took the
    third place (2026-09-25), and the calendar and agent kept step3 and step4,
    which the dashboard's links reach for."""
    mark = "" if state == "done" else str(n)
    return (f"<li class='step {state}' id={key or f'step{n}'}><span class=mark aria-hidden=true>{mark}</span>"
            f"<div class=body><h2>{title}</h2>{body}</div></li>")


# The price, said the same everywhere a student reads it (decision 2026-11-16).
FREE_RULE = "StudyBuddy is free"

SIGNUP_DESC = ("Add the StudyBuddy for Canvas Chrome extension on a computer, sign in with Google, and add StudyBuddy to "
               "Muse, ChatGPT or Claude. StudyBuddy is free.")


# Walked on Ari's iPhone 2026-10-14: Claude adds StudyBuddy in Safari at claude.ai, the same form as on a computer
# (its app's own way is in beta, support.claude.com). ChatGPT adds it at chatgpt.com in a phone's browser too,
# not in its app (Ari, 2026-11-23, reported, not walked; it superseded the 2026-10-14 walk, where the phone site
# had no Add custom MCP server). Shown on a touch screen only: studybuddy.css
# shows .ontouch, and hides .oncomputer, when the pointer is coarse with no hover. That guesses at the device
# (Codex, 2026-10-14: a touch laptop sees it, a tablet with a trackpad may not), so the steps beside it work
# either way.
ON_A_PHONE = ("<b>On a phone or tablet?</b> We recommend setting up StudyBuddy on a computer. You can do it here "
              "with Claude or ChatGPT in your browser (Safari or Chrome), not in their apps.")


def signup(base_url: str) -> str:
    """The public signup page in Chrome on a computer, extension first (decision 2026-11-27, superseding chat-first
    of 2026-11-26): Add StudyBuddy to Chrome is the one button. The tab the extension opens at install is the sign-up,
    Canvas connects there, and the chat comes after. A returning student can still sign in. Any other browser or a
    phone gets on_a_computer() instead."""
    if not EXTENSION_URL:       # before the store listing is set: the sign-in, which setup follows (Codex gate pass 1)
        first = ("<p><a class='btn primary' href='/auth/google'>Continue with Google</a></p>"
                 "<p>StudyBuddy connects your Canvas next, then opens your chat.</p>")
    else:
        first = ("<p><a class='btn primary' href='/canvas/ext/start'>Add StudyBuddy to Chrome</a></p>"
                 "<p>Press <b>Add to Chrome</b>, then <b>Add extension</b>. StudyBuddy opens by itself: sign in with "
                 "Google, and it connects your Canvas. Then pick your chat.</p>"
                 # Installed, then the sign-up tab closed: the store opens no tab again (Codex gate pass 2).
                 "<p class=dim>Already added? <a href='/canvas/ext/connect'>Connect</a></p>")
    steps = _step("now", 1, "Add StudyBuddy to Chrome" if EXTENSION_URL else "Sign in", first +
                  "<p class=dim>Already have StudyBuddy? <a href='/auth/google'>Sign in</a>. School blocks Google Docs "
                  "access? <a href='/auth/google?basic=1'>Sign in without it</a></p>")
    return (f"<main class='page sheet'><div class='setup wizard'>"
            f"<section><div class=shead><h1>Start StudyBuddy</h1><span>A few minutes, once</span></div><ol class=steps>{steps}</ol></section>"
            f"</div></main>")


def feed_buttons(hidden: str, primary: bool = True) -> str:
    """The two one-press subscriptions (decision 2026-09-16); the dashboard
    shows the same pair on Today until a feed exists.

    Google opens in its own tab (studybuddy.js): in this one it took the setup
    page, and Back from Google Calendar never came home (2026-09-25).
    webcal: hands off to the Calendar app and leaves the page where it is,
    so Apple stays."""
    cls = "primary" if primary else ""
    return (f"<form method=post action='/feed/add' class=inline>{hidden}<input type=hidden name=app value=apple>"
            f"<button class='{cls}'>Add to iPhone calendar</button></form> "
            f"<form method=post action='/feed/add' class=inline data-feed-tab>{hidden}"
            "<input type=hidden name=app value=google>"
            f"<button class='{cls}'>Add to Google Calendar</button></form>")


AGENT_QUIET = timedelta(days=3)       # the dashboard's "three nights", when nothing waits for the agent
AGENT_DUE = timedelta(hours=36)       # the morning alert's clock, when work does: two missed nights


def agent_running(v: Setup, now: datetime | None = None) -> bool:
    """Connected is not working (2026-09-17). The step used to take its tick
    when the connector was authorised; two trial students saw the tick and
    stopped, and neither agent ever ran a night. It is earned by a real call
    and lost again after three quiet nights."""
    now = now or datetime.now(timezone.utc)
    # With work waiting the student hears when Ari's alert does (student U, 2026-09-17:
    # fourteen items, one run by hand two days before, and a tick for a third day).
    # A call pressed today earns it (2026-09-28): the night is optional. A
    # tool call, not the handshake, which stamps the token as well.
    limit = AGENT_DUE if v.waiting else AGENT_QUIET
    return v.first_call is not None and _called_within(v, now, limit)


def _called_within(v: Setup, now: datetime, limit: timedelta) -> bool:
    return _live(v) and v.agent_called is not None and now - v.agent_called < limit


def agent_pending(v: Setup, now: datetime | None = None) -> bool:
    """Connected and not yet proven: the page reloads itself, so the press of
    Do my work shows here while the student is still looking."""
    return _live(v) and not agent_running(v, now)


JUST_SET = timedelta(days=1)


def just_set(v: Setup, now: datetime | None = None) -> bool:
    """Setup finished within the day of the agent's first call, with an
    agent still connected. The wizard hands over to Today rather than
    Settings, and Today says so."""
    now = now or datetime.now(timezone.utc)
    return set_up(v) and bool(v.connections) and v.first_call is not None and now - v.first_call < JUST_SET


OPENING = ("Reading your Canvas…", "Building your week…", "Opening Today…")


def opening(first_artifact: bool = False) -> str:
    """The handover from the wizard to Today (decision 2026-10-01): one
    shimmering line that changes twice, then the page moves on by itself.
    The sizer holds the longest line so the box never changes width; the
    script (studybuddy.js) swaps the rest in from data-lines and goes to data-go
    after five seconds. The link is for anyone who would rather not wait.

    `first_artifact` (G2 activation): the student's first piece of work is
    either ready or on its way, said here so they see value before they
    leave setup."""
    first, longest, rest = (html.escape(t, quote=True) for t in (OPENING[0], max(OPENING, key=len), "|".join(OPENING[1:])))
    made = ("Your first notes are ready on Today." if first_artifact
            else "StudyBuddy is getting your first notes ready; they'll be on Today shortly.")
    return (f"<div class=opening data-go='/'><p class=t-think role=status data-lines='{rest}'>"
            f"<span class=t-think-sizer aria-hidden=true>{longest}</span>"
            f"<span class=t-think-text data-text='{first}'>{first}</span></p>"
            f"<p class=go-note>{html.escape(made)}</p>"
            "<p class=go><a href='/'>Open StudyBuddy</a></p></div>")


def set_up(v: Setup) -> bool:
    """Every gate passed: Canvas and an agent that has called. The feed is no
    gate since G1 (2026-10-22): it is offered on Today after the first run.
    The free week opens at sign-up (2026-09-29), so it is no gate. The call
    is the first tool call of any kind (milestone agent_connected, recorded
    with the call log), not the handshake, and it outlasts the grants."""
    if v.agent_path:      # set up in the chat (decision 2026-11-22): the chat asks its questions, so no goal gate;
        # connected to their chat too, so a student who disconnected is shown the steps again (Codex gate passes 3-5)
        return bool(v.canvas_user_id and v.first_call is not None and chat_connected(v))
    # The calendar comes after the first run (G1, 2026-10-22; hosted-behavior §3: one tap on Today).
    return bool(v.canvas_user_id and v.first_call is not None)


def run_agent(connected: set[str], preference: str) -> str:
    """Whose Do my work button: the agent connected, whatever the preference
    says (2026-09-17: both trial students connected Claude and never touched
    their preference); with none named, the preference."""
    for k in ("claude", "chatgpt"):
        if k in connected:
            return k
    return preference if preference in ("claude", "chatgpt") else "claude"


def run_now(agent: str, first: str | None = None, label: str | None = None,
            schedule: str | None = None) -> str:
    """The Do my work button (2026-09-28): the agent opened with the run
    prompt in the box, nothing sent; the student presses Send and the run is
    on their own plan. Claude and ChatGPT both take the prompt in a link.
    `schedule` is the agent's nightly hour, on the first run only
    (2026-10-01): the prompt then asks the agent to schedule itself."""
    name = RUN_LINKS.get(agent, RUN_LINKS["claude"])[0]
    return (f"<a class='btn{'' if first else ' primary'}' href='{esc(run_link(agent, first, schedule))}' target=_blank rel='noopener noreferrer'>"
            f"{esc(label) if label else f'Do my work with {name}'}</a>")


RUN_LINKS = {"claude": ("Claude", "https://claude.ai/new?q="), "chatgpt": ("ChatGPT", "https://chatgpt.com/?q=")}


def run_link(agent: str, first: str | None = None, schedule: str | None = None) -> str:
    """The agent's new chat with the run prompt in the box: the button's address, and the Mac app's."""
    from urllib.parse import quote
    from studybuddy_server.mcp import RUN_NOW_PROMPT, RUN_THEN_SCHEDULE     # mcp imports app; app imports this
    if first:
        # A Canvas title is the teacher's text: one line, and short enough that the link stays a link.
        first = " ".join(first.split())
        first = first if len(first) <= 120 else first[:119].rstrip() + "…"
    prompt = (RUN_NOW_PROMPT.replace("do my work now.", f"do my work now, starting with “{first}”.", 1)
              if first else RUN_NOW_PROMPT)
    if schedule:
        prompt += RUN_THEN_SCHEDULE.format(when=schedule)
    return RUN_LINKS.get(agent, RUN_LINKS["claude"])[1] + quote(prompt, safe="")


def ready_block(v: Setup, schedule: str | None = None) -> str:
    """Made for you (plan 2026-09-29): the first things StudyBuddy has ready, from
    the student's own classes, each a press that starts the run with it."""
    due = "".join(f"<li><span class=ri aria-hidden=true>{_icon('doc', 18)}</span><b>{esc(t)}</b>"
                  f"<span class='cd{' soon' if soon else ''}'>{_icon('clock', 12, 2.6)}{esc(when)}</span></li>"
                  for t, when, soon in v.due)
    due = f"<div class=frs><h3>Due this week</h3><ul class=due>{due}</ul></div>" if due else ""
    agent = run_agent({n.lower() for n in v.clients}, v.agent)
    rows = "".join(f"<li class={'first' if i == 0 else 'next'}><span class=ri aria-hidden=true>{_icon('doc', 18)}</span>"
                   f"<span class=rt>{esc(t)}</span>{run_now(agent, first=t, label='Start with this', schedule=schedule)}</li>"
                   for i, t in enumerate(v.ready))
    more = f"<p class=dim>and {v.ready_more} more after these.</p>" if v.ready_more else ""
    ready = f"<div class=frs><h3>Ready for you</h3><ul class=ready>{rows}</ul>{more}</div>" if rows else ""
    return f"<div class=firstrun>{due}{ready}</div>" if due or ready else ""


_ICONS = {
    "morning": "<circle cx='12' cy='12' r='4'/><path d='M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4'/>",
    "afternoon": "<path d='M17 18a5 5 0 0 0-10 0M12 3v6M4.2 10.2l1.4 1.4M19.8 10.2l-1.4 1.4M2 18h20'/>",
    "evening": "<path d='M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z'/>",
    "doc": "<path d='M7 3h7l5 5v13H7zM14 3v5h5'/>",
    "clock": "<circle cx='12' cy='12' r='9'/><path d='M12 7v5l3 2'/>",
}


def _icon(name: str, size: int = 20, stroke: float = 1.8) -> str:
    return (f"<svg width={size} height={size} viewBox='0 0 24 24' fill=none stroke=currentColor stroke-width={stroke} "
            f"stroke-linecap=round stroke-linejoin=round>{_ICONS[name]}</svg>")


FOLLOW_NEEDED = "Type your Instagram handle to go on."


def _instagram(v: Setup) -> str:
    """The follow gate: StudyBuddy is free for students who follow StudyBuddy's own Instagram, so Meet Finn asks for
    the follow first, and the handle is required (Ari, 2026-10-06). Nothing while that is unset."""
    if not follow.STUDYBUDDY:
        return ""
    at = esc(follow.STUDYBUDDY)
    refused = v.error == FOLLOW_NEEDED
    # A label you can see, the cost said plainly, and the field marked when refused (Ari, 2026-10-08).
    return (f"<fieldset class=follow><legend>Follow StudyBuddy on Instagram</legend><p>StudyBuddy is free, but you need to follow "
            f"@{at} on Instagram to use it.</p>"
            f"<p><a class=btn href='https://www.instagram.com/{at}/' target=_blank rel=noopener>Follow @{at}</a></p>"
            "<label for=igh>Your Instagram handle</label>"
            f"<input id=igh name=instagram required value='{esc(v.instagram or '')}' "
            "placeholder=yourhandle maxlength=60 pattern='@?[A-Za-z0-9._]{1,30}' autocomplete=off autocapitalize=off "
            f"aria-describedby=igwarn{' aria-invalid=true' if refused else ''}>"
            + (f"<p role=alert>{esc(v.error)}</p>" if refused else "")
            + f"<p id=igwarn class=igwarn>If you don't follow @{at}, or unfollow later, you lose access to StudyBuddy.</p></fieldset>")


def chat_apps_line(app: str, name: str, missing: list[str] | None = None) -> str:
    """Where the student connects what the agent needs (Ari, 2026-10-10: a friend's ChatGPT had none of them).
    StudyBuddy cannot connect them or see them: `missing` is what the agent last said it lacks, None before it has said."""
    where = ("In ChatGPT, open <b>Plugins</b> and connect each, with your school Google account."
             if app == "chatgpt" else
             "<a href='https://claude.ai/customize/connectors' target=_blank rel=noopener>Connect each in Claude</a>, "
             "with your school Google account.")
    if missing is None:
        return (f"<p class=apps>Connect Gmail, Google Calendar and Google Drive, so {name} can read your school mail, "
                f"keep your calendar and file your lectures. {where}</p>")
    names = missing[0] if len(missing) == 1 else ", ".join(missing[:-1]) + " and " + missing[-1]
    # The last run's limit, not a disconnection: a scheduled run can see fewer apps than the chat (Codex, 2026-10-10).
    return f"<p class=apps>{name}'s last run could not use {names}. If it is not connected, connect it. {where}</p>"


def questions_block(v: Setup) -> tuple[str, str, str]:
    """Meet Finn (decision 2026-10-01): the agent by its name, which the
    student may change here, and when study blocks go. The goal is no longer
    asked: every student's is to raise their grades. Skip keeps Finn and the
    study time."""
    name = esc(v.agent_name or naming.DEFAULT)
    windows = "".join(f"<label class='choice small'><span class=ci aria-hidden=true>{_icon(k)}</span><b>{lbl}</b>"
                      f"<input type=radio name=window value={k}{' checked' if v.study_window == k else ''}></label>"
                      for k, lbl in (("morning", "Mornings"), ("afternoon", "Afternoons"), ("evening", "Evenings")))
    connect = (f"It works in {agentpath.APPS[agentpath.app(v.agent)]}, where you are now." if v.agent_path
               else "You connect it in the last step.")
    # Only what the first run needs (G1, 2026-10-22): the study time, which sets the nightly hour, and the
    # classes. The Instagram follow and the agent's name come after the first run (later_block), in Settings.
    body = (f"<form method=post action='/onboarding/questions' class=questions>{v.hidden}"
            + finn.meet() +
            f"<p>{name} is your agent. It writes your notes, quizzes and drafts overnight, working to raise your "
            f"grades and at the very least hold them. {connect}</p>"
            + (chat_apps_line(agentpath.app(v.agent), name) if v.agent_path else "") +
            f"<fieldset><legend>I usually study</legend><div class=trio>{windows}</div></fieldset>"
            + classes_fieldset(v) +
            "<p class=dim>Evenings and every class are ticked for you: Continue keeps them. "
            "Your agent runs each night before you study; change the hour in Settings.</p>"
            "<p><button class=primary>Continue</button> <button name=skip value=1 class=quiet>Skip</button></p></form>")
    return _body("done" if v.goal else "now", 2, f"Meet {name}", body)


def classes_fieldset(v: Setup, form: str = "") -> str:
    """Make notes for (plan 2026-10-08): every class ticked until the student
    unticks one, and an unticked class gets nothing written for it, so no
    night spends their agent on a class they will never study. `classes=1`
    says the list was on the form: an empty tick list then means none."""
    if not v.classes:
        return ""
    name = esc(v.agent_name or naming.DEFAULT)
    boxes = "".join(f"<label class=pick><input type=checkbox name=finn value={cid}{' checked' if on else ''}{form}>"
                    f"<span>{esc(label)}</span></label>" for cid, label, on in v.classes)
    return (f"<fieldset class=classes><legend>Make notes for</legend><input type=hidden name=classes value=1{form}>"
            f"{boxes}<p class=dim>Untick a class you will never study: {name} writes nothing for it, "
            "and its deadlines stay on Today.</p></fieldset>")


def classes_block(v: Setup) -> str:
    """The same list in Settings, with its own Save."""
    if not v.classes:
        return ""
    return (f"<form method=post action='/settings/classes' class=questions>{v.hidden}{classes_fieldset(v)}"
            "<p><button>Save</button></p></form>")


def hidden_block(v: Setup) -> str:
    """Hide from StudyBuddy, in Settings (COAST-60, 2026-10-13): a ticked class leaves Today, the
    queue and the night, and is kept, so unticking it brings it back."""
    if not v.hide_list:
        return ""
    boxes = "".join(f"<label class=pick><input type=checkbox name=hide value={cid}{' checked' if hid else ''}>"
                    f"<span>{esc(label)}</span></label>" for cid, label, hid in v.hide_list)
    return (f"<form method=post action='/settings/hidden' class=questions>{v.hidden}"
            f"<fieldset class=classes><legend>Hide from StudyBuddy</legend>{boxes}"
            "<p class=dim>Tick a class you are not taking: it leaves Today and your agent's work. "
            "Nothing is deleted; untick it to bring it back.</p></fieldset>"
            "<p><button>Save</button></p></form>")


def run_open(v: Setup) -> bool:
    """Whether a run of the student's is queued or under way."""
    return bool(v.run) and v.run.get("status") in ("queued", "running")


def watch_key(v: Setup) -> str:
    """What moves the setup page while it follows a run or waits for the
    agent: the step, the run's state and tries, the agent's first call, and
    which agents are connected (a revoke or a second agent changes the steps
    shown, Codex 2026-10-08). The page carries it and studybuddy.js reloads when
    /stamp/setup says otherwise."""
    r = v.run or {}
    return (f"{current_step(v)}|{r.get('status', '')}|{r.get('attempts', '')}|{int(agent_running(v))}"
            f"|{v.connections}|{','.join(v.clients)}")


def run_line(v: Setup) -> str:
    """What StudyBuddy is doing with the account right now (2026-09-15): the
    first ingest starts on the paste, not at the night's hour, so the step that linked
    Canvas says where that run has got to, and offers another when none is
    open. Nothing to report before the first one."""
    r = v.run
    if r is None:
        return ""
    if r["status"] == "queued":
        what = "<p>Your first run is queued: it starts within a minute.</p>" if r["kind"] == "now" \
            else "<p>Your next run is queued.</p>"
        if r["attempts"]:
            what = "<p>That run hit a problem and is queued to try again.</p>"
        return what
    if r["status"] == "running":
        return "<p>Your first run is going now.</p>" \
            if r["kind"] == "now" else "<p>Your run is going now.</p>"
    when = f" at {r['finished_at']:%H:%M}" if r.get("finished_at") else ""
    if r["status"] == "failed":
        return (f"<p role=alert>Your last run failed{esc(when)}. Press Refresh from Canvas to try again; if it fails again, "
                "the token may have been deleted at Canvas.</p>" + _run_button(v))
    return f"<p>Your last run finished{esc(when)}.</p>" + _run_button(v)


def _run_button(v: Setup) -> str:
    return (f"<form method=post action='/onboarding/run' class=inline>{v.hidden}"
            "<button>Refresh from Canvas</button></form><p class=dim>One a day on top of the nightly one.</p>")


def _back_qs(v: Setup, docs: bool = False) -> str:
    """"?back=settings" when these blocks are being rendered in Settings.

    Only for the links: a form carries the same answer in Setup.hidden. An
    empty surface means the wizard, and the query string is absent, so the
    setup page's HTML is what it always was.
    """
    q = ([f"back={v.back}"] if v.back else []) + (["docs=1"] if docs else [])
    return "?" + "&".join(q) if q else ""


def google_block(v: Setup) -> str:
    """The Google option's body: Drive mirroring and calendar writes.

    Rendered by the setup page as a step and by Settings as a row, so it
    carries no chrome of its own beyond the .act split the option wrapper
    expects."""
    if v.google == "ok" and v.google_extras:
        return ("<h2>Google connected" + (f" as {esc(v.google_email)}" if v.google_email else "") + "</h2>"
                  # On the agent path Claude writes the calendar, not StudyBuddy (google_mirror.nightly).
                  + ("<p>Notes and drafts mirror to Drive as Docs; Claude keeps the calendar.</p></div><div class=act>" if v.agent_path
                     else "<p>Notes and drafts mirror to Drive as Docs; the calendar is written directly.</p></div><div class=act>")
                  + f"<form method=post action='/google/disconnect' class=inline>{v.hidden}<button>Disconnect Google</button></form>")
    elif v.google == "ok":
        # Docs came with sign-in (2026-09-25); Calendar is the opt-in extra.
        return ("<h2>Google Docs connected" + (f" as {esc(v.google_email)}" if v.google_email else "") + "</h2>"
                  "<p>Notes and drafts mirror to Drive as Docs. Your calendar comes through the feed above. "
                  f"<a href='/google/connect{_back_qs(v)}'>Also write to Google Calendar</a>: "
                  "Google shows an unverified-app screen for that.</p></div><div class=act>"
                  f"<form method=post action='/google/disconnect' class=inline>{v.hidden}<button>Disconnect Google</button></form>")
    elif v.google == "broken":
        return ("<h2>Google</h2><p role=alert>Google's grant has expired (seven days while the app is unverified). "
                  f"<a href='/google/connect{_back_qs(v)}'>Reconnect Google</a>. The feed keeps working.</p>")
    else:
        return ("<h2>Google Docs</h2><p>Mirror notes and drafts to your Drive as Docs. Asks only for the files "
                  "StudyBuddy makes; no warning screen. You can add Google Calendar afterwards.</p>"
                  f"</div><div class=act><a class=btn href='/google/connect{_back_qs(v, docs=True)}'>Connect Google Docs</a>")


def recordings_block(v: Setup) -> str:
    """The recordings option's body: the Send to StudyBuddy shortcut first, and
    the helper token it asks for on install; the laptop helper, which takes
    the same token, under a fold (2026-09-29)."""
    base = esc(v.base_url)
    shortcut = ("<p>On an iPhone: record the class in Voice Memos, copy its transcript, and tap "
                "<a href='/helper/send-to-studybuddy.shortcut'>Send to StudyBuddy</a>. Install it once; it asks for a token, "
                "which New token below makes.</p>")
    helper = (f"<details><summary>Using the laptop helper instead</summary><p>Download "
              f"<a href='/helper/studybuddy-helper.py'>studybuddy-helper.py</a>, set STUDYBUDDY_URL=<code>{base}</code> "
              "and STUDYBUDDY_HELPER_TOKEN, run it with <code>--watch</code> on the folder your recordings land in. "
              "Audio never leaves your machine. It takes the same token as Send to StudyBuddy.</p></details>")
    if v.helper_once:
        return (f"<h2>Recordings</h2><p class=copy>Your token, shown once: <code>{esc(v.helper_once)}</code>"
                "<button type=button class=copybtn data-copy>Copy</button></p>"
                "<p>Copy it, then open <a href='/helper/send-to-studybuddy.shortcut'>Send to StudyBuddy</a> on your iPhone "
                "and paste it when Send to StudyBuddy asks.</p>" + helper)
    return ("<h2>Recordings</h2>" + shortcut + f"<p class=dim>{v.helpers} token(s) live.</p>"
            f"<form method=post action='/helper/token' class=inline>{v.hidden}<button>New token</button></form>"
            + (f"<form method=post action='/helper/revoke' class=inline>{v.hidden}<button>Revoke all</button></form>"
               if v.helpers else "") + helper)


def extension_block(v: Setup) -> str:
    """Canvas through Chrome (decision 2026-10-12): for a school that forbids access tokens, the extension
    reads Canvas with the student's own sign-in; Connect Chrome hands it its token."""
    return ("<h2>Canvas through Chrome</h2><p>If your school does not allow Canvas tokens, install the "
            "StudyBuddy for Canvas extension in Chrome, then connect it. Once a day it sends StudyBuddy your classes, "
            "slides and assignments, read with your own Canvas sign-in. What it sends stays yours alone.</p>"
            "</div><div class=act><a class=btn href='/canvas/ext/connect' target=_blank rel=noopener>Connect Chrome</a>")


def plan_block(v: Setup) -> str:
    """The plan option's body: the subscription, and a line that opens Earn,
    where the referral link and payout handle are (decision 2026-09-30).

    Empty when billing is off."""
    if v.plan is None:
        return ""
    # Expired is not cancelled: Stripe may still hold the subscription (a failed card), so the
    # portal stays reachable until the account is gone.
    #
    # The terms promise cancelling any time from Settings, so that promise cannot
    # rest on STUDYBUDDY_BILLING_PORTAL being set (2026-09-23): with no portal the
    # student is told to write in, and with no support address either they are
    # still told cancelling is by email rather than shown nothing at all.
    # With referrals off a $0 comp reopened the account (decision 2026-11-21): only someone who once paid has anything
    # to cancel.
    # Stripe's evidence wins over the no-card week: a card trial can follow it (Codex pass 2).
    live = v.state in ("active", "expired") and (v.subscribed or (v.referrals and not v.no_card and not v.founding))
    manage = (f" <a href='{esc(v.portal)}'>Manage or cancel your subscription</a>." if v.portal and live
              else f" To cancel, write to <a href='mailto:{esc(v.support)}'>{esc(v.support)}</a>."
              if live and v.support else
              " To cancel, write to StudyBuddy support." if live else "")
    if not v.checkout:     # StudyBuddy is free (decision 2026-11-16): three friends, not a subscription, keep it open
        renew = ("" if v.founding or v.unlocked or not v.referrals else
                 " Your free week has ended. Bring 3 friends who start using StudyBuddy and it opens again, free for good."
                 if v.state == "expired" else
                 " Bring 3 friends who start using StudyBuddy and it stays free for good." if v.trial_ends else "")
        return (f"<h2>Your plan</h2><p>StudyBuddy: {esc(v.plan)}.{manage}{renew}</p>"
                + ("<p>A student who pays through your link earns you cash: <label class=golab for=pg-earn>Earn</label>.</p>"
                   if v.creator else
                   "<p>Your link, and who has started: <label class=golab for=pg-earn>Earn</label>.</p>"
                   if v.referrals else ""))
    renew = (f" Your free trial has ended. <a href='{esc(v.checkout)}'>Subscribe, $4.99 a month</a>."
             if v.state == "expired" and v.no_card else
             f" <a href='{esc(v.checkout)}'>Subscribe, $4.99 a month</a> to keep going after it; the month "
             "starts the day you pay." if v.trial_ends and v.no_card else
             "" if v.state == "active" else
             (" Cancelled, or your card failed? Update the card in the portal, or"
              f" <a href='{esc(v.checkout)}'>subscribe again, $4.99 a month</a>." if v.state == "expired" else
              f" <a href='{esc(v.checkout)}'>Subscribe, $4.99 a month</a>."))
    price = "" if v.founding or v.unlocked else ", $4.99 a month"
    return (f"<h2>Your plan</h2><p>StudyBuddy: {esc(v.plan)}{price}.{manage}{renew}</p>"
            + ("<p>A student who pays through your link earns you cash: <label class=golab for=pg-earn>Earn</label>.</p>"
               if v.creator else
               "<p>Your link, and who has started: <label class=golab for=pg-earn>Earn</label>.</p>"))


def _reward_line(rewards: list[dict]) -> str:
    """One friend's rewards, what each became: a month their activation completed (stage 0, decision 2026-11-14)
    or one their payment earned before then. A friend with none is still on their way."""
    words = {"owed": "owed", "paid": "paid", "void": "void, refunded"}
    # A month is given, not paid (decision 2026-09-30).
    out = [("a free month " + ("given" if r["status"] == "paid" else words[r["status"]]) if r["kind"] == "month"
            else f"${r['amount_cents'] / 100:.0f} {words[r['status']]}")
           for r in sorted(rewards, key=lambda r: r["stage"]) if r["stage"] >= 0]
    back = [r for r in rewards if r["stage"] < 0]
    if back:
        out.append(f"${-sum(r['amount_cents'] for r in back) / 100:.0f} taken back for a refund")
    return " · ".join(out) or "signed up"


# What a student's link earns (decision 2026-11-14), said the same on Settings, Earn and the account page.
FRIEND_TERMS = ("StudyBuddy is free for 7 days. Once 3 friends join through your link, connect Canvas and get their first "
                "schoolwork done, it is free for good.")


# What a creator's link earns (decision 2026-11-10), said the same on Settings, Earn and the account page.
CREATOR_TERMS = ("A student who joins through your link gets you $3 when they first pay, then $1 a month while they "
                 "keep paying, for up to a year. Each is yours 14 days after their payment, and a refund takes it back.")


def _creator_line(n: int, rewards: list[dict]) -> str:
    """A creator's friend: their payments and the cash they earned, net of anything taken back."""
    live = [r for r in rewards if r["status"] != "void" and r["kind"] == "cash"]   # a month earned before is no cash
    return f"{n} payment{'' if n == 1 else 's'} · ${sum(r['amount_cents'] for r in live) / 100:.0f} earned"


def welcome_sms(link: str) -> str:
    """Text links for the inviter's lines, one each, with their link (2026-11-17); StudyBuddy sends nothing."""
    from studybuddy_server import welcome                 # welcome imports site, which imports this module
    return "".join(f"<li><a href='{welcome.sms(line)}'>{esc(line)}</a></li>" for line in welcome.share_lines(link))


def referrals_block(v: Setup) -> str:
    """Refer a friend (decision 2026-09-29): the link, the payout handle for cash already owed, and each
    friend masked with their rewards (decision 2026-11-14). A free month is the only reward since 2026-11-08, so no choice."""
    rows = "".join(f"<li><b>{esc(f['email'])}</b> {esc(_reward_line(f['rewards']))}</li>"
                   for f in v.friends)
    if v.creator:
        rows = "".join(f"<li><b>{esc(f['email'])}</b> {esc(_creator_line(f['paid'], f['rewards']))}</li>"
                       for f in v.friends)
    terms = CREATOR_TERMS if v.creator else FRIEND_TERMS
    return ("<h2>Refer a friend</h2><p>" + terms
            + (f" Cash owed ${v.owed / 100:.0f}, paid ${v.paid / 100:.0f}." if v.owed or v.paid else "")
            + (f" Free months: {v.owed_months} owed, {v.given_months} given." if v.owed_months or v.given_months else "")
            + "</p>" + _copy(v.referral)
            # The inviter's funny line with their link (2026-11-17), for them to text themselves; StudyBuddy sends nothing.
            + (f"<p>Text a friend your link:</p><ul class=share-lines>{welcome_sms(v.referral)}</ul>"
               if v.referral and not v.creator else "") +
            # Cash earned before 2026-11-08 is still paid by hand, so the handle is asked for only while some is owed.
            (f"<form method=post action='/settings/earn'>{v.hidden}"
             "<div class=payout><input name=handle placeholder='Venmo @name or Zelle number' maxlength=80 "
             f"aria-label='Paid to' value='{esc(v.payout, quote=True)}'><button>Save</button></div></form>"
             if v.owed or v.creator else "")
            + (f"<ul class=friends>{rows}</ul>" if rows else "<p class=dim>No friends yet.</p>"))


def _body(state: str, n: int, title: str, body: str) -> tuple[str, str, str]:
    """(state, title, body) -- the step number belongs to the wizard, not to
    the block, because Settings renders the same block as a plain row."""
    return state, title, body


def _clip(v: Setup, name: str, on: str = "") -> str:
    """A silent looping clip of the presses beside it, and its Pause (WCAG 2.2.2;
    studybuddy.js makes it work). The wizard's alone: Settings is a list of rows."""
    return "" if v.back else _video(name, on)


def _video(name: str, on: str = "") -> str:
    box = f"'clipbox {on}'" if on else "clipbox"
    return (f"<div class={box}><video src='{assets.url(name + '.mp4')}' poster='{assets.url(name + '.jpg')}' "
            "autoplay muted loop playsinline aria-hidden=true></video>"
            "<button type=button class=clipctl hidden>Pause clip</button></div>")


NEEDS_CHROME = "StudyBuddy is a Chrome extension, so set it up in Chrome on a Mac or PC."


def _add_extension(v: Setup) -> str:
    """StudyBuddy for Canvas, the one way in (decision 2026-11-27): Add StudyBuddy to Chrome in desktop Chrome, which records
    the press and opens the store (decision 2026-11-26), or Connect once it is there (extension-connect.js swaps
    them). Any other browser is told to come back in Chrome on a computer; there is no token to fall back on."""
    if EXTENSION_URL and v.chrome:
        return (f"<form method=post action='/canvas/ext/add' target=_blank data-ext=add class=inline>{v.hidden}"
                "<button class=primary>Add StudyBuddy to Chrome</button></form> "
                "<a class='btn quiet' data-ext=add href='/canvas/ext/connect'>Already added? Connect</a>"
                "<p data-ext=connect hidden><a class='btn primary' href='/canvas/ext/connect'>Connect Canvas</a></p>"
                f"<script src='{assets.url('extension-connect.js')}'></script>")
    if v.chrome:
        return ("<p>Add <b>StudyBuddy for Canvas</b> to Chrome from the Chrome Web Store, then press "
                "<a class='btn primary' href='/canvas/ext/connect'>Connect Canvas</a></p>")
    return f"<p>{NEEDS_CHROME} Open <b>app.studybuddy.example</b> in Chrome on your computer to connect Canvas.</p>"


def canvas_block(v: Setup, run: bool = True) -> tuple[str, str, str]:
    """The Canvas connection: StudyBuddy for Canvas, or the linked account and its classes.

    `run` carries the run line -- where the first ingest has got to, and a
    Refresh from Canvas button. It belongs to the wizard, where linking the
    account is the thing that just happened. Settings already has its own
    Refresh from Canvas and IS the dashboard, so it asks for the row without
    it rather than showing a second button and a link to the page you are
    already on.
    """
    # 2. Canvas
    if v.canvas_user_id:
        classes = ("<ul class=classes>" + "".join(f"<li>{esc(n)}</li>" for n in v.courses) + "</ul>"
                   if v.courses else "")
        # A student still on a token whose token lapses or is refused moves to the extension (decision 2026-11-27):
        # no new token is asked for.
        lapse = ("<p role=alert>Canvas stopped accepting StudyBuddy's token, or it runs out within a week. Add StudyBuddy to "
                 "Chrome and StudyBuddy reads your Canvas through it from now on.</p>" + _add_extension(v)
                 if v.token_lapse else "")
        return _body("done", 2, "Canvas",
                     "<p>Canvas connected.</p>" + classes + lapse + (run_line(v) if run else ""))
    return _body("now", 2, "Connect Canvas", _add_extension(v))


def feed_block(v: Setup) -> tuple[str, str, str]:
    """The calendar feed: subscribe buttons, or the rotate control once it is set."""
    if v.agent_path:       # their chat app writes the calendar for a student on the agent path (plan 2026-10-02)
        return ("done", "Calendar", f"<p>{agentpath.APPS[agentpath.app(v.agent)]} keeps your Google Calendar up to date: classes, deadlines and "
                "study blocks, each marked as StudyBuddy's. Your own events are never touched.</p>")
    # 3. The feed
    if not v.canvas_user_id:
        return _body("todo", 3, "Subscribe your calendar", "<p>After Canvas: a private feed URL for your calendar app.</p>")
    elif v.feed_once:
        return _body("now", 3, "Subscribe your calendar",
                     "<p>Copy this address into your calendar app. It is shown once.</p>"
                     + _copy(f"{v.base_url}/feed/{v.feed_once}.ics"))
    elif v.has_feed:
        return _body("done", 3, "Calendar subscribed",
                     "<p>The feed is set. Adding it to the other app, or rotating, gives it a new address and the first "
                     "subscription stops.</p>" + feed_buttons(v.hidden, primary=False) +
                     f"<form method=post action='/feed/rotate' class=inline>{v.hidden}<button>Rotate</button></form>")
    else:
        return _body("now", 3, "Subscribe your calendar",
                     "<p>Classes, deadlines and study blocks in your calendar. Press one, then say yes when it asks.</p>"
                     + feed_buttons(v.hidden) +
                     # A clip for each press (plan 2026-09-29): Apple's two prompts, Google's one.
                     (f"<div class=clippair><figure>{_clip(v, 'cal-iphone')}<figcaption>iPhone</figcaption></figure>"
                      f"<figure>{_clip(v, 'cal-google')}<figcaption>Google Calendar</figcaption></figure></div>"
                      if not v.back else "") +
                     # For a calendar that is neither: the address, shown once to copy. Settings
                     # only (Ari, 2026-10-01): setup offers the two buttons and Skip.
                     ("<details class=more><summary>Another calendar app?</summary>"
                      f"<form method=post action='/feed/rotate' class=inline>{v.hidden}<button>Create the feed</button></form>"
                      "<p class=dim>Makes a private address to paste into your app.</p></details>" if v.back else ""))


def claude_install_link(base_url: str) -> str:
    """Claude's custom-connector install link, name and URL prefilled (claude.com/docs/connectors/building/
    directory-vs-custom, read 2026-10-22): the dialog opens filled in and the student reviews and adds it."""
    return claude_add_link("studybuddy", f"{base_url}/mcp")


def claude_add_link(name: str, url: str) -> str:
    """Claude's add-custom-connector dialog, opened with `name` and `url` filled in."""
    return (f"https://claude.ai/customize/connectors?modal=add-custom-connector&connectorName={quote(name, safe='')}"
            f"&connectorUrl={quote(url, safe='')}")


def _claude_add(v: Setup) -> str:
    """Claude's first step: its install link opens the add-connector form with StudyBuddy's name and address filled in
    (G1, 2026-10-22; Claude moved connectors to Customize, 2026-09-29), then Add, then Connect on StudyBuddy's page."""
    return ("<li>Press the button, then <b>Add</b>, then <b>Connect</b>."
            f"<p><a class='btn primary' href='{esc(claude_install_link(v.base_url))}' target=_blank rel=noopener>"
            "Add StudyBuddy to Claude</a></p></li>")


def _claude_how(v: Setup) -> str:
    """How to add StudyBuddy to Claude, short (Ari, 2026-11-24: one line per step, its button under it, no fallbacks;
    a connector added on the web works on the phone; the phone note above the menu says where to add it)."""
    return (_clip(v, "agent-claude", "oncomputer") + _clip(v, "agent-claude-phone", "ontouch")
            + "<ol class=how>" + _claude_add(v) + "</ol>")


def chatgpt_form(base_url: str) -> str:
    """ChatGPT's Add custom MCP server form, field by field (Ari, 2026-11-27): each field with its answer, as read on
    Ari's account that day, and a copy button for what is typed. Developer mode is named for an account that lacks
    the item. On setup's ChatGPT step and under Use ChatGPT on the page after Canvas (decision 2026-11-27)."""
    mcp = base_url + "/mcp"
    copy = lambda words, what: (f"<button type=button class=ask data-copies='{esc(words, quote=True)}' "  # noqa: E731
                                f"aria-label='Copy {what}'>Copy</button>")   # each says what it copies (Codex P3)
    fields = (("Name", f"<b>StudyBuddy</b> {copy('StudyBuddy', 'the name')}"),
              ("Description", "Leave it empty"),
              ("Connection", f"Keep <b>Server URL</b>, paste <b>{esc(mcp)}</b> {copy(mcp, 'the address')}"),
              ("Authentication", "Leave it on <b>OAuth</b>"),
              ("I understand and want to continue", "Tick it"))
    rows = "".join(f"<dt>{k}</dt><dd>{a}</dd>" for k, a in fields)
    return (f"In ChatGPT press <b>Add</b>, then <b>Add custom MCP server</b>, and fill it in:<dl class=gptform>{rows}</dl>"
            "Then press <b>Create as a plugin</b>, then <b>Connect</b>.")


def _chatgpt_add(v: Setup) -> str:
    """ChatGPT's first step: it has no link that fills the form (help.openai.com 12584461, read 2026-10-22), so the
    button copies StudyBuddy's address as it opens Plugins (G1); walked on Ari's account 2026-10-09 and 2026-10-14."""
    mcp = v.base_url + "/mcp"
    return ("<li>Press the button. " + chatgpt_form(v.base_url) +
            f"<p><a class='btn primary' href='https://chatgpt.com/plugins' target=_blank rel=noopener "
            f"data-copies='{esc(mcp, quote=True)}'>Copy StudyBuddy's address and open ChatGPT</a></p>"
            "<p class=dim>No <b>Add custom MCP server</b>? In ChatGPT's Settings, turn on <b>Developer mode</b>, "
            "then come back.</p></li>")


def chat_choice(base_url: str, hidden: str) -> str:
    """The page after Canvas, with no chat connected yet (decision 2026-11-27): the three chats, Muse first, and the
    next step in one line. Each is a post to /chat/open, which makes the press the Connect press for that chat
    (decision 2026-11-27, Open Muse is the Connect press), in a new tab so this page and its classes stay."""
    def press(chat: str, label: str, primary: bool = False) -> str:
        # Muse's ?prompt= is undocumented, so its press copies the message too (whole-train review, train 112).
        copies = f" data-copies='{esc(muse_prompt(base_url))}'" if chat == "muse" else ""
        return (f"<form method=post action='/chat/open' target=_blank class=inline>{hidden}"
                f"<input type=hidden name=chat value={chat}><button{' class=primary' if primary else ''}{copies}>"
                f"{label}</button></form>")
    return ("<p class=lede>Next: Muse opens with your setup message. Press send and StudyBuddy sets up your classes.</p>"
            f"<div class='lede chats'>{press('muse', 'Open Muse', True)}{press('claude', 'Use Claude')}"
            f"{press('chatgpt', 'Use ChatGPT')}</div>"
            f"<p class=dim>Claude opens its Add connector box filled in: press <b>Add</b>, then send "
            f"<b>{SET_ME_UP}</b></p>"
            f"<details class=more><summary>Using ChatGPT?</summary><p class=dim>{chatgpt_form(base_url)} Then send "
            f"<b>{SET_ME_UP}</b> No <b>Add custom MCP server</b>? Turn on <b>Developer mode</b> in ChatGPT's "
            "Settings.</p></details>")


def _chatgpt_how(v: Setup) -> str:
    """How to add StudyBuddy to ChatGPT, short (Ari, 2026-11-24): one line per step, its button under it, no
    fallbacks. The phone note above the menu says to use chatgpt.com in a browser, not the app."""
    return _clip(v, "agent-chatgpt") + "<ol class=how>" + _chatgpt_add(v) + "</ol>"


SET_ME_UP = "Set me up with StudyBuddy."
SET_ME_UP_Q = quote(SET_ME_UP)


def chat(v: Setup) -> str:
    """The chat a student on the agent path sets up in (decision 2026-11-22): their pick, or, for an account from
    before the pick was saved, the chat its live grants show (Codex gate pass 3); "" until either."""
    if v.agent_chosen:
        return agentpath.app(v.agent)
    # One chat per school grant, by oauth.chat_of; one StudyBuddy cannot place names none (it counted as Claude before).
    known = {oauth.chat_of(g.get("redirect_uris")) for g in v.grants if g.get("client_id") != CAREERS_CLIENT} - {""}
    return "chatgpt" if "chatgpt" in known else "claude" if "claude" in known else "muse" if known else ""


# Careers' fixed client (0044, back in 0098 for Careers): served on /mcp too since the one StudyBuddy connector
# (decision 2026-11-22), but it is not a chat the student picked, so it counts as none.
CAREERS_CLIENT = "studybuddy-muse"


def chat_connected(v: Setup) -> bool:
    """The one answer to "is this student connected?" on the agent path (Codex gate pass 5): a live grant from
    the chat they picked, Careers' fixed client never; with no chat known yet, any school grant."""
    want = chat(v)
    return any(g.get("client_id") != CAREERS_CLIENT and (not want or oauth.chat_of(g.get("redirect_uris")) in (want, "")) for g in v.grants)


def _live(v: Setup) -> bool:
    """Connected, for the watch and the agent's tick: the picked chat on the agent path, any grant off it."""
    return chat_connected(v) if v.agent_path else bool(v.connections)


def muse_path(v: Setup) -> bool:
    """Set up in Muse (decision 2026-11-09): picked at setup since 2026-11-22."""
    return v.agent_path and chat(v) == "muse"


def chat_waiting(v: Setup) -> bool:
    """Canvas is linked and the page waits for the chat's call, a first one or a reconnection's: it watches, and
    moves on by itself (Codex gate pass 4). No pick is needed since the step opens on Muse, shown but not saved
    (decision 2026-11-24; Codex gate pass 1 of that change)."""
    return v.agent_path and bool(v.canvas_user_id) and not set_up(v)


MUSE_WEB = "https://muse.ai/"


def muse_prompt(base_url: str) -> str:
    """What the student pastes into Muse (Ari, 2026-11-09): Muse adds a custom MCP server when asked to in a chat."""
    return f"Add this custom MCP server to your connectors: {base_url}/mcp. Then set me up with StudyBuddy."


def muse_link(base_url: str) -> str:
    """Muse opened with the prompt typed in, not sent: muse.ai fills its chat box from ?prompt= (seen signed in,
    2026-11-13; undocumented, so the click still copies the prompt)."""
    return f"{MUSE_WEB}?prompt={quote(muse_prompt(base_url), safe='')}"


def _muse_steps(v: Setup) -> str:
    """Muse in one step (Ari, 2026-11-24): Muse opens with the message typed in (2026-11-13) and the click copies it
    too (2026-11-09); Muse adds StudyBuddy and opens StudyBuddy's page, whose one button is Connect (2026-11-19). The
    Canvas token stays on this site, never in a chat."""
    return ("<ol class=how><li>Press the button, send the message, then press <b>Connect</b>."
            f"<p><a class='btn primary' href='{esc(muse_link(v.base_url))}' target=_blank rel=noopener "
            f"data-copies='{esc(muse_prompt(v.base_url))}'>Open Muse</a></p></li></ol>")


# What every chat does once StudyBuddy is added (decision 2026-11-22): the week, then the first notes, questions after.


def back_to_chat(key: str) -> tuple[str, str] | None:
    """The chat a connected student goes back to, opened with Set me up with StudyBuddy. typed in (decision 2026-11-26):
    Muse fills its box from ?prompt= (2026-11-13), Claude and ChatGPT from ?q= (2026-10-03). None for no chat."""
    url = {"muse": f"{MUSE_WEB}?prompt=", "claude": "https://claude.ai/new?q=", "chatgpt": "https://chatgpt.com/?q="}.get(key)
    return (agentpath.APPS[key], url + SET_ME_UP_Q) if url else None


def chat_done(v: Setup) -> str:
    """Set up in a chat: there is no dashboard (decision 2026-11-22), so the page says so, names the chat and
    keeps the message that starts it, for a new chat."""
    key = chat(v)
    name = agentpath.APPS.get(key, "your chat")      # a grant StudyBuddy cannot place, with no pick: no chat named for it
    again = muse_prompt(v.base_url) if key == "muse" else SET_ME_UP
    back = back_to_chat(key)
    body = ((f"<p><a class='btn primary' href='{esc(back[1])}' target=_blank rel=noopener data-copies='{esc(SET_ME_UP)}'>"
             f"Back to {esc(back[0])}</a></p>" if back else "")
            + f"<p>{esc(name[:1].upper() + name[1:])} is connected to StudyBuddy. Talk to {esc(name)} from now on: it makes your notes, quizzes "
            "and drafts, and tells you what is due. If it has not made your first notes yet, send it this again:</p>"
            + _copy(again, pre=True))
    return (f"<div class='setup wizard'><header class=top><div class=lhs><span class=brand>StudyBuddy</span></div>"
            f"<div class=rhs><div class=date>{esc(v.email)}</div></div></header>"
            f"<section><div class=shead><h2>You're set</h2><span>Talk to {esc(name)}</span></div>"
            f"<ol class=steps>{_step('done', 1, f'StudyBuddy is set up in {name}', body, key='set')}</ol></section>"
            f"<footer class=foot><span>StudyBuddy · {esc(v.email)}</span><span class=footnav><a href='/privacy'>Privacy</a>"
            f"<a href='/terms'>Terms</a><form method=post action='/auth/signout' class='inline signout'>{v.hidden}"
            "<button>Sign out</button></form></span></footer></div>")


def claude_block(v: Setup) -> tuple[str, str, str]:
    """The step after Canvas for a student on the agent path: Muse, ChatGPT or Claude, Muse shown first and tagged
    recommended (Ari, 2026-11-24: it adds StudyBuddy from one message), then add StudyBuddy there and send one message.
    A student who picked or connected a chat sees that chat's steps (Ari's walkthrough, 2026-10-10)."""
    host = chat(v)
    shown = host or "muse"        # the default is only shown, never saved: chat() still reads the pick or the grant
    # A free ChatGPT or Claude account adds StudyBuddy (Ari, 2026-11-23; support.claude.com 11175166, read the same day).
    plans = {"muse": "Muse (recommended)", "chatgpt": "ChatGPT", "claude": "Claude"}
    opts = "".join(f"<option value={k}{' selected' if k == shown else ''}>{plans[k]}</option>" for k in agentpath.APPS)
    pick = (f"<form method=post action='/onboarding/agent' class=pick>{v.hidden}"
            f"<label>Your chat <select name=agent data-pick-agent>{opts}</select></label>"
            "<noscript><button>Choose</button></noscript></form>")
    blocks = "".join(
        f"<div class=agent data-agent={k}{'' if k == shown else ' hidden'}>{b}</div>"
        for k, b in (("muse", _muse_steps(v)), ("chatgpt", _chatgpt_steps(v)), ("claude", _claude_steps(v))))
    # One heading for all three: the picker swaps the steps without a reload.
    # A chat's steps always show now (Muse by default), and the page always watches (chat_waiting), silently.
    return ("now", "Add StudyBuddy to your chat",
            f"<p class='note ontouch'>{ON_A_PHONE}</p>" + pick + blocks)


def _chatgpt_steps(v: Setup) -> str:
    # One click once StudyBuddy is added (Ari, 2026-10-03): ChatGPT opens with the words typed; the click copies them too.
    return (_clip(v, "agent-chatgpt") + "<ol class=how>" + _chatgpt_add(v) +
            "<li>Press the button, then Enter."
            f"<p><a class='btn primary' href='https://chatgpt.com/?q={SET_ME_UP_Q}' target=_blank rel=noopener "
            f"data-copies='{esc(SET_ME_UP)}'>Open ChatGPT</a></p></li></ol>")


def _claude_steps(v: Setup) -> str:
    # One click once StudyBuddy is added (Ari, 2026-10-03): Claude opens with the words typed; the click copies them too.
    # claude.ai shows a caution note on any pre-typed prompt (seen 2026-10-03); the step says only to press Enter.
    return (_clip(v, "agent-claude", "oncomputer") + _clip(v, "agent-claude-phone", "ontouch")
            + "<ol class=how>" + _claude_add(v) +
            "<li>Press the button, then Enter."
            f"<p><a class='btn primary' href='https://claude.ai/new?q={SET_ME_UP_Q}' target=_blank rel=noopener "
            f"data-copies='{esc(SET_ME_UP)}'>Open Claude</a></p></li></ol>")


def agent_block(v: Setup) -> tuple[str, str, str]:
    """The agent connector: how to connect one, how to schedule its night,
    and Disconnect all once any are live."""
    from studybuddy_server.mcp import AGENT_RULES, TASK_TEMPLATE, agent_hour, agent_when, clock12   # mcp imports app; app imports this
    # 4. An agent
    rules = "".join(f"<li>{esc(r)}</li>" for r in AGENT_RULES)
    if v.connections:
        names = " and ".join(v.clients) or "Your agent"
        called = v.agent_called.astimezone(ZoneInfo(v.run_tz)) if v.agent_called else None
        waiting = (f" {v.waiting} item{'s are' if v.waiting != 1 else ' is'} waiting for it." if v.waiting else "")
        # Do my work is the run (2026-09-28): a press on the student's own
        # plan, whenever work waits. The nightly schedule is offered below it.
        first = not agent_running(v)
        when = agent_when(v.run_hour, v.run_tz) if first else None
        button = run_now(run_agent({n.lower() for n in v.clients}, v.agent), schedule=when)
        if not first:
            agent_state, agent_title = "done", "Your agent is set up"
            # Each agent's own call: with two connected, one running must not vouch for the other.
            each = "; ".join(f"{esc(n)} last called StudyBuddy on {t.astimezone(ZoneInfo(v.run_tz)):%A at %H:%M}" if t
                             else f"{esc(n)} has not called StudyBuddy yet" for n, t in v.agent_calls) \
                or f"{esc(names)} last called StudyBuddy on {called:%A at %H:%M}"
            lead = (f"<p>{each}.{waiting} Press Run Finn now on Today whenever something is waiting.</p>" if v.in_claude
                    else f"<p>{each}.{waiting} Press Do my work whenever something is waiting.</p>" + button)
        else:
            agent_state, agent_title = "now", "Do your first run"
            hours = int((datetime.now(timezone.utc) - v.agent_called).total_seconds() // 3600) if v.agent_called else 0
            quiet = ("has not called StudyBuddy yet" if not v.agent_called else
                     f"has not called StudyBuddy in {hours} hours" if hours < 72 else
                     f"has not called StudyBuddy in {hours // 24} days")
            alert = " role=alert" if v.agent_called else ""
            # In Claude the run is Today's Run Finn now, on the page; a new chat is the site's way (audit 2026-10-04).
            lead = (f"<p{alert}>{esc(names)} is connected and {quiet}.{waiting} Press Run Finn now on Today.</p>"
                    if v.in_claude else
                    f"<p{alert}>{esc(names)} is connected and {quiet}.{waiting} Press Do my work, then Send in the "
                    "chat that opens.</p>" + ready_block(v, schedule=when) + button)
        # A routine, not the desktop app's schedule (decision 2026-09-17): that
        # one runs only while the app is open on a computer, and two trial
        # students' nights never fired. The labels are the routines page's own.
        has_claude = any(n.lower() == "claude" for n in v.clients)
        has_chatgpt = any(n.lower() == "chatgpt" for n in v.clients)
        # ChatGPT's own schedule (Ari, 2026-10-03): a task asked for in a chat. Untested with StudyBuddy's tools.
        task = ("<p>A ChatGPT scheduled task runs the night with your laptop shut. In a new ChatGPT chat, send:</p>"
                + _copy(f"Every day at {clock12(agent_hour(v.run_hour))}: {TASK_TEMPLATE}", pre=True) +
                "<p class=dim>ChatGPT confirms the task, then runs it at that time each day.</p>")
        routine = (
               "<p>A Claude <b>routine</b> runs the night in Claude's cloud, with your laptop shut.</p>"
               "<p><a class=btn href='https://claude.ai/code/routines' target=_blank rel=noopener>Open Claude's routines</a></p>"
               "<p class=dim>On a phone, open this in your browser, not the Claude app.</p>"
               "<ol class=how>"
               "<li>Press <b>New routine</b>. Name: <b>StudyBuddy</b>.</li>"
               "<li>Paste this into <b>Instructions</b> (model Sonnet). Leave the repository empty.</li>"
               "</ol>"
               + _copy(TASK_TEMPLATE, pre=True) +
               "<ol class=how start=3>"
               "<li>Trigger: <b>Schedule</b>. It opens at daily, 9:00 AM: change it to "
               f"<b>{clock12(agent_hour(v.run_hour))}</b>.</li>"
               "<li>Connectors: remove every connector except <b>studybuddy</b>, and Gmail if you want the mail report.</li>"
               "<li>Press <b>Create</b>.</li>"
               "</ol>"
               "<p class=dim>In the desktop app, choose <b>Cloud</b>, not Local.</p>")

        def fold(summary: str, body: str) -> str:
            return f"<details class=more><summary>{summary}</summary>{body}</details>"
        # One path open, the other a line (2026-09-17, read on a phone: two headed
        # options, eight steps and two notes, and the student left to work out
        # which is theirs). The open one is for the agent that is connected.
        if has_chatgpt and not has_claude:
            steps = task + fold("Using Claude instead? Schedule a routine", routine)
        else:
            steps = routine + fold("Using ChatGPT instead? Schedule a task", task)
        # Optional (2026-09-28): the night is a fold under the button, for a
        # student who wants the work done without pressing anything.
        # On the first run Claude's routine is on the page (decision 2026-10-01):
        # the prompt asks the agent to schedule itself, and Claude's chat cannot.
        how = lead + ("<h3>Make it nightly</h3>" + steps if first and has_claude else
                      f"<details class=more><summary>Want it done while you sleep? Schedule it once</summary>{steps}</details>")
        if first and not v.in_claude:
            how += later_block(v)          # what setup no longer asks first (G1), under the run and its night
    else:
        agent_state = "now" if v.canvas_user_id and v.goal is not None else "todo"
        agent_title = "Connect your agent"
        # student U's first try (2026-09-15): the address went into a chat message,
        # which fetches it and fails, so the page says where it goes up front.
        # (Claude's Free plan adds one custom connector since; decision 2026-11-23.)
        claude = _claude_how(v)
        # ChatGPT is back (decision 2026-09-29); its steps are _chatgpt_how's.
        # Adding an MCP app is web-only (researched 2026-10-01): the phone app has no Create.
        chatgpt = _chatgpt_how(v)
        blocks = "".join(f"<div class=agent data-agent={k}{'' if k == v.agent else ' hidden'}>{b}</div>"
                         for k, b in (("claude", claude), ("chatgpt", chatgpt)))
        opts = "".join(f"<option value={k}{' selected' if k == v.agent else ''}>{lbl}</option>"
                       for k, lbl in (("claude", "Claude"), ("chatgpt", "ChatGPT")))
        how = ("<p>Your agent writes your notes, quizzes and drafts. Pick the one you use.</p>"
               f"<form method=post action='/onboarding/agent' class=pick>{v.hidden}"
               f"<label>Your agent <select name=agent data-pick-agent>{opts}</select></label>"
               "<noscript><button>Choose</button></noscript></form>" + blocks
               # Settings and the old agent step keep StudyBuddy's address to copy (the chat step needs none since
               # 2026-11-24: its buttons copy); a student re-adding StudyBuddy here may be on a page that refuses copies.
               + "<p class=dim>StudyBuddy's address, for your chat's connector settings:</p>" + _copy(f"{v.base_url}/mcp"))
    revoke = (f"<form method=post action='/connector/revoke' class='inline quiet'>{v.hidden}<button>Disconnect all</button></form>"
              if v.connections else "")
    return _body(agent_state, 4, agent_title,
                  how + f"<details class=more><summary>Two rules for any agent</summary><ol class=rules>{rules}</ol></details>" + revoke)


def later_block(v: Setup) -> str:
    """What setup no longer asks before the first artifact (G1, 2026-10-22), offered once it is on its way:
    the Instagram follow while the gate is on, the calendar, the agent's name. Each lives in Settings or on
    Today; nothing here blocks the run."""
    rows = []
    if follow.STUDYBUDDY and not v.instagram:
        at = esc(follow.STUDYBUDDY)
        rows.append(f"<li>StudyBuddy is free for students who follow <a href='https://www.instagram.com/{at}/' target=_blank "
                    f"rel=noopener>@{at}</a> on Instagram: add your handle in <a href='/?tab=settings'>Settings</a>.</li>")
    if not (v.has_feed or v.feed_skipped):
        # The feed's two buttons live in Settings' connectors (decision 2026-10-03), not on Today.
        rows.append("<li>Put classes and deadlines in your calendar: subscribe the feed in "
                    "<a href='/?tab=settings&s=connectors'>Settings</a>.</li>")
    if not v.agent_name:
        rows.append(f"<li>Call your agent something other than {esc(naming.DEFAULT)} in "
                    "<a href='/?tab=settings'>Settings</a>.</li>")
    return f"<details class=more><summary>After your first run</summary><ul>{''.join(rows)}</ul></details>" if rows else ""


def short_date(d: date) -> str:
    return f"{d:%a} {d.day} {d:%b}"


def current_step(v: Setup) -> str:
    """The first gate not passed: the one page the wizard shows (decision
    2026-09-28, one step per page). Derived from the account every time,
    never from the URL, so a refresh, Back, or a return from Stripe or the
    Calendar app always lands on the step that is really next."""
    if v.agent_path:      # set up in the chat (decision 2026-11-22): Canvas on the site first, then the chat; no questions
        return "canvas" if not v.canvas_user_id else "claude" if not set_up(v) else "done"
    if not v.canvas_user_id:
        return "canvas"
    # No questions step (decision 2026-11-26): the goal and study time keep their defaults, changed in Settings.
    # No calendar step before the first artifact (G1, 2026-10-22): Today offers its two buttons after it. A feed
    # address made from here is still shown once, on the calendar page, before the wizard moves on.
    if v.feed_once:
        return "calendar"
    return "agent"


def may_leave(v: Setup) -> bool:
    """Whether Open your dashboard is offered (decision 2026-10-01, the
    second of the day): never during setup, which ends at the agent's first
    call and hands over by itself. An ended account keeps it: its dashboard
    is read-only and still theirs."""
    return bool(v.canvas_user_id) and v.state == "expired"


class Guided:
    """One guided setup page (decision 2026-10-29, superseding one step per
    page of 2026-09-28): every step on one page, in sequence, each marked
    done, now or to come. The step blocks, the POST routes, the validation
    and the funnel are unchanged; `current_step` still names the step the
    page marks as current and still the one recorded as a funnel view. The
    stacked look is Replay setup's, which has rendered every step this way all
    along."""

    # The anchors the dashboard's "Connect your agent" and calendar links reach
    # for are kept from one step per page: canvas was step 2 (step 1 was the
    # retired Google sign-in), the free week took step 3, and the calendar and
    # the agent kept step3 and step4.
    KEYS = {"canvas": "step2", "claude": "stepc", "questions": "stepq", "calendar": "step3", "agent": "step4"}

    @staticmethod
    def order(v: Setup) -> list[str]:
        """The steps the page shows, in order. The calendar is a step only
        while a feed address is being shown once (current_step == "calendar");
        on the agent path Claude drops out once it has already been added from
        this page (Ari, 2026-10-08), so the count never shrinks."""
        # On the agent path the chat asks its questions (decision 2026-11-22): Canvas, then the chat.
        # No questions step off it either (decision 2026-11-26): Canvas, then the agent.
        order = ["canvas", "claude"] if v.agent_path else ["canvas", "agent"]
        if not v.agent_path and current_step(v) == "calendar":
            order = ["canvas", "calendar", "agent"]
        if v.agent_path and set_up(v) and not v.added_here:
            order = [s for s in order if s != "claude"]
        return order

    @staticmethod
    def _blocks(v: Setup) -> dict:
        return {"canvas": canvas_block, "claude": claude_block, "questions": questions_block,
                "calendar": feed_block, "agent": agent_block}

    @staticmethod
    def render(v: Setup) -> str:
        # An expired account with somewhere to pay has one thing to do here, so
        # it keeps its own one-step page: every setup write it may not make, and
        # with no Canvas there is no dashboard to carry the banner (Codex, 2026-09-29).
        if v.state == "expired" and v.checkout:
            return Guided._ended(v)
        order = Guided.order(v)
        now = current_step(v)
        # The current step is the first gate not passed; everything before it is
        # done, everything after is still to come. "done" (set up in Claude; the
        # route sends the student on before this) marks the whole page done.
        at = len(order) if now == "done" else order.index(now) if now in order else len(order)
        blocks = Guided._blocks(v)
        lis = []
        for i, k in enumerate(order):
            _, title, body = blocks[k](v)
            if i > at:
                # A step still to come: its title as a dimmed preview, not yet
                # actionable. Only the current step carries working controls, so
                # no later step can be acted on out of turn — in particular, the
                # agent connector cannot be used before the questions are
                # answered, which would make the first call and hand over to
                # Today with the study time and classes never chosen (Codex,
                # 2026-10-29).
                lis.append(_step("todo", i + 1, title, "<p class=dim>Coming up</p>", key=Guided.KEYS[k]))
                continue
            if i < at and k != "canvas":
                # A finished step keeps no form, or it can be posted again (train 12 review). The
                # Canvas card has its own done form, a refresh that finishes nothing.
                lis.append(_step("done", i + 1, title, "<p class=dim>Done</p>", key=Guided.KEYS[k]))
                continue
            mark = "done" if i < at else "now"
            if k == "calendar":
                # Add to iPhone hands off to the Calendar app and this page never
                # reloads, so the way on is already here when the student comes
                # back (Codex, 2026-09-28). Continue is a button and Skip is
                # remembered (decision 2026-10-01).
                body += (f"<form method=post action='/onboarding/calendar' class=questions>{v.hidden}"
                         "<p><a class=btn href='/onboarding'>Continue</a> <button class=quiet>Skip</button></p></form>")
            lis.append(_step(mark, i + 1, title, body, key=Guided.KEYS[k]))
        prog_now = now if now in order else order[-1]
        n = min(at, len(order) - 1) + 1
        return Guided._frame(v, progress(order, prog_now),
                             f"Step {n} of {len(order)}", "".join(lis),
                             go=may_leave(v))

    @staticmethod
    def _ended(v: Setup) -> str:
        title = "Your free trial has ended" if v.no_card and v.referrals else "Your StudyBuddy has ended"
        body = (f"<p>Nothing new is drafted until you subscribe.</p><p><a class='btn primary' "
                f"href='{esc(v.checkout)}'>Subscribe, $4.99 a month</a></p>" if v.checkout else
                "<p>Bring 3 friends who start using StudyBuddy and it opens again, free for good.</p>"
                "<p><a class='btn primary' href='/earn'>Get your link</a></p>" if v.referrals else
                "<p>Nothing new is drafted for this account.</p>")
        return Guided._frame(v, "", "", _step("now", 1, title, body, key="ended"), go=may_leave(v))

    @staticmethod
    def _frame(v: Setup, prog: str, step_of: str, steps: str, go: bool) -> str:
        tail = "<div class=tail><a href='/onboarding?go=1'>Open your dashboard</a></div>" if go else ""
        return (f"<div class='setup wizard'><header class=top><div class=lhs><a class=brand href='/'>StudyBuddy</a></div>"
                + prog
                + f"<div class=rhs><div class=date>{esc(v.email)} · {esc(v.state)}</div></div></header>"
                f"<section><div class=shead><h2>Set up StudyBuddy</h2><span>{step_of}</span></div>"
                f"<ol class=steps>{steps}</ol></section>{tail}"
                f"<footer class=foot><span>StudyBuddy · {esc(v.email)}</span><span class=footnav><a href='/privacy'>Privacy</a>"
                f"<a href='/terms'>Terms</a><form method=post action='/auth/signout' class='inline signout'>{v.hidden}"
                "<button>Sign out</button></form></span></footer></div>")


def render(v: Setup) -> str:
    # One guided page (decision 2026-10-29): every step in sequence on one
    # page, each marked done, now or to come. Replay setup, from Settings,
    # keeps its own stacked view of every step as it stands.
    if v.replay:
        # The guided page's steps (Codex pass 6): no questions or calendar step since 2026-11-26.
        return replay(v, Guided.order(v))
    return Guided.render(v)


LABELS = {"claude": "Add StudyBuddy", "canvas": "Canvas", "questions": "Your classes", "calendar": "Calendar", "agent": "First run"}


def progress(order: list[str], now: str) -> str:
    """Where the student is, across the top (redesign 2026-09-30, after
    HeyClicky's tour): each step done, current or to come. A phone keeps
    only the bars."""
    at = order.index(now)
    items = "".join(
        f"<li class={'done' if i < at else 'now' if i == at else 'todo'}{' aria-current=step' if i == at else ''}>"
        f"<span class=pm aria-hidden=true>{'' if i < at else i + 1}</span><span class=pl>{LABELS[k]}</span></li>"
        for i, k in enumerate(order))
    return f"<ol class=progress aria-label='Setup steps'>{items}</ol>"


def replay(v: Setup, order: list[str]) -> str:
    """Replay setup, from Settings (plan 2026-09-29): every step, each as it
    stands, so a student can look again or redo one."""
    blocks = {"canvas": canvas_block, "claude": claude_block, "questions": questions_block, "calendar": feed_block,
              "agent": agent_block}       # claude: the agent path's Add StudyBuddy had none, and replay raised (Codex, 2026-10-08)
    steps = "".join(_step("done" if k == "claude" and set_up(v) else st, i, title, body, key=f"re{k}")
                    for i, k in enumerate(order, 1) for st, title, body in [blocks[k](v)])   # claude_block is always "now"
    return (f"<div class='setup wizard replay'><header class=top><div class=lhs><a class=brand href='/'>StudyBuddy</a></div></header>"
            f"<section><div class=shead><h2>Your setup</h2><span>Every step</span></div><ol class=steps>{steps}</ol>"
            "</section><div class=tail><a href='/?tab=settings'>Back to Settings</a></div></div>")
