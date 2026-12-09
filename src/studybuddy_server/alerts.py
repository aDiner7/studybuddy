"""Advice on the student's LinkedIn job alerts (decision 2026-10-01, StudyBuddy
advises the student on their LinkedIn alerts; plan slice 5).

Two things, both counted and worded here with no model and no agent: the
alerts to create, from the search the student describes; and, for the last
seven days, what each alert sent, how much of it the first cut kept, and
the one change that would help. StudyBuddy never touches an alert: the student
makes every change on LinkedIn by hand, and the page says where and how,
step by step, with a link that opens each search in their own browser.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timedelta
from html import escape as esc
from urllib.parse import urlencode

from studybuddy_server import naming, scorer

MAX_ROLES, MAX_PLACES, MAX_COMPANIES, MAX_ALERTS = 3, 2, 6, 12
WEEK, SILENT = timedelta(days=7), timedelta(days=14)
MIN_JUDGED = 5          # fewer sorted jobs than this in a week say nothing about an alert
DELETE_AT = 10          # this many in a week and none a fit: say it may be one to delete
SCARCE = 3              # fewer fits than this in a week across every alert: say which alert to add
WHERE = ("On LinkedIn: Jobs, then Preferences, then Job alerts. LinkedIn may name these filters "
         "differently from StudyBuddy; its names were last checked on 1 October 2026.")
SEARCH = "https://www.linkedin.com/jobs/search/?"
# LinkedIn's own steps and names, from its help pages on 1 October 2026 (creating a job alert; primary email).
HOW = ("<ol><li>Open one of the searches below on LinkedIn. Its words are filled in, and its place where it has one.</li>"
       "<li>Set the filters listed under it.</li>"
       "<li>On the results page, switch the job alert toggle to <b>On</b>.</li>"
       "<li>Click <b>Manage alerts</b>, choose Daily and Email, then <b>Done</b>. In the phone app an alert is "
       "daily with email on from the start, so there is nothing to choose.</li></ol>"
       "<p>LinkedIn sends alerts to your primary email address, which has to be the Gmail {agent} reads, or one that forwards to it. To see or "
       "change it, on LinkedIn: Me, then Settings &amp; Privacy, then Sign in &amp; security, then Email addresses.</p>"
       "<p>LinkedIn keeps at most 20 alerts.</p>")


def search_url(words: str, place: str) -> str:
    """LinkedIn's job search with the words and the place filled in, for the
    student's own browser: StudyBuddy never opens it. Words and place only; its
    filter codes are not documented, so the filters stay as written steps."""
    return SEARCH + urlencode({"keywords": words, **({"location": place} if place else {})})


def _split(words: str, seps: str) -> list[str]:
    return [w.strip() for w in re.split(seps, words) if w.strip()]


def _level(kinds: list[str]) -> str:
    return {("internship",): "Internship", ("new_grad",): "Entry level"}.get(tuple(kinds), "Internship or Entry level")


def starter(profile: scorer.Profile | None) -> list[dict]:
    """The alerts worth creating for this search: each role in each place,
    then one a company named. `words` goes in LinkedIn's job search box,
    and `url` opens that search."""
    if profile is None:
        return []
    kinds = list(profile.kinds)
    filters = {("internship",): ["Experience level: Internship", "Job type: Internship"],
               ("new_grad",): ["Experience level: Entry level", "Job type: Full-time"]}.get(
                   tuple(kinds), ["Experience level: Internship or Entry level"])
    roles = _split(profile.roles, r"[,;]")[:MAX_ROLES] or [profile.field]
    out = []
    for role in roles:
        for place in _split(profile.places, r";")[:MAX_PLACES]:
            remote = place.lower() == "remote"
            out.append({"words": f'"{role}"', "place": "" if remote else place, "company": False,
                        "filters": filters + (["On-site or remote: Remote"] if remote else [])})
    for company in _split(profile.companies, r"[,;]")[:MAX_COMPANIES]:
        out.append({"words": company, "place": "", "company": True, "filters": [f"Company: {company}"]})
    return [{**s, "url": search_url(s["words"], s["place"])} for s in out[:MAX_ALERTS]]


def _why(score: dict, kinds: list[str]) -> str:
    """Which of the first cut's three questions hid a lead: the role it read as, `field` or `place`."""
    why = scorer.verdict(score, kinds)[2]
    if "field" in why:
        return "field"
    if "place" in why:
        return "place"
    return str(score.get("role") or "other")


def _fix(reason: str, profile: scorer.Profile, name: str = "") -> str:
    kinds = list(profile.kinds)
    if reason == "experienced":
        return f"Most were for experienced hires. On LinkedIn, set its Experience level to {_level(kinds)}."
    if reason == "new_grad":
        return "Most were full-time roles for graduates. On LinkedIn, set its Job type to Internship."
    if reason == "internship":
        return "Most were internships. On LinkedIn, set its Job type to Full-time and its Experience level to Entry level."
    if reason == "place":
        # The place the alert itself names, so a Boston alert is never sent to New York; with none in its name,
        # the student's own places; and a search for remote work is told the remote filter.
        places = [p for p in _split(profile.places, r";") if p.lower() != "remote"]
        named = next((p for p in places if p.lower() in name.lower()), places[0] if len(places) == 1 else None)
        if named:
            where = f"set its location to {named}"
        elif not places:
            where = "set its On-site or remote filter to Remote"
        else:
            where = f"set its location to one of the places you chose ({', '.join(places)})"
        return f"Most were not in a place you chose. On LinkedIn, {where}."
    words = "outside your field" if reason == "field" else "not the kind of role you want"
    return f"Most were {words}. On LinkedIn, put the role in quotes in its search words."


def report(rows: list, profile: scorer.Profile | None, now: datetime, agent: str = naming.DEFAULT) -> list[dict]:
    """One entry an alert, by name: jobs it sent in the last seven days, how
    many the first cut kept, how many are not sorted yet, and the change to
    make, if the week says one. An alert with nothing in fourteen days is
    `silent`. `rows` are the page's leads; only those sorted against the
    present search are judged."""
    if profile is None:
        return []
    version, kinds = profile.version(), list(profile.kinds)
    by_alert: dict[str, list] = {}
    for r in rows:
        if r.source == "alert" and r.alert:
            by_alert.setdefault(r.alert, []).append(r)
    out = []
    for name, leads in by_alert.items():
        week = [r for r in leads if now - r.received_at <= WEEK]
        judged = [r for r in week if r.score is not None and r.score_version == version]
        hidden = [r for r in judged if scorer.verdict(r.score, kinds)[0] == "hide"]
        fit = len(judged) - len(hidden)
        silent = all(now - r.received_at > SILENT for r in leads)
        fix = ""
        if silent:
            fix = ("Nothing has come from this alert in two weeks. On LinkedIn, check it is set to Email, "
                   f"and to the address {agent} reads.")
        elif len(judged) >= MIN_JUDGED and len(hidden) > fit:
            reason, n = Counter(_why(r.score, kinds) for r in hidden).most_common(1)[0]
            if n * 2 >= len(hidden):
                fix = _fix(reason, profile, name)
                if fit == 0 and len(judged) >= DELETE_AT:
                    fix += " If that does not help, change it again or delete it."
        out.append({"name": name, "sent": len(week), "fit": fit, "judged": len(judged),
                    "unsorted": len(week) - len(judged), "silent": silent, "fix": fix})
    return sorted(out, key=lambda a: a["name"].lower())


def summary(rows: list, profile: scorer.Profile | None, now: datetime, agent: str = naming.DEFAULT) -> tuple[str, str]:
    """(where the alerts stand in a line, what waits on the student) for the alerts' fold on the Careers page."""
    listed = report(rows, profile, now, agent)
    if not listed:
        return "No alert has sent a job yet.", ""
    running, jobs = sum(1 for a in listed if not a["silent"]), sum(a["sent"] for a in listed)
    fixes = sum(1 for a in listed if a["fix"])
    return (f"{running} running, {jobs} job{'' if jobs == 1 else 's'} this week", f"{fixes} to change" if fixes else "")


def section(rows: list, profile: scorer.Profile | None, read_at: datetime | None, now: datetime,
            agent: str = naming.DEFAULT) -> str:
    """The alerts' part of the Careers page, under the heading its fold gives it. Nothing until a search is described."""
    if profile is None:
        return ""
    made, listed = starter(profile), report(rows, profile, now, agent)
    lines = []
    for a in listed:
        if a["silent"]:
            summary = ""
        elif a["sent"] and not a["judged"]:       # not sorted is not unfit
            summary = f"{a['sent']} job{'s' if a['sent'] != 1 else ''} this week, not sorted yet."
        else:
            fits = "none of them a fit" if a["fit"] == 0 else "all of them a fit" if a["fit"] == a["sent"] else f"{a['fit']} of them a fit"
            summary = f"{a['sent']} job{'s' if a['sent'] != 1 else ''} this week" + (f", {fits}" if a["sent"] else "")
            if a["unsorted"] and a["sent"]:
                summary += f", {a['unsorted']} not sorted yet"
            summary += "."
        fix = f" <span class=carwhy>{esc(a['fix'])}</span>" if a["fix"] else ""
        lines.append(f"<li><b>{esc(a['name'])}</b><br>{esc(summary)}{fix}</li>")
    # An alert's email names its alert; a job LinkedIn picked itself names none, and is not an alert at work.
    recent = any(r.source == "alert" and r.alert and now - r.received_at <= SILENT for r in rows)
    quiet = (f"<p>{esc(agent)} is reading, and no LinkedIn alert email has arrived in two weeks. On LinkedIn, check your "
             f"alerts are set to Email, and to the address {esc(agent)} reads.</p>" if read_at is not None and not recent else "")
    add = ""
    if any(a["judged"] for a in listed) and sum(a["fit"] for a in listed) < SCARCE:
        have = " ".join(a["name"].lower() for a in listed)
        new = next((s for s in made if s["words"].strip('"').lower() not in have), None)
        if new:
            add = (f"<p>{esc('Few of this week' + chr(39) + 's jobs fit. Try adding')} an alert for {esc(new['words'])}"
                   + (f" in {esc(new['place'])}" if new["place"] else "") + ".</p>")
    create = "".join(
        f"<li><b>{esc(s['words'])}</b>{' in ' + esc(s['place']) if s['place'] else ''}<br>"
        f"<span class=dim>{esc('; '.join(s['filters']))}. Daily, by email.</span><br>"
        f"<a href='{esc(s['url'], quote=True)}' rel='noopener noreferrer' target=_blank>Open this search on LinkedIn</a></li>"
        for s in made)
    # Open until an alert's first email has reached StudyBuddy; folded after, when the week's report is the news.
    started = any(r.source == "alert" and r.alert for r in rows)
    how = f"<details class=carhow{'' if started else ' open'}><summary>How to create an alert</summary>{HOW.format(agent=esc(agent))}</details>"
    return (f"<p>StudyBuddy cannot change your alerts: you make each change yourself. {WHERE}</p>"
            + quiet + (f"<ul>{''.join(lines)}</ul>" if lines else "") + add
            + how + "<p>Alerts worth creating for your search:</p>"
            + (f"<ul>{create}</ul>" if create else ""))
