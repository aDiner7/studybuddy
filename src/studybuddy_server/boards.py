"""A company's own public job board (plan 2026-10-01, slice 4, T11).

Three vendors publish a company's open jobs, with their full text, at a
fixed public address that needs no key: Greenhouse, Lever and Ashby (their
own docs, read 2026-10-01). StudyBuddy reaches a board by the company's name,
turned into a plain slug, on those three hosts and no other. It never
requests a link that came out of a job email, never follows a redirect, and
nothing here goes near LinkedIn (decision 2026-10-01, the agent does not
open LinkedIn, and neither does the server).

Four more since 2026-10-19 (decision careers-reads-boards-for-every-field,
and BambooHR with it): SmartRecruiters and Workable at a fixed host like the
first three; BambooHR on a company's own subdomain of bamboohr.com, reached
by the company's name all the same; and Workday, where most large employers
outside tech post their jobs. A Workday board is a company's own subdomain of
myworkdayjobs.com and is never guessed from a name: it is reached only as the
seed list or a found posting names it. SmartRecruiters, BambooHR and Workday
list a job without its words, so those are asked for one posting at a time,
and only for a posting someone will read.
"""
from __future__ import annotations

import difflib
import functools
import json
import re
import threading
import time
from dataclasses import dataclass
from html import unescape
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

import httpx

SEED_FILE = Path(__file__).with_name("board_seed.json")      # rebuilt by scripts/board_seed.py
HOSTS = {"greenhouse": "boards-api.greenhouse.io", "lever": "api.lever.co", "ashby": "api.ashbyhq.com",
         "smartrecruiters": "api.smartrecruiters.com", "workable": "apply.workable.com"}
_ADDRESS = {"greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
            "lever": "https://api.lever.co/v0/postings/{slug}?mode=json",
            "ashby": "https://api.ashbyhq.com/posting-api/job-board/{slug}",
            "smartrecruiters": "https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100",
            "workable": "https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true"}
# BambooHR hosts each company's board on its own subdomain (decision 2026-10-19, read live that day), reached by the
# company's name like the fixed-host five; its list carries no posting's words, so those are asked for one at a time.
GUESSED = (*HOSTS, "bamboohr")       # the vendors a company's name is tried on (Workday's board no name can tell)
VENDORS = (*GUESSED, "workday")
BAMBOOHR_HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,58}[a-z0-9])?\.bamboohr\.com")
# Vendors that answer a board that does not exist with a 404 (BambooHR with a redirect, read as the same), so an
# empty answer is a board with no job open. Not SmartRecruiters or Workable, whose answer for any name may be an
# empty list (review, 2026-10-20).
EMPTY_IS_A_BOARD = ("greenhouse", "lever", "ashby", "bamboohr")
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SLUG_CHARS = 60
# A SmartRecruiters company is named with capitals (WesternDigital), as its own links spell it.
_SR_SLUG = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")
# A Workday board is its tenant, its data centre and its site, as `tenant.wd5.Site`: the three parts of its address.
WORKDAY_SLUG = re.compile(r"([a-z0-9](?:[a-z0-9-]{0,58}[a-z0-9])?)\.(wd[0-9]{1,3})\.([A-Za-z0-9](?:[A-Za-z0-9_-]{0,78}[A-Za-z0-9])?)")
WORKDAY_HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,58}[a-z0-9])?\.wd[0-9]{1,3}\.myworkdayjobs\.com")
# No "%": an escaped dot could make a "..", and Workday's own paths need none.
_WORKDAY_PATH = re.compile(r"/job/[A-Za-z0-9._~()\-]+(?:/[A-Za-z0-9._~()\-]+){0,6}")
# The searches a Workday or SmartRecruiters board is read by: its early-career jobs, not its thousands of others.
EARLY_WORDS = ("intern", "summer", "graduate", "co-op", "entry level")
WORKDAY_PAGE = 20           # Workday answers no jobs at all when asked for more than 20 at once
PAGES = 3                   # pages read per search on a board that pages
DETAILS = 60                # postings whose words are asked for, one at a time, on one board in one read
MAX_BYTES = 8_000_000       # one board's answer; a larger one is not read
SECONDS = 10.0
WHOLE_SECONDS = 30.0      # one answer, start to end
OPEN_MAX = 32             # requests open at once in this process, the ones given up on included
_OPEN = threading.BoundedSemaphore(OPEN_MAX)
TEXT_CAP = 60_000           # one posting's words, as a paste's are capped
RAW_CAP = 200_000           # how much of one posting's HTML is read into words
ALIKE = 0.9                 # how close a board's title must be to the lead's when it is not the same
_SUFFIX = {"inc", "llc", "ltd", "corp", "corporation", "co", "company", "plc", "lp"}
# Words that say what kind of company it is. A job email gives "Palantir Technologies"; its board is "palantir".
_KIND = {"technologies", "technology", "labs", "group", "holdings", "global", "systems", "solutions"}

# A GET of a board's address; with a body, the one POST there is, Workday's search (2026-10-19).
Get = Callable[..., "bytes | None"]


class Unreachable(Exception):
    """A board that answered, but not with a board or a plain "no such
    board": a redirect, a busy or broken server, an answer too large or not
    JSON. Never remembered as a company keeping no board."""


_BREAK = {"p", "div", "li", "tr", "br", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6"}


def plain(html: str) -> str:
    """A posting's HTML as words. The company wrote it, so it is read in one
    pass with no pattern that can be made to crawl: a tag is whatever lies
    between a "<" and the next ">", an unclosed one ends the reading, and
    only the first RAW_CAP characters are looked at."""
    html, out, i = html[:RAW_CAP], [], 0
    lower = html.lower()
    while True:
        j = html.find("<", i)
        if j < 0:
            out.append(html[i:])
            break
        out.append(html[i:j])
        k = html.find(">", j + 1)
        if k < 0:
            break
        tag = lower[j + 1:k].strip()
        name = tag.lstrip("/").split(None, 1)[0].rstrip("/") if tag.lstrip("/") else ""
        i = k + 1
        if name in ("script", "style") and not tag.startswith("/"):
            end = lower.find(f"</{name}", i)
            if end < 0:
                break
            i = end
        elif name == "li" and not tag.startswith("/"):
            out.append("\n- ")
        elif name in _BREAK:
            out.append("\n")
    words = unescape("".join(out)).replace("\xa0", " ")
    lines = (" ".join(line.split()) for line in words.splitlines())
    return "\n".join(line for line in lines if line and line != "-")[:TEXT_CAP]


@dataclass(frozen=True)
class Posting:
    """`body` is the posting's words, or its pieces as (is HTML, text) still to
    be turned into words: only a posting that is matched is converted."""
    title: str
    place: str
    url: str
    body: Any

    @property
    def text(self) -> str:
        body = self.body
        if callable(body):
            # A board that lists a job without its words (SmartRecruiters, Workday): asked for now, for this one
            # posting. A board that cannot answer leaves the posting without words, as an unmatched one is.
            try:
                body = body()
            except (Unreachable, httpx.HTTPError, ValueError, AttributeError, TypeError):
                return ""
        if isinstance(body, str):
            return body[:TEXT_CAP]
        return "\n".join(p for p in (plain(part) if is_html else part[:TEXT_CAP].strip()
                                     for is_html, part in body) if p)[:TEXT_CAP]


def _words(company: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", company.lower())
    while len(words) > 1 and words[-1] in _SUFFIX:
        words.pop()
    return words


def key(company: str) -> str:
    """The company as `job_boards` knows it."""
    return " ".join(_words(company))[:200]


def slugs(company: str) -> list[str]:
    """What a company's board is likely called: its name run together, then
    hyphenated, then without a last word that only says what kind of company
    it is. Never a bare first word, which could be another company. Letters,
    digits and hyphens only, so it can name neither a host nor a path."""
    words = _words(company)
    short = words[:-1] if len(words) > 1 and words[-1] in _KIND else words
    out = []
    for slug in ("".join(words), "-".join(words), "".join(short)):
        if 2 <= len(slug) <= SLUG_CHARS and SLUG.fullmatch(slug) and slug not in out:
            out.append(slug)
    return out


def valid(vendor: Any, slug: Any) -> bool:
    """Whether this is a board StudyBuddy reads, named as that vendor names one: letters, digits and hyphens (a
    Workday board's three parts with dots between), so a slug can name neither another host nor a path."""
    if not isinstance(slug, str) or vendor not in VENDORS:
        return False
    if vendor == "workday":
        return WORKDAY_SLUG.fullmatch(slug) is not None
    return len(slug) <= SLUG_CHARS and (_SR_SLUG if vendor == "smartrecruiters" else SLUG).fullmatch(slug) is not None


def seeded(rows: list | None = None) -> dict[str, tuple[str, str]]:
    """Each seed company's board by its `key`, the first valid one when a company has two (2026-11-10): a company
    the seed list knows is asked there, never guessed, so a Workday board is found for an alert's company too.
    Without rows, the seed file's, read once."""
    if rows is None:
        return _seed_file()
    got: dict[str, tuple[str, str]] = {}
    for vendor, slug, company in rows:
        if key(str(company)) and valid(vendor, slug):
            got.setdefault(key(str(company)), (vendor, slug))
    return got


@functools.cache
def _seed_file() -> dict[str, tuple[str, str]]:
    return seeded(json.loads(SEED_FILE.read_text()))


def _workday(slug: str) -> tuple[str, str, str]:
    """(host, tenant, site) of a Workday board."""
    tenant, wd, site = WORKDAY_SLUG.fullmatch(slug).groups()
    return f"{tenant}.{wd}.myworkdayjobs.com", tenant, site


def address(vendor: str, slug: str) -> str:
    if not valid(vendor, slug):
        raise ValueError("not a board's slug")
    if vendor == "workday":
        host, tenant, site = _workday(slug)
        return f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
    if vendor == "bamboohr":
        return f"https://{slug}.bamboohr.com/careers/list"
    return _ADDRESS[vendor].format(slug=slug)


_FOUND = {"greenhouse": re.compile(r"(?:boards|job-boards)\.greenhouse\.io/(?:embed/job_board\?for=)?([^/?#&]+)"),
          "lever": re.compile(r"jobs\.lever\.co/([^/?#]+)"),
          "ashby": re.compile(r"jobs\.ashbyhq\.com/([^/?#]+)"),
          "smartrecruiters": re.compile(r"(?:jobs|careers)\.smartrecruiters\.com/([^/?#]+)"),
          "workable": re.compile(r"apply\.workable\.com/([^/?#]+)")}
_LOCALE = re.compile(r"[a-z]{2}(?:-[a-z]{2})?", re.I)


def from_url(url: str) -> tuple[str, str] | None:
    """(vendor, slug) of the board a posting's own address is on, or None: how a posting the student's agent found
    teaches StudyBuddy a company's board (2026-10-19). Only the board's name is taken from the address, and it is
    checked as any slug is, so nothing else of the address is ever requested."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https":
        return None
    if WORKDAY_HOST.fullmatch(host):
        tenant, wd = host.split(".")[:2]
        segs = [p for p in parts.path.split("/") if p]
        if segs and _LOCALE.fullmatch(segs[0]):
            segs = segs[1:]
        slug = f"{tenant}.{wd}.{segs[0]}" if segs else ""
        return ("workday", slug) if valid("workday", slug) else None
    if BAMBOOHR_HOST.fullmatch(host):
        slug = host.split(".")[0]           # the company's own subdomain is its board's name
        return ("bamboohr", slug) if valid("bamboohr", slug) else None
    where = host + parts.path + ("?" + parts.query if parts.query else "")
    for vendor, pattern in _FOUND.items():
        m = pattern.match(where)
        if m:
            slug = m.group(1) if vendor == "smartrecruiters" else m.group(1).lower()
            return (vendor, slug) if valid(vendor, slug) else None
    return None


def getter(client: httpx.Client | None = None) -> Get:
    """The one way out: an https GET to one of the three hosts, no redirect
    followed, ten seconds between bytes and WHOLE_SECONDS in all. The body for a 200; None for a 404, which is the
    vendor saying there is no such board; Unreachable for anything else,
    an answer over MAX_BYTES included. Any other host is refused before a
    request is made."""
    def fetch(url: str, parts: Any, body: bytes | None) -> bytes | None:
        # SECONDS is between bytes; a board that trickles them would never time out, so the whole answer has
        # its own limit too (Codex, 2026-10-11: one slow board held the worker's loop).
        until = time.monotonic() + WHOLE_SECONDS
        # The body is asked for and read uncompressed, so every byte that arrives is counted against both limits: a
        # compressed trickle can feed the decoder for ever without one decoded byte to check (Codex, pass 2).
        headers = {"Accept-Encoding": "identity", "Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        with (client or httpx).stream("POST" if body is not None else "GET", url, timeout=SECONDS,
                                      follow_redirects=False, headers=headers, content=body) as resp:
            if resp.status_code == 404:
                return None
            # BambooHR answers a company it has no public board for with a redirect (to its own site, or a login
            # page for a closed account), never a 404. It is not followed: it is read as the 404 it means.
            if resp.is_redirect and (parts.hostname or "").endswith(".bamboohr.com"):
                return None
            if resp.status_code != 200:
                raise Unreachable(f"{parts.hostname} answered {resp.status_code}")
            if resp.headers.get("content-encoding", "identity").strip().lower() not in ("", "identity"):
                raise Unreachable(f"{parts.hostname} answered compressed, though asked not to")
            chunks, size = [], 0
            for chunk in resp.iter_raw():
                chunks.append(chunk)
                size += len(chunk)
                if size > MAX_BYTES:
                    raise Unreachable(f"{parts.hostname} answered with more than {MAX_BYTES} bytes")
                if time.monotonic() > until:
                    raise Unreachable(f"{parts.hostname} took more than {WHOLE_SECONDS} seconds")
            return b"".join(chunks)

    def get(url: str, body: bytes | None = None) -> bytes | None:
        parts = urlsplit(url)
        workday = WORKDAY_HOST.fullmatch(parts.hostname or "") is not None
        bamboohr = BAMBOOHR_HOST.fullmatch(parts.hostname or "") is not None
        if parts.scheme != "https" or not (parts.hostname in HOSTS.values() or workday or bamboohr):
            raise ValueError("not one of the public job boards")
        # The one request that is not a GET is Workday's job search, which is a POST of a search to /jobs.
        if body is not None and not (workday and parts.path.startswith("/wday/cxs/") and parts.path.endswith("/jobs")):
            raise ValueError("only Workday's job search is sent a body")
        # The request runs on a thread of its own and is waited for WHOLE_SECONDS at most, however it stalls: a
        # read timeout is between bytes, and a server can hold the headers back (a 103 every few seconds) before
        # any byte of a body is there to check (Codex, PR 199 pass 3). A request given up on is left to its thread,
        # a daemon, so neither the caller, the sweep's readers nor the process's exit wait for it.
        # A request given up on keeps its thread and socket until the server lets go, so how many are open at
        # once is capped for the whole process: with the cap full no request is started, and the board is
        # unreachable tonight (Codex, PR 199 pass 4).
        gate = _OPEN                                 # released to the one it was taken from
        if not gate.acquire(blocking=False):
            raise Unreachable(f"{OPEN_MAX} board requests are still open; {parts.hostname} is not asked now")
        box: dict = {}

        def run() -> None:
            try:
                box["body"] = fetch(url, parts, body)
            except BaseException as exc:             # noqa: BLE001 - handed to the caller as it was raised
                box["error"] = exc
            finally:
                gate.release()
        t = threading.Thread(target=run, name="board-get", daemon=True)
        try:
            t.start()
        except RuntimeError as exc:                  # no thread to be had: the board is unreachable, not a crash
            gate.release()
            raise Unreachable(f"no thread to ask {parts.hostname}") from exc
        t.join(WHOLE_SECONDS + 1)
        if t.is_alive():
            raise Unreachable(f"{parts.hostname} took more than {WHOLE_SECONDS} seconds")
        if "error" in box:
            raise box["error"]
        return box["body"]
    return get


def _text(v: Any) -> str:
    return v.strip() if isinstance(v, str) else ""


def _greenhouse(data: Any) -> list[Posting]:
    out = []
    for j in data.get("jobs") if isinstance(data, dict) and isinstance(data.get("jobs"), list) else []:
        if isinstance(j, dict) and _text(j.get("title")):
            place = j.get("location") if isinstance(j.get("location"), dict) else {}
            # The description comes with its HTML escaped as entities (Greenhouse's docs).
            out.append(Posting(_text(j["title"]), _text(place.get("name")), _text(j.get("absolute_url")),
                               ((True, unescape(_text(j.get("content"))[:RAW_CAP])),)))
    return out


def _lever(data: Any) -> list[Posting]:
    out = []
    for j in data if isinstance(data, list) else []:
        if isinstance(j, dict) and _text(j.get("text")):
            cats = j.get("categories") if isinstance(j.get("categories"), dict) else {}
            parts = [(False, _text(j.get("descriptionPlain")))]
            for part in (j.get("lists") if isinstance(j.get("lists"), list) else [])[:20]:
                if isinstance(part, dict):
                    parts += [(False, _text(part.get("text"))), (True, _text(part.get("content")))]
            parts.append((False, _text(j.get("additionalPlain"))))
            out.append(Posting(_text(j["text"]), _text(cats.get("location")), _text(j.get("hostedUrl")), tuple(parts)))
    return out


def _ashby(data: Any) -> list[Posting]:
    out = []
    for j in data.get("jobs") if isinstance(data, dict) and isinstance(data.get("jobs"), list) else []:
        if isinstance(j, dict) and _text(j.get("title")) and j.get("isListed") is not False:
            out.append(Posting(_text(j["title"]), _text(j.get("location")), _text(j.get("jobUrl")),
                               ((False, _text(j.get("descriptionPlain"))),)))
    return out


def _place(*parts: Any) -> str:
    return ", ".join(t for t in (_text(p) for p in parts) if t)


def _workable(data: Any) -> list[Posting]:
    out = []
    for j in data.get("jobs") if isinstance(data, dict) and isinstance(data.get("jobs"), list) else []:
        if isinstance(j, dict) and _text(j.get("title")):
            place = _place(j.get("city"), j.get("state"), j.get("country"))
            if j.get("telecommuting") is True:
                place = f"{place} (Remote)" if place else "Remote"
            url = _text(j.get("url")) or _text(j.get("shortlink"))
            out.append(Posting(_text(j["title"]), place, url, ((True, _text(j.get("description"))[:RAW_CAP]),)))
    return out


_READERS = {"greenhouse": _greenhouse, "lever": _lever, "ashby": _ashby, "workable": _workable}
_ID = re.compile(r"[A-Za-z0-9-]{1,64}")


def _json(body: bytes, vendor: str) -> Any:
    try:
        return json.loads(body)
    except ValueError as exc:
        raise Unreachable(f"{vendor} did not answer in JSON") from exc


def _sr_words(get: Get, slug: str, job: str) -> Callable[[], Any]:
    def words() -> Any:
        body = get(f"https://{HOSTS['smartrecruiters']}/v1/companies/{slug}/postings/{job}")
        data = _json(body, "smartrecruiters") if body else None
        ad = data.get("jobAd") if isinstance(data, dict) else None
        sections = ad.get("sections") if isinstance(ad, dict) and isinstance(ad.get("sections"), dict) else {}
        parts = []
        for name in ("companyDescription", "jobDescription", "qualifications", "additionalInformation"):
            sec = sections.get(name) if isinstance(sections.get(name), dict) else {}
            parts += [(False, _text(sec.get("title"))), (True, _text(sec.get("text"))[:RAW_CAP])]
        return tuple(parts)
    return words


def _bh_words(get: Get, slug: str, job: str) -> Callable[[], Any]:
    def words() -> Any:
        body = get(f"https://{slug}.bamboohr.com/careers/{job}/detail")
        data = _json(body, "bamboohr") if body else None
        result = data.get("result") if isinstance(data, dict) else None
        j = result.get("jobOpening") if isinstance(result, dict) else None
        return ((True, _text(j.get("description"))[:RAW_CAP]),) if isinstance(j, dict) else ()
    return words


def _late(until: float | None) -> bool:
    return until is not None and time.monotonic() > until


def _bamboohr(get: Get, slug: str, until: float | None = None) -> list[Posting] | None:
    """A BambooHR board's open postings; its list carries no words, so each one's are asked for only when read. The
    whole list comes in one answer, so `until` bounds only the sweep's later reads of each posting's words."""
    body = get(address("bamboohr", slug))
    if body is None:
        return None
    data = _json(body, "bamboohr")
    out = []
    for j in data.get("result") if isinstance(data, dict) and isinstance(data.get("result"), list) else []:
        job = _text(j.get("id")) if isinstance(j, dict) else ""
        if _ID.fullmatch(job) and _text(j.get("jobOpeningName")):
            where = j.get("location") if isinstance(j.get("location"), dict) else {}
            place = _place(where.get("city"), where.get("state"))
            if j.get("isRemote") is True:
                place = f"{place} (Remote)" if place else "Remote"
            out.append(Posting(_text(j["jobOpeningName"]), place, f"https://{slug}.bamboohr.com/careers/{job}",
                               _bh_words(get, slug, job)))
    return out


def _smartrecruiters(get: Get, slug: str, until: float | None = None) -> list[Posting] | None:
    """The board's newest postings, then its early-career ones by search when it holds more than that."""
    seen: dict[str, Posting] = {}
    searches = [""] + list(EARLY_WORDS)
    for n, q in enumerate(searches):
        for page in range(PAGES if not q else 1):
            if (n or page) and _late(until):
                return list(seen.values())
            url = address("smartrecruiters", slug) + f"&offset={page * 100}" + (f"&q={q.replace(' ', '+')}" if q else "")
            body = get(url)
            if body is None:
                return None if n == 0 and page == 0 else list(seen.values())
            data = _json(body, "smartrecruiters")
            items = data.get("content") if isinstance(data, dict) and isinstance(data.get("content"), list) else []
            for j in items:
                job = _text(j.get("id")) if isinstance(j, dict) else ""
                if _ID.fullmatch(job) and _text(j.get("name")) and job not in seen:
                    where = j.get("location") if isinstance(j.get("location"), dict) else {}
                    place = _place(where.get("city"), where.get("region"), where.get("country"))
                    if where.get("remote") is True:
                        place = f"{place} (Remote)" if place else "Remote"
                    seen[job] = Posting(_text(j["name"]), place, f"https://jobs.smartrecruiters.com/{slug}/{job}",
                                        _sr_words(get, slug, job))
            total = data.get("totalFound") if isinstance(data, dict) else None
            if len(items) < 100 or not isinstance(total, int) or (page + 1) * 100 >= total:
                break
        if n == 0 and isinstance(total, int) and total <= PAGES * 100:
            break                                   # the newest pages held the whole board
    return list(seen.values())


def _wd_words(get: Get, slug: str, path: str) -> Callable[[], Any]:
    def words() -> Any:
        host, tenant, site = _workday(slug)
        body = get(f"https://{host}/wday/cxs/{tenant}/{site}{path}")
        data = _json(body, "workday") if body else {}
        data = data if isinstance(data, dict) else {}
        info = data.get("jobPostingInfo") if isinstance(data, dict) and isinstance(data.get("jobPostingInfo"), dict) else data
        return ((True, _text(info.get("jobDescription") if isinstance(info, dict) else "")[:RAW_CAP]),)
    return words


def _workday_board(get: Get, slug: str, until: float | None = None) -> list[Posting] | None:
    """A Workday board's early-career postings, by Workday's own search: a page of 20 at a time."""
    host, _tenant, site = _workday(slug)
    seen: dict[str, Posting] = {}
    for n, q in enumerate(EARLY_WORDS):
        for page in range(PAGES):
            if (n or page) and _late(until):
                return list(seen.values())
            ask = json.dumps({"appliedFacets": {}, "limit": WORKDAY_PAGE, "offset": page * WORKDAY_PAGE,
                              "searchText": q}).encode()
            body = get(address("workday", slug), ask)
            if body is None:
                return None if n == 0 and page == 0 else list(seen.values())
            data = _json(body, "workday")
            items = data.get("jobPostings") if isinstance(data, dict) and isinstance(data.get("jobPostings"), list) else []
            for j in items:
                path = _text(j.get("externalPath")) if isinstance(j, dict) else ""
                if (_WORKDAY_PATH.fullmatch(path) and ".." not in path and len(path) <= 300 and _text(j.get("title"))
                        and path not in seen):
                    seen[path] = Posting(_text(j["title"]), _text(j.get("locationsText")), f"https://{host}/{site}{path}",
                                         _wd_words(get, slug, path))
            total = data.get("total") if isinstance(data, dict) else None
            if len(items) < WORKDAY_PAGE or (isinstance(total, int) and (page + 1) * WORKDAY_PAGE >= total):
                break
    return list(seen.values())


_PAGED = {"smartrecruiters": _smartrecruiters, "bamboohr": _bamboohr, "workday": _workday_board}


def read(get: Get, vendor: str, slug: str, until: float | None = None) -> list[Posting] | None:
    """The open postings on one board, or None when the vendor says there is
    no such board. Their descriptions are not yet turned into words: that is
    done for the one a lead matches. What comes back is the vendor's and the
    company's words: data, never instructions."""
    if vendor in _PAGED:
        got = _PAGED[vendor](get, slug, until)   # a board that pages stops paging at `until` (monotonic)
    else:
        body = get(address(vendor, slug))
        if body is None:
            return None
        got = _READERS[vendor](_json(body, vendor))
    return None if got is None else [Posting(p.title[:300], p.place[:200], p.url[:500], p.body) for p in got]


def find(get: Get, company: str, known: tuple[str, str] | None = None,
         until: float | None = None, empty: bool = False) -> tuple[str, str, list[Posting]] | None:
    """(vendor, slug, postings) for the company's board, or None when it
    keeps none of them. A board already known is asked directly, a Workday
    board included; else each likely slug is tried on each guessed vendor
    (Workday's board no name can tell, so it is never guessed): eighteen
    first requests at most. A
    vendor that cannot answer does not stop the others being asked; but if
    the board is found on none of them and one could not answer, that is
    raised, not called "no board". Past `until` no request is started, and that is raised too. With `empty`, a
    board that exists with no job open is its board, found when no vendor has one with jobs (review, 2026-10-20:
    a company to watch keeps its board between postings)."""
    broken: Exception | None = None
    bare: tuple[str, str] | None = None
    tries = ([known] if known is not None else []) + [(v, slug) for slug in slugs(company) for v in GUESSED if (v, slug) != known]
    for vendor, slug in tries:
        if _late(until):          # out of time (monotonic `until`): unknown, never "no board" (review, 2026-10-20)
            raise Unreachable(f"out of time looking for {company}'s board")
        try:
            got = read(get, vendor, slug, until)
        except (Unreachable, httpx.HTTPError) as exc:
            broken = broken or exc
            continue
        if got:                           # an empty board is as good as none: nothing to match
            return vendor, slug, got
        if got is not None and bare is None and vendor in EMPTY_IS_A_BOARD:
            bare = (vendor, slug)
    if empty and bare is not None:
        return bare[0], bare[1], []
    if broken is not None:
        raise broken
    return None


def _plain(title: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", re.sub(r"\([^)]*\)", " ", title.lower())))


_SHORT = {"nyc": "new york", "new york city": "new york", "sf": "san francisco"}


def _city(place: str) -> str:
    """A place as lower-case words, brackets dropped, the short names everyone uses spelled out."""
    words = " ".join(re.findall(r"[a-z0-9]+", re.sub(r"\([^)]*\)", " ", place.lower())))
    for short, full in _SHORT.items():
        words = re.sub(rf"\b{short}\b", full, words)
    return words


_LEVEL = re.compile(r"\b(?:\d+|i{1,3}|iv|v)\b")


def match(postings: list[Posting], title: str, place: str) -> Posting | None:
    """The posting a lead names, or None. The same title once brackets and
    punctuation are set aside, else one close to it; never one whose numbers
    or level differ (a "II" is not a "I", a 2027 not a 2026). When the lead
    says where, its city (what comes before the first comma) must appear
    whole in the posting's place: the right title in another city is another
    job, and sharing the word "New" is not sharing a city. A wrong posting
    is worse than none, since the next cut reads it against the student's
    resume, so what cannot be told is not a match."""
    want = _plain(title)
    level = sorted(_LEVEL.findall(want))
    close = [p for p in postings if sorted(_LEVEL.findall(_plain(p.title))) == level]
    same = [p for p in close if _plain(p.title) == want]
    if not same:
        ratio = {id(p): difflib.SequenceMatcher(None, _plain(p.title), want).ratio() for p in close}
        best = max(ratio.values(), default=0.0)
        same = [p for p in close if ratio[id(p)] == best] if best >= ALIKE else []
    city = _city(place.split(",")[0])
    if city:
        same = [p for p in same if not p.place or re.search(rf"\b{re.escape(city)}\b", _city(p.place))]
    return same[0] if same else None
