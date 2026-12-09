"""Careers' Tracker tab (redesign 2026-10-26, which folds in the Applications, People and Companies tabs of
2026-10-20): everything that has gone out, the applications sent and the messages sent, grouped by where each stands,
each row opening in place on what came back. Read only, but for an application's status, which the student sets here
and which wins over what the agent read in their mail (careers_mcp._outcome, by the student)."""
from __future__ import annotations

import uuid
from datetime import datetime
from html import escape as esc
from typing import Any

from sqlalchemy import Engine, text

from studybuddy_server import boards, careers, careers_mcp, careers_people
from studybuddy_server.db import student_scope

TABS = (("Up next", "/careers"), ("Tracker", "/careers/tracker"), ("Info", "/careers/info"),
        ("Connectors", "/careers/connectors"))
SHOWN = 300                 # rows a kind draws, newest first

# An application's status: the newest answer, the student's in place of the agent's (careers_mcp._answers). Each
# status's group and its colour class on the row.
STATUS = {"offer": ("Offer", "ready"), "interview": ("Interview", "ready"), "assessment": ("Assessment", "check"),
          "none": ("Waiting", "new"), "rejected": ("Rejected", "sent")}
# Tracker's board (decision 2026-10-26, Huntr's and Teal's stage board): an application's column by its status, the
# columns in the order an application moves; Did it go? first, and only when one waits on the student.
COLUMNS = ("Did it go?", "Applied", "Assessment", "Interview", "Offer", "Closed")
COLUMN = {"Waiting": "Applied", "Rejected": "Closed"}
# The messages sent, in their groups under the board.
MESSAGE_GROUPS = ("Replied", "Waiting", "Stopped")
BASIS = {"given": "given to you", "published": "published", "guessed": "guessed, not checked"}
MARKS = (("none", "Waiting"), ("assessment", "Assessment"), ("interview", "Interview"), ("offer", "Offer"),
         ("rejected", "Rejected"))


def nav(current: str) -> str:
    """The tabs under the Careers heading; the current one marked."""
    return "<nav class=ctabs aria-label=Careers>" + "".join(
        f"<a href='{path}'{' aria-current=page' if path == current else ''}>{name}</a>" for name, path in TABS) + "</nav>"


def _day(at: datetime | None, tz: Any) -> str:
    return f"{at.astimezone(tz):%-d %b}" if at else ""


def tracker(engine: Engine, sid: uuid.UUID, tz: Any, hidden: str, loaded: tuple, site: str | None = None) -> str:
    """Every application sent, as a board of where each stands, and every message sent under it. `loaded` is
    careers.load's: each sent job's documents and what the agent said of its form come from its lead. With `site`
    (drawn in Claude) an application's status is set on StudyBuddy's own site, as an approval is (security review,
    2026-10-17): the agent drives the page in Claude."""
    leads = {r.lead_key: r for r in loaded[1]}
    agent, answered = loaded[5], bool(loaded[6] and loaded[6].get("at"))
    with student_scope(engine, sid) as c:
        apps = _applications(c, sid, tz, hidden, leads, agent, answered, site)
        sent = _messages(c, sid)
    board: dict[str, list[str]] = {}
    for _kind, group, html in apps:
        board.setdefault(COLUMN.get(group, group), []).append(html)
    said: dict[str, list[str]] = {}
    for _kind, group, html in sent:
        said.setdefault(group, []).append(html)
    n_apps = sum(len(v) for k, v in board.items() if k != "Did it go?")
    figures = (("applied", n_apps), ("assessment", len(board.get("Assessment", ()))),
               ("interview", len(board.get("Interview", ()))), ("offer", len(board.get("Offer", ()))),
               ("message sent", len(sent)))
    funnel = "<div class=cxfunnel>" + "".join(
        f"<p><b>{n}</b><span>{w if n == 1 or w == 'applied' else w + 's'}</span></p>" for w, n in figures) + "</div>"
    cols = "".join(
        f"<section class=cxcol aria-labelledby=c-{i}><h2 id=c-{i}>{esc(name)} <span>{len(board.get(name, ()))}</span></h2>"
        f"<div class=cxwell>{''.join(board.get(name, ())) or '<p class=cxempty>Nothing yet</p>'}</div></section>"
        for i, name in enumerate(COLUMNS) if name != "Did it go?" or board.get(name))
    messages = "".join(careers._section(f"t-{i}", esc(g), len(said[g]), "".join(said[g]))
                       for i, g in enumerate(MESSAGE_GROUPS) if said.get(g))
    body = (f"<div class=cxboard>{cols}</div>" if apps else
            "<p class=cxnone>No application has gone out yet. One you send, or mark sent, shows here with what came back.</p>")
    if messages:
        body += f"<h2 class=cxsub>Messages</h2>{messages}"
    return (f"<div class=pagehead><h1>Careers</h1><p class=hi>Everything you've sent, by where it stands.</p></div>"
            f"{nav('/careers/tracker')}{funnel}<div id=jobs>{body}</div>")


# --- Applications --------------------------------------------------------------------------------------------------

def _applications(c: Any, sid: uuid.UUID, tz: Any, hidden: str, leads: dict, agent: str,
                  answered: bool, site: str | None = None) -> list[tuple[str, str, str]]:
    """(kind, group, row) for every job the student sent, with what came back, who is there, what the agent read
    about the company, and the job's own step and documents (its interview prep, its offer review, Not sent); and each
    job whose Submit the agent pressed and never confirmed, under Did it go?."""
    answers = careers_mcp._answers(c, sid)
    jobs = c.execute(text("SELECT lead_key, title, company, place, link, sent_at, (fill->>'at')::timestamptz AS pressed "
                          "FROM job_leads WHERE student_id = :s AND (sent_at IS NOT NULL OR (closed_at IS NULL "
                          "AND fill->>'pressed_submit' = 'true')) ORDER BY coalesce(sent_at, (fill->>'at')::timestamptz) "
                          "DESC LIMIT :n"), {"s": sid, "n": SHOWN}).all()
    came: dict[str, list] = {}
    for r in c.execute(text("SELECT lead_key, outcome, by_whom, sender, subject, at, interview_at, interviewers "
                            "FROM job_outcomes WHERE student_id = :s ORDER BY at"), {"s": sid}):
        came.setdefault(r.lead_key, []).append(r)
    emails: dict[str, list] = {}
    for r in c.execute(text("SELECT lead_key, kind, person, drafted_at, sent_at FROM interview_emails "
                            "WHERE student_id = :s ORDER BY drafted_at NULLS LAST"), {"s": sid}):
        emails.setdefault(r.lead_key, []).append(r)
    people: dict[str, list] = {}
    for r in c.execute(text("SELECT p.name, p.title, p.company_key, o.status FROM people p LEFT JOIN outreach o "
                            "ON o.student_id = p.student_id AND o.ref = p.person_key WHERE p.student_id = :s "
                            "ORDER BY p.found_at"), {"s": sid}):
        people.setdefault(r.company_key, []).append(r)
    notes = {r.company_key: r for r in c.execute(text(
        "SELECT company_key, note, sources, read_at FROM company_notes WHERE student_id = :s"), {"s": sid})}
    out = []
    for j in jobs:
        meta = " · ".join(esc(x) for x in (j.company and j.title, j.place) if x)
        if j.sent_at is None:
            out.append(("applications", "Did it go?", careers._job(
                j.lead_key, j.company or j.title, meta, _unconfirmed(j, tz, hidden), "left", "Did it go?")))
            continue
        said = answers.get(j.lead_key) or {}
        mark = (said.get("marks") or [("none", None)])[-1][0]
        group, tone = STATUS[mark]
        slot = next((o.interview_at for o in reversed(came.get(j.lead_key, [])) if o.interview_at), None)
        words = (f"Interview {slot.astimezone(tz):%-d %b %H:%M}" if mark == "interview" and slot
                 else f"Sent {_day(j.sent_at, tz)} · no answer yet" if group == "Waiting" else group)
        key = boards.key(j.company or "")
        r = leads.get(j.lead_key)
        step = (careers._lead_step(r, tz, hidden, False, False, agent, answered, site) + careers._goes(r)) if r else ""
        body = _application(j, mark, any(o.by_whom == "student" for o in came.get(j.lead_key, [])), came.get(j.lead_key, []),
                            emails.get(j.lead_key, []), people.get(key, []), notes.get(key), tz, hidden, site) + step
        out.append(("applications", group, careers._job(j.lead_key, j.company or j.title, meta, body, tone, words)))
    return out


def _unconfirmed(j: Any, tz: Any, hidden: str) -> str:
    """A job whose Submit the agent reported pressing and never confirmed: did it go? It went dates it at the press."""
    when = f"{j.pressed.astimezone(tz):%-d %b at %H:%M}" if j.pressed else "an earlier run"
    return (f"<p class=cstat>Your agent pressed Submit on {when} but never confirmed the employer's page took it. "
            "If a confirmation email came, it went.</p>"
            f"<form class=cact method=post action=/careers/sent>{hidden}"
            f"<input type=hidden name=key value='{esc(j.lead_key, quote=True)}'><input type=hidden name=back value=applications>"
            "<span class=cgo><button name=sent value=1>It went</button></span>"
            f"<a href='/careers?s=apply#{careers.anchor(j.lead_key)}'>Open it in Up next</a></form>")


def _application(j: Any, mark: str, yours: bool, came: list, emails: list, people: list, note: Any, tz: Any,
                 hidden: str, site: str | None = None) -> str:
    whose = f"<span class=dim>{'You set this.' if yours else 'From your mail.'}</span>"
    if site is None:
        options = "".join(f"<option value={v}{' selected' if v == mark else ''}>{w}</option>" for v, w in MARKS)
        form = (f"<form class=cstatus method=post action=/careers/outcome>{hidden}"
                f"<input type=hidden name=key value='{esc(j.lead_key, quote=True)}'>"
                f"<label>Status <select name=mark>{options}</select></label><button>Save</button>{whose}</form>")
    else:
        form = (f"<p class=cstatus><b>{STATUS[mark][0]}</b>{whose}<a class=cgo href='{esc(site, quote=True)}/careers/tracker"
                f"#{careers.anchor(j.lead_key)}' target=_blank rel='noopener noreferrer'>Change it on StudyBuddy</a></p>")
    rows = [f"<dt>Sent</dt><dd>{_day(j.sent_at, tz)}</dd>"]
    for o in came:
        what = STATUS.get(o.outcome, (o.outcome.title(),))[0] if o.outcome != "none" else "No answer"
        said = "you said" if o.by_whom == "student" else esc(o.sender) or "an email"
        line = f"{what} · {said}" + (f" · &ldquo;{esc(o.subject)}&rdquo;" if o.subject else "")
        if o.interview_at:
            line += f"<br>On {o.interview_at.astimezone(tz):%a %-d %b at %H:%M}"
        if o.interviewers:
            line += " with " + ", ".join(esc(p) for p in o.interviewers)
        rows.append(f"<dt>{_day(o.at, tz)}</dt><dd>{line}</dd>")
    for e in emails:
        kind = "Thank-you email" if e.kind == "thanks" else "Scheduling email"
        to = f" to {esc(e.person)}" if e.person else ""
        state = f"sent {_day(e.sent_at, tz)}" if e.sent_at else "drafted in your Gmail" if e.drafted_at else "to write"
        rows.append(f"<dt>{kind}</dt><dd>{kind.split()[0]}{to}: {state}</dd>")
    who = "".join(f"<li><b>{esc(p.name)}</b> <span class=dim>{esc(p.title)}</span> · {_reach_word(p.status)}</li>"
                  for p in people)
    about = ""
    if note:
        links = "".join(f"<li><a href='{esc(u, quote=True)}' target=_blank rel='noopener noreferrer'>"
                        f"{esc(careers.urlsplit(u).hostname or u)}</a></li>" for u in note.sources if careers.http_link(u))
        about = (f"<h4>About {esc(j.company)}, read {_day(note.read_at, tz)}</h4><p class=cwrote>{esc(note.note)}</p>"
                 + (f"<ul class=csrc>{links}</ul>" if links else ""))
    listing = (f"<p class=cfoot><a href='{esc(j.link, quote=True)}' rel='noopener noreferrer' target=_blank>The listing</a></p>"
               if careers.http_link(j.link or "") else "")
    return (f"{form}<h4>What happened</h4><dl class=cdl>{''.join(rows)}</dl>"
            + (f"<h4>People there</h4><ul class=cppl>{who}</ul>" if who else "") + about + listing)


def _reach_word(status: str | None) -> str:
    return {"drafted": "message to send", "sent": "written to", "replied": "replied", "stopped": "stopped"}.get(
        status or "", "not written to")


# --- Messages -------------------------------------------------------------------------------------------------------

def _messages(c: Any, sid: uuid.UUID) -> list[tuple[str, str, str]]:
    """(kind, group, row) for each person the student wrote to: waiting for a reply, replied or stopped. A message
    written and not sent is Up next's; a person not written to is no one's yet."""
    rows = c.execute(text(
        "SELECT p.person_key, p.name, p.title, p.company, p.archetype, p.email, p.email_basis, p.linkedin_url, "
        "p.why, p.source_url, p.found_at, o.channel, o.status, cardinality(o.sends) AS sent, o.drafted, o.message, "
        "o.next_due FROM people p JOIN outreach o ON o.student_id = p.student_id "
        "AND o.ref = p.person_key WHERE p.student_id = :s AND o.status IN ('sent', 'replied', 'stopped') "
        "ORDER BY o.updated_at DESC NULLS LAST LIMIT :n"), {"s": sid, "n": SHOWN}).all()
    out = []
    for p in rows:
        group = {"sent": "Waiting", "replied": "Replied", "stopped": "Stopped"}[p.status]
        how = "LinkedIn" if p.channel == "linkedin" else "Email"
        words = (f"{how} · follow up {p.next_due:%-d %b}" if p.status == "sent" and p.next_due
                 else f"{how} · no reply yet" if p.status == "sent" else group)
        meta = " · ".join(esc(x) for x in (p.title, p.company) if x)
        tone = {"Replied": "ready", "Waiting": "new"}.get(group, "sent")
        out.append(("messages", group, careers._job(p.person_key, p.name, meta, _person(p), tone, words)))
    return out


def _person(p: Any) -> str:
    """A person the student wrote to: why the agent picked them, how to reach them, and what was sent."""
    try:
        profile = careers_people.linkedin_profile(p.linkedin_url)
    except careers_people.Refused:
        profile = None
    reach = []
    if p.email:
        reach.append(f"<dt>Email</dt><dd>{esc(p.email)} <span class=dim>({BASIS.get(p.email_basis, '')})</span></dd>")
    if profile:
        reach.append(f"<dt>LinkedIn</dt><dd><a href='{esc(profile, quote=True)}' target=_blank "
                     "rel='noopener noreferrer'>Their profile</a></dd>")
    if careers.http_link(p.source_url or ""):
        reach.append(f"<dt>Found on</dt><dd><a href='{esc(p.source_url, quote=True)}' target=_blank "
                     f"rel='noopener noreferrer'>{esc(careers.urlsplit(p.source_url).hostname or 'the page')}</a></dd>")
    return (f"{f'<p class=cwhy>{esc(p.why)}</p>' if p.why else ''}"
            f"{f'<h4>How to reach them</h4><dl class=cdl>{chr(10).join(reach)}</dl>' if reach else ''}"
            f"{f'<h4>What was sent</h4><p class=cwrote>{esc(p.message)}</p>' if p.message else ''}")


# --- Connectors -----------------------------------------------------------------------------------------------------

def connectors(engine: Engine, sid: uuid.UUID, tz: Any) -> str:
    """The student's own accounts Careers uses, each a row saying what it is for, whether their agent said it can use
    it, and one button to connect it in Claude (Ari, 2026-10-26). StudyBuddy cannot see a chat app's connections: each run
    the agent says (careers_mcp._accounts), so a row never claims more than that. LinkedIn has no connector by rule
    (decision 2026-10-01): its row is the student's own export."""
    from studybuddy_server import accounts
    with student_scope(engine, sid) as c:
        r = c.execute(text(
            "SELECT (SELECT careers_accounts FROM preferences WHERE student_id = :s) AS has, "
            "(SELECT careers_accounts_at FROM preferences WHERE student_id = :s) AS at, "
            "(SELECT careers_accounts_app FROM preferences WHERE student_id = :s) AS app, "
            "(SELECT row_to_json(p) FROM (SELECT chat_apps, chat_apps_at, chat_apps_app, agent, agent_path "
            " FROM preferences WHERE student_id = :s) p) AS school, "
            "(SELECT count(*) FROM connections WHERE student_id = :s AND live) AS people, "
            "(SELECT max(finished_at) FROM connection_imports WHERE student_id = :s) AS uploaded"), {"s": sid}).one()
    # The rows are the Connections tab's (decision 2026-11-03), from the same two reports and the same app in use,
    # so Gmail reads the same on both (Codex, 2026-11-03).
    school = r.school or {}
    if school.get("chat_apps_at"):
        school["chat_apps_at"] = datetime.fromisoformat(school["chat_apps_at"])
    prefs = {**school, "careers_accounts": r.has, "careers_accounts_at": r.at, "careers_accounts_app": r.app}
    said = accounts.rows(prefs, accounts.CAREERS, accounts.app_in_use(prefs), tz, careers=True)
    rows = [careers._job(f"acct:{a.key}", a.name, esc(a.use.split(".")[0]),
                         f"<p class=cwhy>{esc(a.use)}</p><p class=cstat>{esc(a.stat)}</p><p class=cwrote>{esc(a.note)}</p>"
                         f"{a.action}", a.tone, a.words)
            for a in said]
    linked = f"{r.people} connection{'' if r.people == 1 else 's'}, uploaded {_day(r.uploaded, tz)}" if r.uploaded else ""
    rows.append(careers._job(
        "acct:linkedin", "LinkedIn", "Your connections, from your own export",
        "<p class=cwhy>Who you know at each company, so your agent writes to them first.</p>"
        f"<p class=cstat>{esc(linked) + '.' if linked else 'No export uploaded yet.'}</p>"
        "<p class=cwrote>LinkedIn has no connector: StudyBuddy never opens LinkedIn. In LinkedIn: Settings, Data privacy, "
        "Download your data (the larger archive), then hand Connections.csv from the zip to your agent.</p>"
        "<p class=cact><a class=cgo href='/?tab=connections#acct-linkedin'>Add your profile link</a></p>",
        "ready" if linked else "new", "Uploaded" if linked else "No export"))
    # The head counts the rows as they read, whichever report each came from (Codex, 2026-11-03).
    n, last = sum(a.tone == "ready" for a in said), max((a.at for a in said if a.at), default=None)
    line = (f"{n} of {len(accounts.CAREERS)} connected · your agent said on {_day(last, tz)}" if last
            else "Your agent says which it can use at its next run")
    return (f"<div class=pagehead><h1>Careers</h1><p class=hi>{line}</p></div>{nav('/careers/connectors')}"
            "<div id=jobs>" + careers._section("accounts", "Your accounts", len(rows), "".join(rows),
                                               "<p class=cxnone>Each is your own account, connected in your own "
                                               "Claude. StudyBuddy holds no key to any of them.</p>") + "</div>")
