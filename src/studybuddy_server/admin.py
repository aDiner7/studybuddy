"""The admin dashboard (decisions 2026-09-30: it looks, then it acts).

Every account with its plan, its health and counts of what StudyBuddy holds,
through the billing role's doors (migrations 0059 and 0060). Nothing here
reads a title, a note, a draft or a card: the privacy page says the operator
sees whether the night ran and counts of what was staged. The list changes
nothing. An account's page can give time, extend a trial, end access, sign
the student out, delete the account and send a message; each is confirmed
on a page of its own first and written to the log, which keeps the account
by id alone and never a message's text. The pages are plain: no dashboard
script and no session replay on a page of every student's email.
"""
from __future__ import annotations

import html
import uuid
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

from sqlalchemy import text
from sqlalchemy.engine import Engine

from studybuddy_server.db import shared_scope

PRICE_CENTS = 499   # $4.99 a month (decision 2026-11-12, was $7.99)
QUIET = timedelta(hours=36)   # the night and the agent each run daily; a day and a half is a miss
PAID = ("first_month", "renewal")
MAX_MESSAGE = 2000            # the messages table's own bound (0053)


def esc(v) -> str:
    return html.escape("" if v is None else str(v), quote=True)


def accounts(engine: Engine, student_id: uuid.UUID | None = None) -> list[dict]:
    with shared_scope(engine) as c:
        return [dict(r) for r in c.execute(text("SELECT * FROM admin_accounts(:s)"), {"s": student_id}).mappings()]


def timeline(engine: Engine, student_id: uuid.UUID) -> list[dict]:
    with shared_scope(engine) as c:
        return [dict(r) for r in c.execute(text("SELECT * FROM admin_timeline(:s)"), {"s": student_id}).mappings()]


ACTIVATION_DAYS = 30            # the window the admin dashboard's activation number counts


def activation(engine: Engine, days: int = ACTIVATION_DAYS) -> dict:
    """The activation rate (G2, 2026-10-22): of the accounts that signed up in
    the last `days`, the share with a first artifact within 24h of sign-up."""
    with shared_scope(engine) as c:
        # One query with where they came from (0172), so the admin page's count stays where it is.
        r = c.execute(text("SELECT a.signups, a.activated, (SELECT json_object_agg(coalesce(source, ''), signups) "
                           "FROM admin_signup_sources(:d)) AS sources FROM admin_activation(:d) a"), {"d": days}).one()
    sources = {k or None: n for k, n in (r.sources or {}).items()}
    return {"days": days, "signups": r.signups, "activated": r.activated,
            "rate": round(100 * r.activated / r.signups) if r.signups else 0, "sources": sources}


# The hosts an AI answer or an agent sends a visitor from (agent discovery plan, 2026-11-11). Edit as engines change.
AI_HOSTS = ("chatgpt.com", "chat.openai.com", "openai.com", "perplexity.ai", "meta.ai", "claude.ai",
            "gemini.google.com", "copilot.microsoft.com")


def is_ai(src: str) -> bool:
    return any(src == h or src.endswith("." + h) for h in AI_HOSTS)


def sources_line(sources: dict) -> str:
    """Where the window's sign-ups came from: the AI ones first, then the rest, then the ones with none."""
    if not sources:
        return ""
    ai = sorted((k, n) for k, n in sources.items() if k and is_ai(k))
    other = sorted(((k, n) for k, n in sources.items() if k and not is_ai(k)), key=lambda kn: -kn[1])
    part = lambda kv: ", ".join(f"{esc(k)} {n}" for k, n in kv)   # noqa: E731
    return (f"<p class=strip>From AI: <b>{sum(n for _, n in ai)}</b>" + (f" ({part(ai)})" if ai else "")
            + (f". Other sites: {part(other)}" if other else "") + f". No source: {sources.get(None, 0)}.</p>")


# What an account's page can do, and what the page says once it has.
ACTIONS = {"comp": "Give time", "trial": "Extend trial", "end": "End access", "signout": "Sign out everywhere",
           "message": "Message", "delete": "Delete account",
           "path_on": "Put on the agent path", "path_off": "Take off the agent path",
           "careers_grant": "Give Careers access", "careers_revoke": "Take Careers access away",
           "creator_on": "Make a creator", "creator_off": "Stop paying as a creator"}
LOGGED = {**ACTIONS, "broadcast": "Message every account", "approve": "Approve a free month",
          "followers": "Apply a follower list"}
DID = {"comp": "Time given.", "trial": "Trial extended.", "end": "Access ended.", "signout": "Signed out everywhere.",
       "message": "Message sent.", "delete": "Account deleted.", "broadcast": "Message sent to every account.",
       "approve": "Free month given.", "followers": "Follower list applied.",
       "released": "The gate is off: every revoked account is restored.", "path_on": "On the agent path.", "path_off": "Off the agent path.",
       "careers_grant": "Careers access given.", "careers_revoke": "Careers access taken away.",
       "creator_on": "A creator now.", "creator_off": "No longer a creator.",
       "nothing": "Nothing changed: that does not apply to this account as it stands."}


def log(engine: Engine, admin_email: str, action: str, target: uuid.UUID | None, detail: str = "") -> None:
    with shared_scope(engine) as c:
        c.execute(text("SELECT admin_log(:a, :k, :t, :d)"), {"a": admin_email, "k": action, "t": target, "d": detail})


def action_log(engine: Engine, target: uuid.UUID | None = None) -> list[dict]:
    with shared_scope(engine) as c:
        return [dict(r) for r in c.execute(text("SELECT * FROM admin_action_log(:t)"), {"t": target}).mappings()]


def checkin_metrics(engine: Engine, weeks: int = 12) -> list[dict]:
    """The weekly check-in figures (G5), newest week first, across every account."""
    with shared_scope(engine) as c:
        return [dict(r) for r in c.execute(text("SELECT * FROM admin_checkin_metrics(:w)"), {"w": weeks}).mappings()]


def end_access(engine: Engine, student_id: uuid.UUID) -> bool:
    with shared_scope(engine) as c:
        return bool(c.execute(text("SELECT admin_end_access(:s)"), {"s": student_id}).scalar())


def extend_trial(engine: Engine, student_id: uuid.UUID, until: date) -> bool:
    with shared_scope(engine) as c:
        return bool(c.execute(text("SELECT admin_extend_trial(:s, :u)"), {"s": student_id, "u": until}).scalar())


def message(engine: Engine, student_id: uuid.UUID | None, body: str) -> int:
    """One account's Inbox, or every living account's when no account is named. How many it reached."""
    with shared_scope(engine) as c:
        return int(c.execute(text("SELECT admin_message(:s, :b)"), {"s": student_id, "b": body}).scalar_one())


def message_each(engine: Engine, student_ids: list[uuid.UUID], body: str) -> int:
    """The same line to each account named, all or none of them. How many it reached."""
    with shared_scope(engine) as c:
        return sum(int(c.execute(text("SELECT admin_message(:s, :b)"), {"s": sid, "b": body}).scalar_one())
                   for sid in student_ids)


def plan_words(r: dict) -> str:
    until = f" until {r['expires_on']:%-d %b}" if r.get("expires_on") else ""
    if r["state"] == "expired":
        return f"ended{until.replace(' until', '')}"
    if r["state"] == "waitlist":
        return "free"   # billing off (no Payment Link): nothing opens a waiting account
    if r["state"] != "active":
        return "not started"
    kind = ("paying" if r["plan"] in PAID else "trial" if r["plan"] == "trial" else "comp" if r["plan"] == "comp"
            else "promo month" if r["plan"] == "promo_month" else "active")
    return kind + until


def _days(n: int) -> str:
    return f"{n} day{'' if n == 1 else 's'}"


def trouble(r: dict, now: datetime) -> list[str]:
    """Why this account needs a look, as the 07:00 alert would count it, with the name the alert leaves out."""
    if r["state"] != "active" or not r["canvas_linked"]:
        return []
    out, today = [], now.date()
    if r.get("canvas_expires_on") and (left := (r["canvas_expires_on"] - today).days) <= 7:
        out.append("Canvas token expired" if left < 0 else f"Canvas token expires in {_days(left)}")
    if r.get("google_status") == "broken":
        out.append("Google connection broken")
    if r["run_status"] in ("failed", "partial"):
        step = f" at {r['run_step']}" if r.get("run_step") else ""
        err = f" ({r['run_error']})" if r.get("run_error") else ""
        out.append(f"last night's run {r['run_status']}{step}{err}")
    elif r.get("run_finished_at") and now - r["run_finished_at"] > QUIET:
        out.append(f"no nightly run for {int((now - r['run_finished_at']).total_seconds() // 3600)}h")
    elif not r["run_status"] and now - r["created_at"] > QUIET:
        out.append("no nightly run yet")
    if r.get("waiting") and (r.get("agent_used") is None or now - r["agent_used"] > QUIET):
        n = f"{r['waiting']} item{'' if r['waiting'] == 1 else 's'} waiting"
        out.append(f"{n}, no agent connected" if not r["agents"] else f"{n}, agent never called" if r["agent_used"] is None
                   else f"{n}, agent silent for {int((now - r['agent_used']).total_seconds() // 3600)}h")
    elif r.get("stalled") or r.get("abandoned"):
        # Any connector call counts as used, so an agent can look alive and still leave work (2026-10-11).
        parts = ([f"{r['stalled']} waiting over 3 days"] if r.get("stalled") else []) + \
                ([f"{r['abandoned']} claimed and abandoned"] if r.get("abandoned") else [])
        out.append(f"agent active but leaves work ({r['left_kinds']}): {', '.join(parts)}")
    if r["plan"] == "trial" and not r["paid_n"] and r.get("expires_on") and 0 <= (left := (r["expires_on"] - today).days) <= 3:
        out.append(f"trial ends in {_days(left)}")
    return out


def revenue(rows: list[dict], today: date | None = None) -> dict:
    """Paying is an active account whose latest payment was a real charge, for a
    period not yet over: a founder stays active when their old subscription stops
    (decision 2026-11-08), so a lapsed period is not recurring. A comp or a
    promotion's month is not revenue. MRR is paying times $4.99."""
    today = today or date.today()
    active = [r for r in rows if r["state"] == "active"]
    paying = sum(1 for r in active if r["plan"] in PAID and r.get("expires_on") and r["expires_on"] >= today)
    return {"accounts": len(rows), "paying": paying, "mrr": paying * PRICE_CENTS,
            "collected": sum(r["paid_cents"] for r in rows),
            "trial": sum(1 for r in active if r["plan"] == "trial"),
            "comped": sum(1 for r in active if r["plan"] in ("comp", "promo_month")),
            "ended": sum(1 for r in rows if r["state"] == "expired")}


def funnel(rows: list[dict]) -> list[tuple[str, int]]:
    def has(r: dict, name: str) -> bool:
        return name in (r.get("milestones") or [])
    return [("Signed up", len(rows)),
            ("Canvas linked", sum(1 for r in rows if r["canvas_linked"] or has(r, "canvas_linked"))),
            ("Agent connected", sum(1 for r in rows if r["agents"] or has(r, "agent_connected"))),
            ("First run", sum(1 for r in rows if r["run_status"] or has(r, "first_run_finished"))),
            ("Paid", sum(1 for r in rows if r["paid_n"]))]


def _when(at: datetime | None, tz) -> str:
    return f"{at.astimezone(tz):%-d %b %H:%M}" if at else "never"


def nav(here: str = "", hidden: str = "") -> str:
    """The links every admin page opens on (redesign 2026-10-02): the pages, the current one marked, then Sign out.
    No link to / (2026-10-04): signed in, the browser gate sends the admin straight back here."""
    links = "".join(f"<a href='{h}'{' aria-current=page' if h == here else ''}>{name}</a>"
                    for h, name in (("/admin", "Accounts"), ("/admin/checkin", "Check-ins"), ("/admin/health", "Health"), ("/admin/referrals", "Referral payouts"), ("/admin/followers", "Followers"), ("/admin/log", "Log")))
    return (f"<nav class=admnav aria-label=Admin>{links}"
            f"<form method=post action='/auth/signout' class=inline>{hidden}<button>Sign out</button></form></nav>")


# The list's filters, in the words the count strip uses. An account is one kind, as revenue() counts it.
SHOWS = {"look": "Needs a look", "trial": "Trial", "paying": "Paying", "comped": "Comped", "ended": "Ended"}


def _kind(r: dict, today: date) -> str:
    if r["state"] != "active":
        return "ended" if r["state"] == "expired" else ""
    current = r.get("expires_on") and r["expires_on"] >= today    # as revenue() counts it
    return ("paying" if r["plan"] in PAID and current else "trial" if r["plan"] == "trial"
            else "comped" if r["plan"] in ("comp", "promo_month") else "")


def _row(r: dict, tz, why: list[str]) -> str:
    night = (f"{r['run_status']} {_when(r['run_finished_at'], tz)}" if r["run_status"] else "no run")
    agent = (f"{esc(r['agent_client'] or 'agent')}, {_when(r['agent_used'], tz)}" if r["agents"] else "none")
    look = f"<span class=why>{esc('; '.join(why))}</span>" if why else ""
    # The box belongs to the message form under the table (form=sel), so a tick posts with it.
    return (f"<tr><td><input type=checkbox name=to value='{r['id']}' form=sel aria-label='Select {esc(r['email'])}'></td>"
            f"<td><a href='/admin/accounts/{r['id']}'>{esc(r['email'])}</a>{look}</td><td>{esc(plan_words(r))}</td>"
            f"<td class=x>{esc(night)}</td><td class=x>{agent}</td>"
            f"<td class=x>{r['notes']} notes · {r['drafts']} drafts · {r['cards']} cards · {r['waiting']} waiting</td>"
            f"<td class=x>{_when(r['last_signin'], tz)}</td></tr>")


def home(rows: list[dict], q: str, owed: tuple[int, int, int], now: datetime, tz, hidden: str = "", show: str = "",
         shares: tuple[int, int, int] = (0, 0, 0), activation: dict | None = None) -> str:
    # The day the page is handed (campus now), not the server's own UTC date, as trouble() reads it.
    money = revenue(rows, now.date())
    figures = "".join(f"<div{' class=cut' if cut else ''}><dt>{name}</dt><dd>{n}</dd></div>" for name, n, cut in (
        ("Accounts", money["accounts"], False), ("On trial", money["trial"], False), ("Paying", money["paying"], False),
        ("Comped", money["comped"], False), ("Ended", money["ended"], False),
        ("A month", f"${money['mrr'] / 100:.0f}", True), ("Collected to date", f"${money['collected'] / 100:.0f}", False)))
    cash = (f"Rewards owed: ${owed[0] / 100:.0f} and {owed[1]} free month(s), "
            f"<a href='/admin/referrals'>to {owed[2]} student(s)</a>. "
            # Decision 2026-10-06: the button stays only at one sign-up per twenty links after three weeks.
            f"Shared chapters: {shares[0]} link(s), {shares[1]} open(s), {shares[2]} sign-up(s)")
    why = {r["id"]: trouble(r, now) for r in rows}
    flagged = [r for r in rows if why[r["id"]]]
    attention = ("<ul class=admlook>" + "".join(
        f"<li><a href='/admin/accounts/{r['id']}'>{esc(r['email'])}</a> <span class=why>{esc('; '.join(why[r['id']]))}</span></li>"
        for r in flagged) + "</ul>" if flagged else "<p class=dim>Nothing tonight.</p>")
    steps = "".join(f"<li><b>{n}</b> {esc(name)}</li>" for name, n in funnel(rows))
    act = (f"<p class=strip>Activation: <b>{activation['rate']}%</b> of {activation['signups']} sign-up(s) "
           f"in the last {activation['days']} days had a first artifact within 24h "
           f"({activation['activated']} of {activation['signups']}).</p>"
           + sources_line(activation.get("sources", {})) if activation else "")
    found = [r for r in rows if q.lower() in r["email"].lower()] if q else rows
    held = {"look": [r for r in found if why[r["id"]]], **{k: [r for r in found if _kind(r, now.date()) == k] for k in list(SHOWS)[1:]}}
    show = show if show in held else ""
    shown = held[show] if show else found

    def pick(key: str, name: str, n: int) -> str:
        at = urlencode([(k, v) for k, v in (("show", key), ("q", q)) if v])
        return (f"<a href='/admin{'?' + esc(at) if at else ''}'{' aria-current=true' if key == show else ''}>"
                f"{name} <b>{n}</b></a>")
    picks = pick("", "All", len(found)) + "".join(pick(k, name, len(held[k])) for k, name in SHOWS.items())
    table = ("<table class=admlist><tr><th><input type=checkbox id=selall aria-label='Select every account shown'></th><th>Account</th>"
             "<th>Plan</th><th class=x>Last night</th><th class=x>Agent</th><th class=x>StudyBuddy holds</th>"
             "<th class=x title='The last time they used StudyBuddy, on the site or in Claude'>Last used</th></tr>" + "".join(_row(r, tz, why[r["id"]]) for r in shown) + "</table>"
             if shown else "<p class=dim>No account matches.</p>")
    return (f"<div class=adm>{nav('/admin', hidden)}<h1>Admin</h1>"
            f"<dl class=admfig>{figures}</dl><p class=strip>{cash}</p>"
            f"<ol class=funnel aria-label=Funnel>{steps}</ol>{act}"
            f"<h2>Needs attention</h2>{attention}"
            f"<h2>Accounts</h2><div class=admbar><nav class=admshow aria-label='Show accounts'>{picks}</nav>"
            f"<form method=get action='/admin' class=find>"
            + (f"<input type=hidden name=show value='{show}'>" if show else "")
            + f"<input type=search name=q value='{esc(q)}' "
            f"placeholder='Search by email' aria-label='Search by email'><button>Search</button></form></div>"
            f"{table}"
            # One box for both (Ari, 2026-10-02): the accounts ticked above, or every account. The header's box
            # ticks all shown, studybuddy.js says how many, and each button opens its own confirm page.
            f"<h2>Message</h2><form id=sel method=post action='/admin/message' class=admact>{hidden}"
            "<textarea name=body rows=3 maxlength=2000 required aria-label='Message, as a line From StudyBuddy in their Inbox'>"
            "</textarea><button>Review, then send to the selected</button><span class=dim id=seln></span>"
            "<button formaction='/admin/broadcast' class=quiet>Review, then send to every account</button></form>"
            "<p class=dim>The list changes nothing: open an account to act on it. A message is shown to you first, "
            "with who it goes to.</p></div>")


def _checkin_row(r: dict) -> str:
    week = f"{r['week']:%-d %b %Y}"
    rate = f"{r['answered'] / r['asked']:.0%}" if r["asked"] else "—"
    avg = f"{r['avg_hours']:.1f} h" if r["avg_hours"] is not None else "—"
    grades = f"{r['up']} up · {r['steady']} steady · {r['down']} down"
    return (f"<tr><td>{esc(week)}</td><td class=x>{r['answered']} / {r['asked']}</td>"
            f"<td class=x>{rate}</td><td class=x>{avg}</td><td class=x>{esc(grades)}</td></tr>")


def checkin(rows: list[dict], hidden: str = "") -> str:
    """The weekly check-in page (G5): a row a week, the response rate and the hours-saved average that the
    whole tool is measured by, with the grade trend beside them."""
    if not rows:
        table = "<p class=dim>No check-ins have gone out yet.</p>"
    else:
        table = ("<table class=admlist><tr><th>Week</th><th class=x>Answered</th><th class=x>Response rate</th>"
                 "<th class=x>Avg hours saved</th><th class=x>Grades</th></tr>"
                 + "".join(_checkin_row(r) for r in rows) + "</table>")
    return (f"<div class=adm>{nav('/admin/checkin', hidden)}<h1>Weekly check-ins</h1>"
            "<p class=dim>StudyBuddy's one measure of its own worth: hours returned a week at a steady grade. "
            "The average is over the students who answered; the rate is answers over check-ins sent.</p>"
            f"{table}</div>")


def _acts(r: dict, now: datetime, hidden: str) -> str:
    """The forms on an account's page, by what they touch (redesign 2026-10-02), Delete apart and last.
    Each opens its confirm page: none of these acts by itself."""
    def form(action: str, fields: str = "", button: str = "") -> str:
        return (f"<form method=post action='/admin/accounts/{r['id']}/act' class=admact>{hidden}"
                f"<input type=hidden name=action value={action}>{fields}<button>{button or ACTIONS[action]}</button></form>")

    def group(name: str, forms: list[str]) -> str:
        return f"<section><h2>{name}</h2><div class=admacts>{''.join(forms)}</div></section>"
    ends = max(r["expires_on"] or now.date(), now.date())
    time = [form("comp", f"<label>Until <input type=date name=until value='{ends + timedelta(days=31)}' required></label>")]
    if r["plan"] == "trial" and not r["paid_n"]:
        time.append(form("trial", f"<label>Until <input type=date name=until value='{ends + timedelta(days=7)}' required></label>"))
    access = [form("signout")] + ([form("end")] if r["state"] in ("active", "waitlist") else [])
    access.append(form("careers_revoke" if r.get("careers_granted") else "careers_grant"))   # invite-only (2026-10-24)
    access.append(form("creator_off" if r.get("creator") else "creator_on"))   # cash per paying student (2026-11-10)
    say = form("message", "<textarea name=body rows=3 maxlength=2000 required aria-label='Message to this student'>"
                          "</textarea>", "Review, then send")
    # No agent-path switch (decision 2026-10-03): every account is on the agent path; the old path is shelved.
    return ("<div class=admcols>" + group("Time", time) + group("Message", [say]) + group("Access", access) + "</div>"
            "<section class=admdel><h2>Delete</h2><p class=dim>Everything StudyBuddy holds for this account, for good. "
            f"The next page asks for their email before anything is removed.</p>{form('delete')}</section>")


def _log_rows(rows: list[dict], tz) -> str:
    def who(a: dict) -> str:
        if a["target"] is None:
            return "every account"
        return (f"<a href='/admin/accounts/{a['target']}'>{esc(a['target_email'])}</a>" if a["target_email"]
                else f"account {str(a['target'])[:8]} (deleted)")
    return ("<table><tr><th>When</th><th>Admin</th><th>Did</th><th>To</th><th></th></tr>"
            + "".join(f"<tr><td>{_when(a['at'], tz)}</td><td>{esc(a['admin_email'])}</td>"
                      f"<td>{esc(LOGGED.get(a['action'], a['action']))}</td><td>{who(a)}</td><td>{esc(a['detail'])}</td></tr>"
                      for a in rows) + "</table>") if rows else "<p class=dim>Nothing yet.</p>"


def confirm(r: dict, action: str, fields: dict[str, str], hidden: str, cancels: bool = False,
            customer: bool = False) -> str:
    """The page between a press and the act: what will happen, in words, and the one button that does it.
    `cancels`: StudyBuddy holds a Stripe key, so ending or deleting cancels the subscription itself (slice 3).
    `customer`: Stripe knows this account, whatever its plan reads now."""
    # Their latest payment was a real charge, or Stripe holds their customer (a comp on top of a subscription
    # reads as comp, 2026-10-01), so Stripe may still hold a subscription, ended here or not.
    paying = r["plan"] in PAID or customer
    stripe_end = (" <b>StudyBuddy cancels their Stripe subscription first, now and with no refund; if Stripe refuses, "
                  "nothing here changes.</b>" if cancels else
                  " <b>This student pays by subscription: cancel their subscription in Stripe too, or their next charge "
                  "switches them back on.</b>") if paying else ""
    stripe_delete = (" <b>StudyBuddy cancels their Stripe subscription first, now and with no refund; if Stripe refuses, "
                     "nothing is deleted.</b>" if cancels else
                     " <b>This student pays by subscription: cancel their subscription in Stripe first, or Stripe "
                     "keeps charging them.</b>") if paying else ""
    says = {
        "comp": f"Their StudyBuddy runs until {esc(fields.get('until'))}. No charge is made; a later end date already on the account stands.",
        "trial": f"Their free trial runs until {esc(fields.get('until'))}, and an ended trial is switched back on.",
        "end": ("The account goes read-only now, and the usual clean-up deletes it thirty days on unless you give it time."
                + stripe_end),
        "path_on": ("Their own agent sorts their job leads and reads their syllabi, and StudyBuddy's own models skip them. "
                    "Their agent is told so the next time it connects."),
        "path_off": "StudyBuddy sorts their job leads and reads their syllabi again, as it does for every other account.",
        "careers_grant": ("StudyBuddy Careers opens for this account: their agent can use the Careers connector, and Careers "
                          "can be switched on. It stays off until they or their agent set it up."),
        "careers_revoke": ("StudyBuddy Careers closes for this account: the Careers connector refuses their agent, Careers is "
                           "switched off and its waiting work is parked. Their job search, resume and drafts are kept."),
        "creator_on": ("Their referral link earns cash: $3 when a student they sent makes a first full-price charge, "
                       "and $1 at each of that student's charges 2 to 12, each payable 14 days after its charge and "
                       "reversed by a refund or dispute. StudyBuddy reads a refund's invoice from Stripe, so its key needs "
                       "read on invoices. Give them time too, so their link outlives the trial."),
        "creator_off": ("New charges from students they sent earn them nothing more. What they have already earned "
                        "stays on the payout page."),
        "signout": "Every browser signed in to this account is signed out, and every agent is disconnected. They sign in and reconnect to come back.",
        "message": f"This goes to their Inbox as a line From StudyBuddy, and cannot be unsent:<blockquote>{esc(fields.get('body'))}</blockquote>",
        "delete": ("<b>This cannot be undone.</b> The Canvas token is destroyed, Google is revoked, every agent is disconnected, "
                   "and their notes, drafts, grades and preferences are removed."
                   + stripe_delete
                   + "</p><p><label>Type their email to confirm <input name=email autocomplete=off required></label>"),
    }[action]
    keep = "".join(f"<input type=hidden name={k} value='{esc(v)}'>" for k, v in fields.items())
    return (f"<div class=adm><h1>{ACTIONS[action]} for {esc(r['email'])}?</h1>"
            f"<form method=post action='/admin/accounts/{r['id']}/act' class=admact>{hidden}"
            f"<input type=hidden name=action value={action}>{keep}<input type=hidden name=confirm value=yes>"
            f"<p>{says}</p><button>{'Delete this account' if action == 'delete' else 'Yes, ' + ACTIONS[action].lower()}</button> "
            f"<a href='/admin/accounts/{r['id']}'>Cancel</a></form></div>")


def confirm_approve(r: dict, credit: str, until: date, hidden: str) -> str:
    """A referral's free month, before it is given: every fact Ari needs, and one button.
    `credit` is what Stripe will be asked: "credit", "none" (no live subscription) or "done" (already credited)."""
    stripe = {"credit": "They are subscribed, so StudyBuddy credits them $4.99 in Stripe and their next charge is $0.",
              "none": "They have no Stripe subscription, so nothing is asked of Stripe.",
              "done": "Stripe already credited this reward; only the StudyBuddy side is left."}[credit]
    facts = [("Referrer", r["referrer_email"]), ("For", f"{r['referred_email']}'s payment {r['stage']}"),
             ("Their StudyBuddy ends", f"{r['referrer_ends']:%-d %b %Y}" if r["referrer_ends"] else "no end date"),
             ("After this", f"{until:%-d %b %Y}")]
    rows = "".join(f"<tr><th>{esc(k)}</th><td>{esc(v)}</td></tr>" for k, v in facts)
    return (f"<div class=adm><h1>Give {esc(r['referrer_email'])} a free month?</h1><table class=facts>{rows}</table>"
            f"<form method=post action='/admin/referrals/{r['referral_id']}/approve' class=admact>{hidden}"
            f"<input type=hidden name=confirm value=yes><p>{stripe} Their StudyBuddy is extended to the date above and the "
            "reward is marked given.</p><button>Yes, give the month</button> <a href='/admin/referrals'>Cancel</a></form></div>")


def confirm_broadcast(body: str, n: int, hidden: str) -> str:
    return ("<div class=adm><h1>Send this to every account?</h1>"
            f"<form method=post action='/admin/broadcast' class=admact>{hidden}<input type=hidden name=body value='{esc(body)}'>"
            f"<input type=hidden name=confirm value=yes><p>It goes to all {n} accounts as a line From StudyBuddy, and cannot be "
            f"unsent:<blockquote>{esc(body)}</blockquote></p><button>Yes, send to {n}</button> <a href='/admin'>Cancel</a></form></div>")


def confirm_selected(rows: list[dict], body: str, hidden: str) -> str:
    to = "".join(f"<input type=hidden name=to value='{r['id']}'>" for r in rows)
    who = "".join(f"<li>{esc(r['email'])}</li>" for r in rows)
    # The words above the form, not in it: .admact is a row, and they read as a column.
    return (f"<div class=adm><h1>Send this to {len(rows)} account{'' if len(rows) == 1 else 's'}?</h1>"
            f"<p>It goes to each as a line From StudyBuddy, and cannot be unsent:</p><blockquote>{esc(body)}</blockquote>"
            f"<ul>{who}</ul><form method=post action='/admin/message' class=admact>{hidden}{to}"
            f"<input type=hidden name=body value='{esc(body)}'><input type=hidden name=confirm value=yes>"
            f"<button>Yes, send to {len(rows)}</button> <a href='/admin'>Cancel</a></form></div>")


FOLLOW_WORDS = {"warned": "warned, with seven days to follow", "revoked": "revoked (read-only)",
                "restored": "restored", "cleared": "warning cleared"}


def followers_page(last: int, revoked: int, studybuddy: str, hidden: str, did: str = "", error: str = "") -> str:
    """The follow gate (plan 2026-10-03): upload Instagram's followers export; the next page shows what it would
    do. Turning the gate off is here too, and stays while any account is revoked, set handle or not."""
    head = (f"<div class=adm>{nav('/admin/followers', hidden)}<h1>Followers{f' of @{esc(studybuddy)}' if studybuddy else ''}</h1>"
            + (f"<p class=did>{esc(DID[did])}</p>" if did in DID else "")
            + (f"<p class=did>{esc(error)}</p>" if error else ""))
    release = (f"<form method=post action='/admin/followers/release' class=admact>{hidden}"
               "<input type=hidden name=confirm value=yes><p>Turn the gate off: restore all "
               f"{revoked} revoked account{'' if revoked == 1 else 's'} and take down every warning.</p>"
               "<button>Restore everyone</button></form>") if revoked else ""
    if not studybuddy:
        return (head + "<p>Set STUDYBUDDY_INSTAGRAM (StudyBuddy's own handle) on the server to turn the gate on; until then no "
                "page asks students to follow and no list can be applied.</p>" + release + "</div>")
    return (head + f"<p class=dim>The last list applied had {last} followers. In Instagram: Settings, Your activity, "
            "Download your information, Followers and following, format JSON. Upload the zip Instagram sends (or "
            "followers_1.json from it) from a fresh download; a file applied before is refused. Ticked as today's "
            "download, a list that only keeps or restores access is applied at once; one that would warn or revoke "
            "anyone, or is not ticked, asks you first.</p>"
            f"<form method=post action='/admin/followers' enctype=multipart/form-data class=admact>{hidden}"
            "<input type=file name=file accept='.zip,.json,application/zip,application/json' required> "
            "<label><input type=checkbox name=fresh value=yes> I downloaded this today, from StudyBuddy's own Instagram "
            "account.</label> <button>Check this list</button></form>"
            + release + "</div>")


def confirm_followers(import_id: uuid.UUID, n: int, newest: datetime | None, day: date, outcomes: dict[str, int],
                      hidden: str) -> str:
    lines = "".join(f"<li>{outcomes[k]} {FOLLOW_WORDS[k]}</li>" for k in FOLLOW_WORDS if outcomes.get(k))
    # The newest follow in the file, not the day it was downloaded: Instagram's export carries no such date,
    # so whether it is fresh is the admin's to say, below (review, 2026-10-03).
    fresh = (f"<p>The most recent follow in this file is from {newest:%B %-d, %Y}. That is not the day it was "
             "downloaded; if you have had new followers since, this is an old export.</p>" if newest else "")
    return (f"<div class=adm><h1>Apply this list of {n} followers?</h1>" + fresh
            + (f"<ul>{lines}</ul>" if lines else "<p>It changes no account.</p>")
            + f"<p class=dim>As of {day:%B %-d}. Warned and revoked students get a line From StudyBuddy in their Inbox saying why.</p>"
            f"<form method=post action='/admin/followers/apply' class=admact>{hidden}"
            f"<input type=hidden name=import_id value='{import_id}'><input type=hidden name=day value='{day.isoformat()}'>"
            "<label><input type=checkbox name=fresh value=yes required> I downloaded this file today, from StudyBuddy's "
            "own Instagram account.</label> <button>Yes, apply it</button> <a href='/admin/followers'>Cancel</a></form></div>")


def log_page(rows: list[dict], did: str, tz, hidden: str = "") -> str:
    return (f"<div class=adm>{nav('/admin/log', hidden)}<h1>What the admin did</h1>"
            + (f"<p class=did>{esc(DID[did])}</p>" if did in DID else "")
            + "<p class=dim>The last 200. An account is kept by its number alone, and a message's text is never kept.</p>"
            + _log_rows(rows, tz) + "</div>")


def account(r: dict, events: list[dict], now: datetime, tz, hidden: str = "", actions: list[dict] | None = None,
            did: str = "") -> str:
    why = trouble(r, now)
    groups = [
        ("Plan and money", [("Plan", plan_words(r)), ("Joined", f"{r['created_at'].astimezone(tz):%-d %b %Y}"),
                            ("Paid", f"{r['paid_n']} payment(s), ${r['paid_cents'] / 100:.0f} in all"),
                            ("Referred by", r["referred_by"] or "no one"), ("Friends referred", r["friends"])]),
        ("Connections", [("Canvas", ("linked" + (f", token until {r['canvas_expires_on']:%-d %b %Y}" if r["canvas_expires_on"] else ""))
                          if r["canvas_linked"] else "not linked"),
                         ("Google", r["google_status"] or "not connected"),
                         ("Agent", (f"{r['agent_client'] or 'agent'}, last used {_when(r['agent_used'], tz)}" if r["agents"]
                                    else "none connected")),
                         ("Last night", f"{r['run_status']} {_when(r['run_finished_at'], tz)}" if r["run_status"] else "no run")]),
        ("Activity", [("StudyBuddy holds", f"{r['notes']} notes, {r['drafts']} drafts, {r['exams']} mock exams, {r['cards']} cards; "
                                      f"{r['waiting']} waiting, {r['parked']} left by the agent"),
                      ("Last used", _when(r["last_signin"], tz)),     # a session on the site or the Claude page's own
                      ("Sent through the form", f"{r['feedback_n']} message(s); {r['errors_7d']} page error(s) this week")])]
    facts = "".join(f"<section><h2>{name}</h2><table class=facts>"
                    + "".join(f"<tr><th>{esc(k)}</th><td>{esc(v)}</td></tr>" for k, v in rows) + "</table></section>"
                    for name, rows in groups)
    log = "".join(f"<tr><td>{_when(e['at'], tz)}</td><td>{esc(e['kind'])}</td><td>{esc(e['what'])}</td></tr>" for e in events)
    return (f"<div class=adm>{nav('', hidden)}"
            f"<h1>{esc(r['email'])}</h1><p class=dim>{esc(r['name'] or '')} · account {str(r['id'])[:8]}</p>"
            + (f"<p class=did>{esc(DID[did])}</p>" if did in DID else "")
            + (f"<p class='note alarm'>{esc('; '.join(why))}</p>" if why else "")
            + f"<div class=admcols>{facts}</div>"
            "<p class=dim>Counts and status only. The work itself is the student's and is not shown here.</p>"
            + _acts(r, now, hidden)
            + f"<h2>Admin actions</h2>{_log_rows(actions or [], tz)}"
            f"<h2>What happened</h2><table><tr><th>When</th><th>What</th><th></th></tr>{log}</table></div>")
