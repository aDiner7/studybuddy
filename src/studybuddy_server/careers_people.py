"""The people at a company the student's agent finds on public pages, their work email, and the outreach record
(decision 2026-10-11). Nothing here fetches a page, looks a person up or probes a mail server: the agent finds,
StudyBuddy keeps, checks and schedules."""
from __future__ import annotations

import ipaddress
import logging
import os
import re
import time
import uuid
from datetime import date, timedelta
from typing import Any
from urllib.parse import unquote, urlsplit

import dns.exception
import dns.resolver
import httpx
from sqlalchemy import text

from studybuddy_server import boards, campus, careers, careers_contacts
from studybuddy_server.db import shared_scope, student_scope

log = logging.getLogger(__name__)

PEOPLE_A_CALL = 20
VERIFY_DAYS = 30                 # a person is re-checked on their page this often before anyone writes to them
FACT_DAYS = 365                  # a fact a message cites happened in the last 12 months (decision 2026-10-24)
FACTS_A_PERSON = 5
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MONTH = re.compile(r"^(\d{4})-(\d{2})$")
# A title outranks the month they joined: a new hiring manager is a hiring manager (decision 2026-10-26).
_RECENT = ("CASE WHEN {0} IN ('peer_engineer', 'other') AND {1} >= current_date - "
           f"{careers_contacts.RECENT_HIRE_DAYS} THEN 'recent_hire' ELSE {{0}} END")
FOLLOW_UP_DAYS = (5, 12)         # the follow-ups, in days after the first message went
_EMAIL = re.compile(r"^[A-Za-z0-9._%+'-]{1,64}@([A-Za-z0-9-]{1,63}\.)+[A-Za-z]{2,24}$")
_NOT_PAGES = ("linkedin.com", "lnkd.in")
# Where a work email came from, best first (decisions 2026-10-11 and 2026-10-12): the student has it, the company
# printed it, the student's own Apollo verified it, StudyBuddy guessed it from the company's pattern.
# A checked guess (decision 2026-10-19) ranks after Apollo and before a plain guess.
# Monday 00:00 on the student's campus, not the session's (UTC on Fly), as results and the notes count their week:
# every count of the week's messages starts here, so none rolls into next week on Sunday evening. Takes :s and :tz.
WEEK_START = ("(SELECT date_trunc('week', now() AT TIME ZONE z) AT TIME ZONE z FROM (SELECT coalesce((SELECT u.timezone "
              "FROM students s JOIN universities u ON u.id = s.university_id WHERE s.id = :s), :tz) AS z) q)")
BASIS_RANK = {"given": 0, "published": 0, "apollo": 1, "verified": 2, "guessed": 3}
APOLLO_SOURCE = "https://www.apollo.io"     # the source of a person the student's Apollo found: no page to cite
# The source of a person the student's own Happenstance found with no public page (plan 2026-10-24, H1): someone they
# know through their own mail or contacts, or the mutual who can introduce them.
HAPPENSTANCE_SOURCE = "https://happenstance.ai"
_RANK_SQL = ("CASE {} WHEN 'given' THEN 0 WHEN 'published' THEN 0 WHEN 'apollo' THEN 1 WHEN 'verified' THEN 2 "
             "WHEN 'guessed' THEN 3 ELSE 4 END")


class Refused(ValueError):
    pass


def _host(url: str) -> str:
    """A link's host as a resolver reads it: lowercased, without the trailing dot, in IDNA (Codex, 2026-10-19:
    linkedin.com. and a full-width dot got past the check). A host that will not encode is no host."""
    # A browser reads a backslash as a slash and decodes a percent-encoded host (Codex, 2026-10-19:
    # https://%6cinkedin.com/ and https://linkedin.com\\@evil.com/ open LinkedIn): neither is a host here.
    if "\\" in url:
        return ""
    try:
        parts = urlsplit(url)
        if "%" in parts.netloc:
            return ""
        host = (parts.hostname or "").lower()
        return host.encode("idna").decode("ascii").rstrip(".").lower() if host else ""
    except (ValueError, UnicodeError):
        return ""


_PROFILE = re.compile(r"/in/[A-Za-z0-9_%-]{2,100}/?")


def linkedin_profile(url: Any) -> str | None:
    """A person's LinkedIn profile link the student may open (decision 2026-10-19): https, linkedin.com, /in/<name>,
    nothing after it. Kept for the student; no agent ever opens it."""
    if url in (None, ""):
        return None
    if not isinstance(url, str) or len(url) > 200:
        raise Refused("linkedin_url is a LinkedIn profile link, https://www.linkedin.com/in/<name>")
    try:
        parts = urlsplit(url.strip())
        bad = (parts.scheme != "https" or _host(url.strip()) not in ("linkedin.com", "www.linkedin.com")
               or parts.query or parts.fragment or parts.username or parts.password or parts.port
               or not _PROFILE.fullmatch(parts.path))
        # Decoded, the name is a name: never %2e%2e, which a browser reads as LinkedIn's root (Codex, 2026-11-10).
        name = unquote(parts.path[len("/in/"):].rstrip("/"))
        bad = bad or not name.strip(".") or any(ch in name for ch in "/\\?#")
    except ValueError:                 # a port that is no number (Codex, 2026-10-19): no link, never a crash
        bad = True
    if bad:
        raise Refused("linkedin_url is a LinkedIn profile link, https://www.linkedin.com/in/<name>")
    return f"https://www.linkedin.com{parts.path.rstrip('/')}"


def _on_linkedin(url: Any) -> bool:
    host = _host(url) if isinstance(url, str) else ""
    return any(host == h or host.endswith("." + h) for h in _NOT_PAGES)


def _linkedin_search(c: Any, sid: uuid.UUID) -> bool:
    """Whether the student turned on LinkedIn people search (decision 2026-11-10)."""
    return bool(c.execute(text("SELECT careers_plan->'linkedin_search' = 'true'::jsonb FROM preferences "
                               "WHERE student_id = :s"), {"s": sid}).scalar())


def public_page(url: Any) -> str:
    """A page the agent may cite: https or http, a real host, and never LinkedIn (decision 2026-10-01)."""
    link = careers.http_link(url) if isinstance(url, str) else None
    host = _host(link or "")
    if not link or not host or len(link) > 500:
        raise Refused("source_url is the public page you found the person on")
    if any(host == h or host.endswith("." + h) for h in _NOT_PAGES):
        raise Refused("never a LinkedIn page: cite the company's own page, a talk, a blog or GitHub")
    return link


def _parts(name: str) -> tuple[str, str]:
    words = [w for w in re.split(r"[^a-z]+", name.lower()) if w]
    return (words[0], words[-1]) if len(words) >= 2 else (words[0] if words else "", "")


_PATTERNS = {
    "first.last": lambda f, l: f"{f}.{l}", "firstlast": lambda f, l: f + l, "flast": lambda f, l: f[:1] + l,
    "f.last": lambda f, l: f"{f[:1]}.{l}", "first": lambda f, l: f, "first_last": lambda f, l: f"{f}_{l}",
    "lastf": lambda f, l: l + f[:1], "last": lambda f, l: l, "firstl": lambda f, l: f + l[:1],
}


def learn_pattern(examples: list[dict]) -> tuple[str, str] | None:
    """(pattern, domain) from addresses the company itself publishes, each with its owner's name; or None when
    they do not agree. One domain, and the pattern every example fits."""
    domains, fits = set(), None
    for ex in examples:
        name, email = ex.get("name"), ex.get("email")
        if not isinstance(name, str) or not isinstance(email, str) or not _EMAIL.match(email):
            raise Refused("each pattern example is a name and the address published for them")
        local, domain = email.lower().split("@", 1)
        f, l = _parts(name)
        if not f or not l:
            continue
        domains.add(domain)
        mine = {p for p, make in _PATTERNS.items() if make(f, l) == local}
        fits = mine if fits is None else fits & mine
    if len(domains) != 1 or not fits:
        return None
    pattern = next(p for p in _PATTERNS if p in fits)          # the more specific pattern first, in _PATTERNS' order
    return pattern, domains.pop()


def guess(name: str, learnt: tuple[str, str]) -> str | None:
    f, l = _parts(name)
    if not f or not l:
        return None
    email = f"{_PATTERNS[learnt[0]](f, l)}@{learnt[1]}"
    return email if _EMAIL.match(email) else None


def _joined(value: Any) -> date:
    """The month a person joined their company, from their page: never in the future."""
    m = _MONTH.match(value) if isinstance(value, str) else None
    if not m or not 1900 <= int(m[1]) or not 1 <= int(m[2]) <= 12 or date(int(m[1]), int(m[2]), 1) > date.today():
        raise Refused("joined is the month they joined the company, YYYY-MM, as their page says, never a future one")
    return date(int(m[1]), int(m[2]), 1)


FUNDED_DAYS = 90         # a round this recent makes its company's founders the people who decide (decision 2026-11-19)


def funded(c: Any, sid: uuid.UUID, keys: list[str]) -> set[str]:
    """The companies among these that raised a pre-seed or seed round in the last FUNDED_DAYS, as the student's agent
    sent them (decision 2026-11-19)."""
    if not keys:
        return set()
    return set(c.execute(text("SELECT company_key FROM funded_companies WHERE student_id = :s AND company_key = ANY(:k) "
                              "AND announced_on > current_date - :d"), {"s": sid, "k": keys, "d": FUNDED_DAYS}).scalars())


def submit(c: Any, sid: uuid.UUID, args: dict) -> dict:
    company, people, examples = args.get("company"), args.get("people"), args.get("pattern_examples") or []
    if not isinstance(company, str) or not boards.key(company):
        raise Refused("company is the company's name")
    if not isinstance(people, list) or not 1 <= len(people) <= PEOPLE_A_CALL:
        raise Refused(f"people is a list of 1 to {PEOPLE_A_CALL} people at that company")
    if not isinstance(examples, list) or len(examples) > 10:
        raise Refused("pattern_examples is at most ten published addresses with their owners' names")
    learnt = learn_pattern(examples) if examples else None
    company = " ".join(company.replace("\x00", "").split())[:200]
    rows: dict[str, dict] = {}
    facts: dict[str, dict[str, dict]] = {}
    gone: list[str] = []
    linkedin: bool | None = None          # asked only when a person comes from LinkedIn
    raised: bool | None = None            # asked only when a guessed address is sent
    for p in people:
        if not isinstance(p, dict) or set(p) - {"name", "title", "source_url", "email", "email_basis", "why",
                                                "linkedin_url", "facts", "gone", "broker", "joined"}:
            raise Refused("each person has name, title, source_url, email, email_basis, linkedin_url, why, facts, "
                          "gone, broker and joined")
        if "broker" in p and not isinstance(p["broker"], bool):
            raise Refused("broker is true for a mutual who works elsewhere and can introduce the student")
        joined = _joined(p["joined"]) if "joined" in p else None
        name = " ".join(str(p.get("name") or "").replace("\x00", "").split())[:120]
        if not name:
            raise Refused("each person has a name")
        if p.get("gone") is True:
            # The page no longer names them there (decision 2026-10-24): kept as gone, never written to again.
            gone.append("p:" + careers._hash(name.lower(), boards.key(company)))
            continue
        title = " ".join(str(p.get("title") or "").split())[:200]
        email, basis = p.get("email"), p.get("email_basis")
        if email is not None and basis == "guessed":
            # A company that just raised publishes no address (decision 2026-11-19): the agent's own guess is
            # allowed there, ranked last as every guess is, and the student is told it is one.
            raised = bool(funded(c, sid, [boards.key(company)])) if raised is None else raised
            if not raised:
                raise Refused("email_basis guessed is only for a company sent with submit_funded in the last "
                              f"{FUNDED_DAYS} days; elsewhere leave the email out and StudyBuddy guesses from "
                              "pattern_examples")
        if email is not None:
            if not isinstance(email, str) or not _EMAIL.match(email) \
                    or basis not in ("given", "published", "apollo") + (("guessed",) if raised else ()):
                raise Refused("an email you give is a real address with email_basis given (the student has it), "
                              "published (printed on the source page) or apollo (the student's own Apollo verified "
                              "it); leave it out and StudyBuddy guesses")
            email = email.lower()
        elif learnt is not None:
            email = guess(name, learnt)
            basis = "guessed" if email else None
        else:
            basis = None
        k = "p:" + careers._hash(name.lower(), boards.key(company))
        kept = rows.get(k)
        # The last broker true or false said for this person in this call (Codex, H1 pass 3); None when never said.
        flag = p["broker"] if "broker" in p else (kept or {}).get("x")
        src, found_on = p.get("source_url"), None
        if _on_linkedin(src):
            # Their profile, found in the student's own browser with LinkedIn search on (decision 2026-11-10); a
            # search page, a company page or a short link is never a source. Off, it is refused as before.
            linkedin = _linkedin_search(c, sid) if linkedin is None else linkedin
            if not linkedin:
                public_page(src)
            parts = urlsplit(src.strip())
            try:
                found_on = linkedin_profile(f"{parts.scheme}://{parts.netloc}{parts.path}")
            except Refused:
                raise Refused("a source_url on LinkedIn is the person's profile, https://www.linkedin.com/in/<name>, "
                              "never a search, company or short link") from None
        url = APOLLO_SOURCE if basis == "apollo" and not src else found_on or public_page(src)
        if kept and kept["b"] and BASIS_RANK[kept["b"]] < BASIS_RANK.get(basis or "", 4):
            email, basis = kept["e"], kept["b"]       # the same person twice: a worse source never replaces a better
            if basis == "published":
                url = kept["u"]                       # nor the page that printed the address it keeps (Codex)
        if kept and kept["b"] == "published" and basis == "published" and kept["e"] == email:
            url = kept["u"]                           # nor its page: a published address keeps the page printing it
        rows[k] = {"s": sid, "k": k, "n": name, "t": title, "c": company, "ck": boards.key(company),     # one a person
                   "a": "broker" if flag is True else careers_contacts.classify(title), "kb": flag is None, "x": flag,
                   "j": joined if joined is not None else (kept or {}).get("j"),
                   "u": url, "e": email,
                   # A later row for the same person with no why keeps the earlier one (Codex, H1 pass 4).
                   "b": basis, "w": " ".join(str(p.get("why") or "").split())[:300] or (kept or {}).get("w", ""),
                   "li": linkedin_profile(p.get("linkedin_url")) or found_on or (kept or {}).get("li")}
        facts.setdefault(k, {}).update(_facts(k, p.get("facts")))
    careers_contacts.lock(c, sid)
    if gone:
        found = set(c.execute(text("SELECT person_key FROM people WHERE student_id = :s AND person_key = ANY(:r)"),
                              {"s": sid, "r": gone}).scalars())
        if set(gone) - found:
            raise Refused("no such person to mark gone: send their name as careers_read contacts has it")
        c.execute(text("UPDATE people SET gone_at = coalesce(gone_at, now()), verified_at = now() "
                       "WHERE student_id = :s AND person_key = ANY(:r)"), {"s": sid, "r": gone})
        # Writing to them ends, a conversation they answered excepted.
        c.execute(text("UPDATE outreach SET status = 'stopped', next_due = NULL, updated_at = now() "
                       "WHERE student_id = :s AND ref = ANY(:r) AND status IN ('drafted', 'sent')"),
                  {"s": sid, "r": gone})
    if not rows:
        return {"kept": 0, "guessed": 0, "pattern": learnt[0] if learnt else None, "refs": [], "facts": {},
                "gone": len(gone)}
    c.execute(text(
        "INSERT INTO people (student_id, person_key, name, title, company, company_key, archetype, source_url, email, "
        f"email_basis, why, linkedin_url, joined) VALUES (:s, :k, :n, :t, :c, :ck, {_RECENT.format(':a', 'CAST(:j AS date)')}, "
        ":u, :e, :b, :w, :li, :j) "
        "ON CONFLICT (student_id, person_key) "
        # Sent again is re-checked today, and back on their page if they were gone (decision 2026-10-24).
        # A mutual stays one when sent again without the flag (Codex, H1 passes 1 and 2); broker false undoes it.
        "DO UPDATE SET title = EXCLUDED.title, archetype = CASE WHEN people.archetype = 'broker' AND :kb THEN 'broker' "
        # The month they joined is kept when a re-check leaves it out, and read again at each re-check: past a year
        # they are their title again.
        f"ELSE {_RECENT.format('EXCLUDED.archetype', 'coalesce(EXCLUDED.joined, people.joined)')} END, "
        "joined = coalesce(EXCLUDED.joined, people.joined), verified_at = now(), gone_at = NULL, "
        "linkedin_url = coalesce(EXCLUDED.linkedin_url, people.linkedin_url), "
        # A published address keeps the page that printed it, unless the new page prints it too.
        # So does one kept over a worse source, an Apollo address included (Codex, PR 203).
        f"source_url = CASE WHEN people.email_basis = 'published' AND {_RANK_SQL.format('EXCLUDED.email_basis')} > 0 "
        "THEN people.source_url ELSE EXCLUDED.source_url END, "
        # A worse source never replaces a better: a guess never an Apollo address, Apollo never a printed one.
        # A guess the company's mail server rejected is never taken back (decision 2026-10-19).
        f"email = CASE WHEN {_RANK_SQL.format('people.email_basis')} < {_RANK_SQL.format('EXCLUDED.email_basis')} "
        "OR (EXCLUDED.email_basis = 'guessed' AND EXCLUDED.email = ANY(people.rejected_emails)) "
        "THEN people.email ELSE coalesce(EXCLUDED.email, people.email) END, "
        f"email_basis = CASE WHEN {_RANK_SQL.format('people.email_basis')} < {_RANK_SQL.format('EXCLUDED.email_basis')} "
        "OR (EXCLUDED.email_basis = 'guessed' AND EXCLUDED.email = ANY(people.rejected_emails)) "
        "THEN people.email_basis ELSE coalesce(EXCLUDED.email_basis, people.email_basis) END, "
        # A mutual's why names who they introduce: a re-check sent without one keeps it.
        "why = CASE WHEN people.archetype = 'broker' AND EXCLUDED.why = '' THEN people.why ELSE EXCLUDED.why END"),
        list(rows.values()))
    told = [{"s": sid, "k": k, "f": fk, **f} for k, kf in facts.items() for fk, f in kf.items()]
    if told:
        c.execute(text("INSERT INTO person_facts (student_id, person_key, fact_key, fact, source_url, fact_date) "
                       "VALUES (:s, :k, :f, :fact, :url, :d) ON CONFLICT (student_id, person_key, fact_key) "
                       "DO UPDATE SET source_url = EXCLUDED.source_url, fact_date = EXCLUDED.fact_date"), told)
        # Kept as the privacy page says (Codex, 2026-10-24): a person's five newest, none past 12 months.
        c.execute(text(
            "DELETE FROM person_facts f USING (SELECT person_key, fact_key, fact_date, row_number() OVER (PARTITION BY "
            "person_key ORDER BY fact_date DESC, found_at DESC, fact_key) AS n FROM person_facts WHERE student_id = :s "
            "AND person_key = ANY(:r)) x WHERE f.student_id = :s AND f.person_key = x.person_key "
            "AND f.fact_key = x.fact_key AND (x.n > :most OR x.fact_date < CURRENT_DATE - CAST(:d AS int))"),
            {"s": sid, "r": list(facts), "most": FACTS_A_PERSON, "d": FACT_DAYS})
    return {"kept": len(rows), "guessed": sum(r["b"] == "guessed" for r in rows.values()),
            "pattern": learnt[0] if learnt else None, "refs": list(rows),
            "facts": {k: list(kf) for k, kf in facts.items() if kf}, "gone": len(gone)}


def _facts(ref: str, given: Any) -> dict[str, dict]:
    """The dated facts about one person a message may cite (decision 2026-10-24), by key: each said in at most 300
    characters, with the public page it came from and the day it happened, in the last 12 months."""
    if given in (None, []):
        return {}
    if not isinstance(given, list) or len(given) > FACTS_A_PERSON:
        raise Refused(f"facts is a list of at most {FACTS_A_PERSON} facts about the person")
    out: dict[str, dict] = {}
    today = date.today()
    for f in given:
        if not isinstance(f, dict) or set(f) - {"fact", "source_url", "date"}:
            raise Refused("each fact has fact, source_url and date")
        said = " ".join(str(f.get("fact") or "").replace("\x00", "").split())
        if not said or len(said) > 300:
            raise Refused("a fact is said in 1 to 300 characters")
        when = f.get("date")
        if not isinstance(when, str) or not _DATE.match(when):
            raise Refused("a fact's date is the day it happened, YYYY-MM-DD")
        try:
            day = date.fromisoformat(when)
        except ValueError:
            raise Refused("a fact's date is the day it happened, YYYY-MM-DD") from None
        if day > today:
            raise Refused("a fact's date is the day it happened, never one to come")
        if day < today - timedelta(days=FACT_DAYS):
            raise Refused("a fact is from the last 12 months: an older one says nothing about them today")
        out["f:" + careers._hash(ref, said.lower())] = {"fact": said, "url": public_page(f.get("source_url")),
                                                       "d": day}
    return out


REACHER_PER_DOMAIN = 20          # checks a company domain a day (decision 2026-10-19, point 3)
REACHER_PER_DAY = 200            # checks across StudyBuddy a day; Reacher's own throttle holds the same (deploy/reacher)
REACHER_DAYS = 90                # an address checked, or a catch-all domain, is not asked again for this long
REACHER_SECONDS = 15             # one check; a server slower than this is left for a later submit
REACHER_PER_CALL = 3             # checks in one submit_people call, inside REACHER_CALL_SECONDS in all (security review)
REACHER_CALL_SECONDS = 20
REACHER_PER_STUDENT = 30         # checks for one student a day, so one student cannot spend everyone's day


def _reacher(email: str) -> dict:
    """StudyBuddy's own Reacher (docs/reacher.md) on one address: its answer. On /v1, where its throttle holds, with the
    shared secret. Raises httpx.HTTPError when it cannot answer."""
    resp = httpx.post(os.environ["STUDYBUDDY_REACHER_URL"].rstrip("/") + "/v1/check_email", json={"to_email": email},
                      headers={"x-reacher-secret": os.environ.get("STUDYBUDDY_REACHER_SECRET", "")}, timeout=REACHER_SECONDS)
    resp.raise_for_status()
    return resp.json()


DNS_SECONDS = 5                  # every lookup for one domain, in all
MX_HOSTS = 5                     # a domain naming more mail servers than this is refused
# IPv6 prefixes that carry an IPv4 address inside (::/8 holds the compatible and mapped forms; NAT64, 6to4, Teredo): a private IPv4 wrapped in one reads as
# global to ipaddress, so they are refused outright; a real mail server is never on one (security review).
_WRAPPED = [ipaddress.ip_network(n) for n in ("::/8", "64:ff9b::/96", "64:ff9b:1::/48", "2002::/16", "2001::/32")]


def _public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    return ip.is_global and not (ip.version == 6 and any(ip in n for n in _WRAPPED))


def _mail_hosts_public(domain: str) -> bool | None:
    """Whether every mail server the domain names sits on a public address (security review, 2026-10-19): an address
    a student's agent proposes must never send Reacher into StudyBuddy's private network or a cloud's metadata service.
    False for any non-public answer, IPv4 or IPv6, and for a domain with no mail server, a null MX (RFC 7505) or a
    server with no address; None when DNS could not answer now, so the guess waits. Reacher resolves again when it
    asks, so a domain that changes its answers in between is not caught here: that gap is accepted
    (docs/reacher.md)."""
    end = time.monotonic() + DNS_SECONDS

    def left() -> float:
        return end - time.monotonic()

    if left() <= 0:
        return None
    try:
        hosts = [str(r.exchange).rstrip(".") for r in dns.resolver.resolve(domain, "MX", lifetime=left())]
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return False
    except dns.exception.DNSException:
        return None
    if not hosts or any(not h for h in hosts) or len(hosts) > MX_HOSTS:
        return False
    for host in hosts:
        found = []
        for kind in ("A", "AAAA"):
            if left() <= 0:
                return None                                  # one deadline for every lookup: try again later
            try:
                found += [a.to_text() for a in dns.resolver.resolve(host, kind, lifetime=left())]
            except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
                continue
            except dns.exception.DNSException:
                return None
        if not found or any(not _public(a) for a in found):
            return False
    return True


_TO_CHECK = text(
    "SELECT person_key, email FROM people WHERE student_id = :s AND person_key = ANY(:r) AND email_basis = 'guessed' "
    "AND (checked_email IS DISTINCT FROM email OR checked_at < now() - make_interval(days => :d))")
# Today's count for the domain, started afresh on a new day, under the row's lock; and whether it is catch-all.
_COUNT = text(
    "INSERT INTO reacher_domains (domain, day, n) VALUES (:d, current_date, 0) ON CONFLICT (domain) DO UPDATE "
    "SET n = CASE WHEN reacher_domains.day = current_date THEN reacher_domains.n ELSE 0 END, day = current_date "
    "RETURNING n, coalesce(catch_all_until > now(), false) AS catch_all")


_STUDENT_COUNT = text(
    "INSERT INTO reacher_students (student_id, day, n) VALUES (:s, current_date, 0) ON CONFLICT (student_id) DO UPDATE "
    "SET n = CASE WHEN reacher_students.day = current_date THEN reacher_students.n ELSE 0 END, day = current_date "
    "RETURNING n")


def check(engine: Any, sid: uuid.UUID, refs: list[str]) -> None:
    """Ask StudyBuddy's Reacher about each guessed address among `refs` (decision 2026-10-19): `safe` makes it `verified`,
    `invalid` takes it away for good, anything else is noted and the guess stays. Off while STUDYBUDDY_REACHER_URL is
    unset. Never a given, published or Apollo address; once an address; past a cap, or with Reacher down, the guess
    waits for a later submit. Each in its own short transaction: a slow mail server never holds a row."""
    if not os.environ.get("STUDYBUDDY_REACHER_URL") or not refs:
        return
    with student_scope(engine, sid) as c:
        todo = c.execute(_TO_CHECK, {"s": sid, "r": list(refs), "d": REACHER_DAYS}).all()
    deadline, asked = time.monotonic() + REACHER_CALL_SECONDS, 0
    for ref, email in todo:
        if asked >= REACHER_PER_CALL or time.monotonic() >= deadline:
            break                                            # the rest wait for a later submit, unchecked
        domain = email.rsplit("@", 1)[1]
        public = _mail_hosts_public(domain)
        if public is None:
            continue                                         # DNS could not answer: the guess waits
        if not public:
            # Never asked, nothing spent; noted so the same guess is not looked up again for REACHER_DAYS.
            with student_scope(engine, sid) as c:
                c.execute(text("UPDATE people SET check_result = 'mail_not_public', checked_at = now(), checked_email = :e "
                               "WHERE student_id = :s AND person_key = :k AND email = :e AND email_basis = 'guessed'"),
                          {"s": sid, "k": ref, "e": email})
            log.info("reacher %s mail_not_public", domain)
            continue
        with student_scope(engine, sid) as c:
            # One check is counted at a time across StudyBuddy, so two calls at once never both take the 200th.
            c.execute(text("SELECT pg_advisory_xact_lock(hashtext('studybuddy.reacher'))"))
            mine = c.execute(_COUNT, {"d": domain}).first()
            total = c.execute(text("SELECT coalesce(sum(n), 0) FROM reacher_domains WHERE day = current_date")).scalar_one()
            theirs = c.execute(_STUDENT_COUNT, {"s": sid}).scalar_one()
            ask = (not mine.catch_all and mine.n < REACHER_PER_DOMAIN and total < REACHER_PER_DAY
                   and theirs < REACHER_PER_STUDENT)
            if ask:
                # Counted before the ask, whatever comes of it: an error or a timeout spends the day as a check does.
                c.execute(text("UPDATE reacher_domains SET n = n + 1 WHERE domain = :d"), {"d": domain})
                c.execute(text("UPDATE reacher_students SET n = n + 1 WHERE student_id = :s"), {"s": sid})
        if not mine.catch_all and not ask:
            continue                                         # a cap: the guess waits, unchecked
        verdict = "catch_all"
        if ask:
            asked += 1
            started = time.monotonic()
            try:
                said = _reacher(email)
            except (httpx.HTTPError, ValueError, KeyError):
                log.warning("reacher %s could not answer", domain, exc_info=True)
                continue
            reach = said.get("is_reachable")
            verdict = "catch_all" if (said.get("smtp") or {}).get("is_catch_all") \
                else reach if reach in ("safe", "invalid", "risky") else "unknown"
            log.info("reacher %s %s %d ms", domain, verdict, (time.monotonic() - started) * 1000)
            if verdict == "catch_all":
                with shared_scope(engine) as c:
                    c.execute(text("UPDATE reacher_domains SET catch_all_until = now() + make_interval(days => :n) "
                                   "WHERE domain = :d"), {"d": domain, "n": REACHER_DAYS})
        at = {"s": sid, "k": ref, "e": email, "v": verdict}
        with student_scope(engine, sid) as c:
            # Only while the row still holds this guess: a better address that came meanwhile is never touched.
            if verdict == "safe":
                set_ = "email_basis = 'verified', "
            elif verdict == "invalid":
                # Every rejected guess is kept (Codex, PR 296): a pattern changed back never brings one again.
                set_ = "email = NULL, email_basis = NULL, rejected_emails = array_append(rejected_emails, :e), "
            else:
                set_ = ""
            c.execute(text(f"UPDATE people SET {set_}check_result = :v, checked_at = now(), checked_email = :e "
                           "WHERE student_id = :s AND person_key = :k AND email = :e AND email_basis = 'guessed'"), at)


STATUSES = ("drafted", "sent", "replied", "stopped")


MESSAGE_MAX = 1200


def record(c: Any, sid: uuid.UUID, ref: Any, channel: Any, status: Any, send: Any = None, message: Any = None,
           facts: Any = None) -> dict:
    """One step of writing to one person. `send` numbers the message a draft or a send is of (1 the first, 2 and 3 the
    follow-ups), so a report retried, or arriving late, is a report once. The follow-ups fall due on day 5 and day 12 after the first went, then none; a
    reply or a stop ends them for good."""
    if channel not in ("email", "linkedin") or status not in STATUSES or not isinstance(ref, str) or len(ref) > 300:
        raise Refused("submit_outreach takes a ref from careers_read contacts, channel email or linkedin, and status "
                      "drafted, sent, replied or stopped")
    if status in ("drafted", "sent") and (not isinstance(send, int) or isinstance(send, bool)
                                          or not 1 <= send <= len(FOLLOW_UP_DAYS) + 1):
        raise Refused("a draft or a send takes send: 1 for the first message, 2 and 3 for the follow-ups (careers_read "
                      "week gives it as send)")
    if message is not None and (channel != "linkedin" or status != "drafted" or not isinstance(message, str)
                                or not message.strip() or len(message) > MESSAGE_MAX):
        raise Refused(f"message is the LinkedIn text you wrote, up to {MESSAGE_MAX} characters, with a linkedin draft")
    kind, _, key = ref.partition(":")
    exists = {
        "c": "SELECT 1 FROM connections WHERE student_id = :s AND live AND contact_key = :k",
        "p": "SELECT 1 FROM people WHERE student_id = :s AND person_key = :k",
    }.get(kind)
    careers_contacts.lock(c, sid)                      # two reports at once must not both read the same row
    if exists is None or c.execute(text(exists), {"s": sid, "k": key if kind == "c" else ref}).first() is None:
        raise Refused("no such person: use a ref careers_read contacts gave you")
    was = c.execute(text("SELECT status, channel, cardinality(sends) AS n, drafted, message FROM outreach WHERE student_id = :s "
                         "AND ref = :r"), {"s": sid, "r": ref}).first()
    n = was.n if was else 0
    new_text = (was is not None and isinstance(message, str) and send == was.drafted
                and message.strip() != (was.message or ""))
    if status == "drafted" and kind == "p" and not (
            was is not None and (was.status in ("replied", "stopped") or send <= n
                                 or (send <= was.drafted and not new_text))):
        # Only a draft that changes something is checked (Codex, 2026-10-24): a report retried after the person went
        # stale, gone or factless, its LinkedIn text unchanged included, stays the no-op it was.
        _cited(c, sid, ref, facts)
    if message is not None and was is not None and was.channel != "linkedin":
        # Writing to them is by email (Codex, 2026-10-19): LinkedIn text, for this draft or a follow-up, would be kept
        # and never shown. Every write of the text below passes here first.
        raise Refused("writing to this person is by email, in the student's Gmail, not LinkedIn: there is no text to "
                      "keep for it")
    if (was is not None and message is not None and status == "drafted" and was.status not in ("replied", "stopped")
            and send == was.drafted and send > n):
        # The text for the draft that waits, sent after it (Codex, 2026-10-19): kept, no count moved.
        c.execute(text("UPDATE outreach SET message = :m, updated_at = now() WHERE student_id = :s AND ref = :r"),
                  {"s": sid, "r": ref, "m": message.strip()})
        return {"ref": ref, "status": was.status, "sent": n, "note": "the message's text is kept for the student"}
    if was is not None and (was.status in ("replied", "stopped") or (status in ("drafted", "sent") and send <= n)
                            or (status == "drafted" and send <= was.drafted)):
        return {"ref": ref, "status": was.status, "sent": n, "note": "already recorded; nothing changed"}
    if status in ("drafted", "sent") and send != n + 1:
        raise Refused(f"{n} sent so far: the next message is send {n + 1}")
    if was is not None and channel != was.channel:
        # A follow-up is drafted the way writing to them went (code review, 2026-10-20). A send is what happened, so
        # one made the other way is recorded and moves the channel (code review: refusing it left no true record and
        # the follow-ups went the old way), except while LinkedIn text waits for the student to paste, which a send
        # reported another way would drop unsent (Codex, 2026-10-20).
        if status == "drafted" and was.status == "sent":
            raise Refused(f"writing to this person is by {was.channel}: draft the follow-up there too")
        if status == "sent" and was.channel == "linkedin" and was.message is not None and was.drafted > n:
            raise Refused("a LinkedIn message waits for the student to paste: record that one as sent, on linkedin")
    if status == "drafted" and was is not None and was.status == "sent":
        # A follow-up drafted: it waits on the student, and is not offered for drafting again.
        c.execute(text("UPDATE outreach SET drafted = :d, updated_at = now(), message = coalesce(:m, message) "
                       "WHERE student_id = :s AND ref = :r"),
                  {"s": sid, "r": ref, "d": send, "m": message.strip() if isinstance(message, str) else None})
        return {"ref": ref, "status": "sent", "sent": n, "drafted": send,
                "note": f"follow-up drafted; record it as sent, send {send}, when the student sends it"}
    due = c.execute(text(
        "INSERT INTO outreach AS o (student_id, ref, channel, status, sends, drafted, message) "
        "VALUES (:s, :r, :ch, :st, CASE WHEN :st = 'sent' THEN ARRAY[now()] ELSE '{}' END, "
        "CASE WHEN :st = 'drafted' THEN 1 ELSE 0 END, :m) "
        "ON CONFLICT (student_id, ref) DO UPDATE SET channel = EXCLUDED.channel, status = EXCLUDED.status, "
        "sends = o.sends || EXCLUDED.sends, updated_at = now(), "
        # The LinkedIn text waits on the student while drafted; once sent it is not kept.
        "message = CASE WHEN EXCLUDED.status = 'drafted' THEN coalesce(EXCLUDED.message, o.message) END "
        "RETURNING o.sends"), {"s": sid, "r": ref, "ch": channel, "st": status,
                               "m": message.strip() if isinstance(message, str) else None}).scalar_one()
    sends = len(due)
    next_due = None
    if status == "sent" and sends <= len(FOLLOW_UP_DAYS):
        next_due = c.execute(text("UPDATE outreach SET next_due = (sends[1] AT TIME ZONE 'UTC')::date + CAST(:d AS int) "
                                  "WHERE student_id = :s AND ref = :r RETURNING next_due"),
                             {"s": sid, "r": ref, "d": FOLLOW_UP_DAYS[sends - 1]}).scalar_one()
    else:
        c.execute(text("UPDATE outreach SET next_due = NULL WHERE student_id = :s AND ref = :r"), {"s": sid, "r": ref})
    return {"ref": ref, "status": status, "sent": sends, "next_due": next_due.isoformat() if next_due else None}


FACT_RULE = ("a draft to a person cites `facts`: the key of at least one fact about them, from the last 12 months, "
             "that careers_read week gave as person_facts")


def _cited(c: Any, sid: uuid.UUID, ref: str, facts: Any) -> None:
    """A draft to a person found on a public page is to someone re-checked in VERIFY_DAYS, still at the company, and
    cites at least one of their own facts from the last 12 months (decision 2026-10-24). Checked without a model."""
    who = c.execute(text("SELECT gone_at IS NOT NULL AS gone, verified_at >= now() - make_interval(days => :v) AS fresh "
                         "FROM people WHERE student_id = :s AND person_key = :r"),
                    {"s": sid, "r": ref, "v": VERIFY_DAYS}).one()
    if who.gone:
        raise Refused("their page no longer names them at the company: write to someone else there")
    if not who.fresh:
        raise Refused(f"re-check this person first: re-open their page (or the student's Apollo) and send them again "
                      f"with submit_people; their details are over {VERIFY_DAYS} days old")
    if (not isinstance(facts, list) or not 1 <= len(facts) <= FACTS_A_PERSON
            or not all(isinstance(f, str) and len(f) <= 100 for f in facts)):
        raise Refused(FACT_RULE)
    held = c.execute(text("SELECT count(*) FROM person_facts WHERE student_id = :s AND person_key = :r "
                          "AND fact_key = ANY(:f) AND fact_date >= CURRENT_DATE - CAST(:d AS int)"),
                     {"s": sid, "r": ref, "f": list(set(facts)), "d": FACT_DAYS}).scalar_one()
    if held != len(set(facts)):
        raise Refused(FACT_RULE)


VERIFY_RULE = ("Re-check this person before writing: re-open `source_url` (or the student's Apollo or Happenstance) today. If they still "
               "work there, send them again with submit_people, with the title the page shows now and any facts; if "
               "the page no longer names them, send them with gone true. Then write.")
BROKER_FOLLOW_UP = ("This mutual works elsewhere: a short follow-up asking again whether they could introduce the "
                    "student to the person their why names. Never a referral or a job.")
BROKER_VERIFY_RULE = ("Re-check this mutual before writing: ask the student's Happenstance today whether they still "
                      "know the person their why names. If they do, send them again with submit_people; if not, send "
                      "them with gone true. Then write.")
# A person found on LinkedIn while the student had LinkedIn search on, re-checked after they turned it off
# (Codex, 2026-11-10): their profile is not reopened.
LINKEDIN_OFF_VERIFY_RULE = ("Re-check this person before writing, off LinkedIn: the student turned LinkedIn search "
                            "off, so never open `source_url`. Find them on the company's own pages, or the student's "
                            "Apollo or Happenstance, and send them again with submit_people with that page as "
                            "source_url and the title it shows now. Found nowhere else: do not write to them.")
RESEARCH_RULE = ("Find at least one fact about this person from the last 12 months first (a talk, a post, a project "
                 "they led, a launch, a move), on public pages only, and send it with submit_people facts. Then write.")


def annotate(c: Any, sid: uuid.UUID, messages: list[dict]) -> list[dict]:
    """Each message to a person found on a public page, as handed out (decision 2026-10-24): with their facts from
    the last 12 months, newest first, to cite; or the rule to re-check them, or to find a fact first. One statement."""
    refs = list({m["ref"] for m in messages if isinstance(m.get("ref"), str) and m["ref"].startswith("p:")})
    if not refs:
        return messages
    rows = {r.ref: r for r in c.execute(text(
        "SELECT p.person_key AS ref, p.source_url, p.archetype, p.verified_at >= now() - make_interval(days => :v) AS fresh, "
        "coalesce((SELECT careers_plan->'linkedin_search' = 'true'::jsonb FROM preferences "
        "WHERE student_id = p.student_id), false) AS linkedin_on, "
        "coalesce(json_agg(json_build_object('key', f.fact_key, 'fact', f.fact, 'date', f.fact_date, "
        "'source_url', f.source_url) ORDER BY f.fact_date DESC, f.fact_key) FILTER (WHERE f.fact_key IS NOT NULL), "
        "'[]') AS facts FROM people p LEFT JOIN person_facts f ON f.student_id = p.student_id "
        "AND f.person_key = p.person_key AND f.fact_date >= CURRENT_DATE - CAST(:d AS int) "
        "WHERE p.student_id = :s AND p.person_key = ANY(:r) "
        "GROUP BY p.student_id, p.person_key, p.source_url, p.archetype, p.verified_at"),
        {"s": sid, "r": refs, "v": VERIFY_DAYS, "d": FACT_DAYS})}
    out = []
    for m in messages:
        r = rows.get(m.get("ref"))
        if r is None:
            out.append(m)
        elif not r.fresh:
            rule = BROKER_VERIFY_RULE if r.archetype == "broker" else VERIFY_RULE    # the stored person, whoever hands it
            if rule is VERIFY_RULE and _on_linkedin(r.source_url) and not r.linkedin_on:
                rule = LINKEDIN_OFF_VERIFY_RULE
            out.append({**m, "verify_person": rule, "source_url": r.source_url})
        elif not r.facts:
            out.append({**m, "research_person": RESEARCH_RULE})
        else:
            out.append({**m, "person_facts": r.facts[:FACTS_A_PERSON]})
    return out


LINKEDIN_SHOWN = 10


def linkedin_drafts(c: Any, sid: uuid.UUID) -> list[dict]:
    """The LinkedIn messages the agent wrote that wait on the student to paste and send (decision 2026-10-19), newest
    first: who, at which company, their profile link where one is known, the text, and the send it is."""
    rows = c.execute(text(
        "SELECT o.ref, o.message, o.drafted, cardinality(o.sends) AS sent, coalesce(p.name, trim(k.first || ' ' || k.last)) "
        "AS name, coalesce(p.company, k.company) AS company, coalesce(p.title, k.position) AS title, "
        "coalesce(p.linkedin_url, k.profile_url) AS linkedin_url FROM outreach o "
        "LEFT JOIN people p ON p.student_id = o.student_id AND p.person_key = o.ref "
        "LEFT JOIN connections k ON k.student_id = o.student_id AND 'c:' || k.contact_key = o.ref AND k.live "
        # A draft with no text yet is shown too, so it is not lost (Codex, 2026-10-19).
        # Never one replied to or stopped, whose follow-up drafted is moot (code review, 2026-10-20).
        "WHERE o.student_id = :s AND o.channel = 'linkedin' AND o.status IN ('drafted', 'sent') "
        "AND (o.status = 'drafted' OR o.drafted > cardinality(o.sends)) "
        "ORDER BY o.updated_at DESC LIMIT :n"), {"s": sid, "n": LINKEDIN_SHOWN}).all()
    return [{"ref": r.ref, "name": r.name or "", "company": r.company or "", "title": r.title or "",
             "linkedin_url": linkedin_profile(r.linkedin_url) if _safe_profile(r.linkedin_url) else None,
             "message": r.message, "send": max(r.drafted, r.sent + 1)} for r in rows if r.name]


def email_drafts(c: Any, sid: uuid.UUID) -> list[dict]:
    """The emails the agent drafted in the student's Gmail that wait on them to send (plan 2026-10-24,
    careers-this-week, P2): who, at which company, and the send it is. Neither the week (a draft holds its place)
    nor linkedin_drafts lists them."""
    rows = c.execute(text(
        "SELECT o.ref, o.drafted, cardinality(o.sends) AS sent, coalesce(p.name, trim(k.first || ' ' || k.last)) AS name, "
        "coalesce(p.company, k.company) AS company FROM outreach o "
        "LEFT JOIN people p ON p.student_id = o.student_id AND p.person_key = o.ref "
        "LEFT JOIN connections k ON k.student_id = o.student_id AND 'c:' || k.contact_key = o.ref AND k.live "
        "WHERE o.student_id = :s AND o.channel = 'email' AND o.status IN ('drafted', 'sent') "
        "AND (o.status = 'drafted' OR o.drafted > cardinality(o.sends)) "
        "ORDER BY o.updated_at DESC LIMIT :n"), {"s": sid, "n": LINKEDIN_SHOWN}).all()
    return [{"ref": r.ref, "name": r.name or "", "company": r.company or "", "send": max(r.drafted, r.sent + 1)}
            for r in rows if r.name]


def note_drafts(c: Any, sid: uuid.UUID) -> list[dict]:
    """The notes on quiet applications the agent drafted and the student has not sent (app_followups): the week offers
    a note only until it is drafted (careers_mcp._nudges), so this is where it waits. Gone once an employer answers,
    and never to someone _nudges would not write to: stopped, or no longer named on their page (Codex, PR 361)."""
    rows = c.execute(text(
        "SELECT f.lead_key, l.title, coalesce(p.name, trim(k.first || ' ' || k.last)) AS name, "
        "coalesce(p.company, k.company, l.company) AS company, coalesce(p.email, k.email) AS email FROM app_followups f "
        "JOIN job_leads l ON l.student_id = f.student_id AND l.lead_key = f.lead_key "
        "LEFT JOIN people p ON p.student_id = f.student_id AND p.person_key = f.ref AND p.gone_at IS NULL "
        "LEFT JOIN connections k ON k.student_id = f.student_id AND 'c:' || k.contact_key = f.ref AND k.live "
        "WHERE f.student_id = :s AND f.drafted_at IS NOT NULL AND f.sent_at IS NULL "
        "AND NOT EXISTS (SELECT 1 FROM outreach o WHERE o.student_id = f.student_id AND o.ref = f.ref "
        "AND o.status = 'stopped') "
        # Someone gone or forgotten has no name: dropped before the cut, so they never crowd out one to send (Codex).
        "AND nullif(coalesce(p.name, trim(k.first || ' ' || k.last)), '') IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM job_outcomes o WHERE o.student_id = f.student_id AND o.lead_key = f.lead_key "
        "AND o.outcome <> 'none') ORDER BY f.drafted_at DESC LIMIT :n"), {"s": sid, "n": LINKEDIN_SHOWN}).all()
    return [{"lead_key": r.lead_key, "title": r.title or "", "company": r.company or "", "name": r.name, "email": r.email}
            for r in rows if r.name]


def _safe_profile(url: Any) -> bool:
    try:
        return linkedin_profile(url) is not None
    except Refused:
        return False


def forget(c: Any, sid: uuid.UUID, refs: Any) -> int:
    """Only when the student asks: delete the people named and what was recorded of writing to them."""
    if not isinstance(refs, list) or not 1 <= len(refs) <= 200 or not all(
            isinstance(r, str) and r.startswith("p:") and len(r) <= 300 for r in refs):
        raise Refused("refs is a list of 1 to 200 people's refs (p:...) from careers_read contacts")
    careers_contacts.lock(c, sid)
    c.execute(text("DELETE FROM outreach WHERE student_id = :s AND ref = ANY(:r)"), {"s": sid, "r": refs})
    return c.execute(text("DELETE FROM people WHERE student_id = :s AND person_key = ANY(:r)"),
                     {"s": sid, "r": refs}).rowcount


def outreach(c: Any, sid: uuid.UUID) -> dict[str, dict]:
    """Every person the student has written to, by ref."""
    return {r.ref: {"channel": r.channel, "status": r.status, "sent": r.n,
                    "next_due": r.next_due.isoformat() if r.next_due else None}
            for r in c.execute(text("SELECT ref, channel, status, cardinality(sends) AS n, next_due FROM outreach "
                                    "WHERE student_id = :s"), {"s": sid})}


def due(c: Any, sid: uuid.UUID) -> tuple[list[dict], int]:
    """The follow-ups due today or before and not yet drafted, oldest first, with who they go to; and the week's
    messages used: every send this week counted once whatever became of the conversation after, and every draft made
    this week and not yet sent, which holds its place."""
    rows = c.execute(text(
        "SELECT o.ref, o.channel, cardinality(o.sends) AS n, coalesce(p.name, trim(k.first || ' ' || k.last)) AS name, "
        "coalesce(p.company, k.company) AS company, coalesce(p.email, k.email) AS email, p.email_basis, p.archetype, p.why "
        "FROM outreach o LEFT JOIN people p ON p.student_id = o.student_id AND p.person_key = o.ref "
        "LEFT JOIN connections k ON k.student_id = o.student_id AND k.live AND 'c:' || k.contact_key = o.ref "
        "WHERE o.student_id = :s AND o.status = 'sent' AND o.drafted <= cardinality(o.sends) "
        # next_due is a UTC date (record), so today is the UTC date too, whatever the session's time zone.
        "AND o.next_due <= (now() AT TIME ZONE 'UTC')::date ORDER BY o.next_due, o.ref"),
        {"s": sid}).all()
    sent = c.execute(text("SELECT count(*) FROM outreach, unnest(sends) AS t WHERE student_id = :s "
                          "AND t >= " + WEEK_START), {"s": sid, "tz": campus.DEFAULT}).scalar_one()
    sent += c.execute(text("SELECT count(*) FROM outreach WHERE student_id = :s AND drafted > cardinality(sends) "
                           "AND status IN ('drafted', 'sent') AND updated_at >= " + WEEK_START),
                      {"s": sid, "tz": campus.DEFAULT}).scalar_one()
    return [{"do": "follow_up", "minutes": 1, "ref": r.ref, "name": r.name, "company": r.company,
             "channel": r.channel, "email": r.email if r.channel == "email" else None,
             "email_basis": (r.email_basis or "given") if r.channel == "email" and r.email else None,
             "follow_up": r.n + 1, "send": r.n + 1,
             **({"archetype": "broker", "why": r.why, "how": BROKER_FOLLOW_UP} if r.archetype == "broker" else {})}
            for r in rows if r.name], sent


def new_messages(c: Any, sid: uuid.UUID, keys: list[str], limit: int, per_company: int | None = None) -> list[dict]:
    """Who to write to first at these companies, among everyone not yet written to: an address the student has or the
    company printed, then one the student's own Apollo verified or StudyBuddy checked, then anyone reached only on LinkedIn (a
    connection, or a person with only a profile link: decision 2026-10-19), then a guessed address
    last (decisions 2026-10-11 and 2026-10-12); best
    archetype next. Chosen in SQL before any cut, so a company's first few written to never hide the rest."""
    if not keys or (limit <= 0 and per_company is None):
        return []
    # A founder goes first at a company that just raised (decision 2026-11-19), after the address's source as always.
    first = ("CASE WHEN archetype = 'founder' AND {} IN (SELECT company_key FROM funded_companies WHERE student_id = :s "
             f"AND announced_on > current_date - {FUNDED_DAYS}) THEN -1 ELSE ")
    order = "CASE archetype " \
            + " ".join(f"WHEN '{a}' THEN {i}" for i, a in enumerate(careers_contacts.ARCHETYPES)) \
            + f" ELSE {len(careers_contacts.ARCHETYPES)} END"
    outer, inner = first.format("ck") + order + " END", first.format("company_key") + order + " END"
    rows = c.execute(text(
        "SELECT * FROM ("
        " SELECT person_key AS ref, name, company, company_key AS ck, archetype, email, email_basis, "
        # Apollo before a checked guess (Codex, PR 296); 2 is no email at all, which goes by LinkedIn (2026-10-19).
        "  CASE WHEN email_basis IN ('given', 'published') THEN 0 WHEN email_basis = 'apollo' THEN 1 "
        "  WHEN email_basis = 'verified' THEN 1.5 WHEN email IS NULL THEN 2 ELSE 3 END "
        "  AS rank, found_at AS at, linkedin_url, why "
        " FROM people WHERE student_id = :s AND company_key = ANY(:k) AND (email IS NOT NULL OR linkedin_url IS NOT NULL) "
        "  AND gone_at IS NULL "
        " UNION ALL "
        " SELECT 'c:' || contact_key, trim(first || ' ' || last), company, company_key, archetype, email, "
        "  CASE WHEN email IS NOT NULL THEN 'given' END, CASE WHEN email IS NOT NULL THEN 0 ELSE 2 END, "
        "  connected_on::timestamptz, profile_url, NULL "
        " FROM connections WHERE student_id = :s AND live AND company_key = ANY(:k)) x "
        "WHERE NOT EXISTS (SELECT 1 FROM outreach o WHERE o.student_id = :s AND o.ref = x.ref) "
        "AND NOT EXISTS (SELECT 1 FROM app_followups f WHERE f.student_id = :s AND f.ref = x.ref "
        "AND (f.drafted_at IS NOT NULL OR f.sent_at IS NOT NULL)) "
        f"ORDER BY rank, {outer}, at DESC NULLS LAST, ref LIMIT :n"), {"s": sid, "k": keys, "n": limit}).all() \
        if per_company is None else c.execute(text(
        # The best `per_company` at each company, so one company's many never crowd out another's one (Codex, PR 204).
        "SELECT * FROM (SELECT y.*, row_number() OVER (PARTITION BY y.ck ORDER BY y.rank, y.o, y.at DESC NULLS LAST, "
        " y.ref) AS nth FROM ("
        " SELECT person_key AS ref, name, company, company_key AS ck, archetype, email, email_basis, "
        # Apollo before a checked guess (Codex, PR 296); 2 is no email at all, which goes by LinkedIn (2026-10-19).
        "  CASE WHEN email_basis IN ('given', 'published') THEN 0 WHEN email_basis = 'apollo' THEN 1 "
        "  WHEN email_basis = 'verified' THEN 1.5 WHEN email IS NULL THEN 2 ELSE 3 END "
        f"  AS rank, {inner} AS o, found_at AS at, linkedin_url, why "
        " FROM people WHERE student_id = :s AND company_key = ANY(:k) AND (email IS NOT NULL OR linkedin_url IS NOT NULL) "
        "  AND gone_at IS NULL "
        " UNION ALL "
        " SELECT 'c:' || contact_key, trim(first || ' ' || last), company, company_key, archetype, email, "
        "  CASE WHEN email IS NOT NULL THEN 'given' END, CASE WHEN email IS NOT NULL THEN 0 ELSE 2 END, "
        f"  {inner}, connected_on::timestamptz, profile_url, NULL "
        " FROM connections WHERE student_id = :s AND live AND company_key = ANY(:k)) y "
        " WHERE NOT EXISTS (SELECT 1 FROM outreach o WHERE o.student_id = :s AND o.ref = y.ref) "
        "AND NOT EXISTS (SELECT 1 FROM app_followups f WHERE f.student_id = :s AND f.ref = y.ref "
        "AND (f.drafted_at IS NOT NULL OR f.sent_at IS NOT NULL))) z "
        "WHERE z.nth <= :p ORDER BY z.rank, z.o, z.at DESC NULLS LAST, z.ref"), {"s": sid, "k": keys, "p": per_company}).all()
    return [{"do": "write", "send": 1, "minutes": 1, "ref": r.ref, "name": r.name, "company": r.company, "archetype": r.archetype,
             "how": careers_contacts.APPROACH.get(r.archetype, ""), "channel": "linkedin" if r.rank == 2 else "email",
             "email": r.email, "email_basis": r.email_basis, "linkedin_url": r.linkedin_url, "why": r.why or None} for r in rows]
