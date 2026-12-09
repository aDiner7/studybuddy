"""Canvas LMS REST client.

Every list endpoint goes through paginate(). No exceptions -- Canvas paginates
almost everything and silently returns only the first page otherwise.

Verified against docs 2026-08-27. See docs/api-findings.md. Three corrections
were made from that audit and each is load-bearing:

  1. Throttling returns HTTP 403 with body "Rate Limit Exceeded", NOT 429.
     Retrying on 429 alone would never fire; retrying on bare 403 would burn
     quota on genuine permission denials.
  2. Permission denials come back as 401 "user not authorized", not 403.
     A blanket "401 means bad token" is wrong and would trigger spurious
     re-auth when a course merely hides its Files tab.
  3. per_page has NO documented maximum. Canvas clamps silently. Never infer
     "last page" from a short response -- only the absence of a `next` link.
"""
from __future__ import annotations

import logging
import random
import re
import time
from typing import Any, Iterator
from urllib.parse import urljoin, urlparse

import requests

from .config import ConfigError, Settings, canvas_base_url
from .licence import PURCHASE_URL

log = logging.getLogger(__name__)

PAGE_SIZE = 100          # convention only; Canvas may clamp lower without error
MAX_RETRIES = 5
THROTTLE_MARKER = "rate limit exceeded"
LOW_QUOTA = 100.0        # start self-throttling below this remaining quota


class CanvasError(RuntimeError):
    """Non-retryable Canvas API failure."""


class CanvasPermissionError(CanvasError):
    """This enrollment cannot see this resource. Do not retry; fall back."""


class CanvasAuthError(CanvasError):
    """Token is invalid, expired, or revoked."""


class CanvasNotFoundError(CanvasError):
    """The resource is gone or never existed. Do not retry."""


class CanvasRequestError(CanvasError):
    """Any other 4xx: the request itself is wrong. Do not retry."""


class AmbiguousTermError(CanvasError):
    """Cannot tell which term is current. Refuse rather than guess -- operating
    on the wrong term silently ranks last year's coursework."""


DEFAULT_TERM_ID = 1      # Canvas's catch-all bucket for non-course sites


def _term_id(course: dict) -> Any:
    return (course.get("term") or {}).get("id")


def _as_int(value: Any) -> int | None:
    """Canvas returns string ids under json+canvas-string-ids, so "99" > "511"
    under a string sort. Every term comparison must go through this."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


SEASONS = ("FALL", "SPRING", "SUMMER", "WINTER")
# YU's Jewish-studies terms name their season in parentheses, which is what
# makes them matchable to the general term running alongside them.
ZMAN_SEASON = {"STAV": "FALL", "AVIV": "SPRING"}


def season_year(term_name: str | None) -> tuple[str, int] | None:
    """(SEASON, YEAR) from a term name, or None when it cannot be read.

    "Fall 2026"                -> ("FALL", 2026)
    "Zman Stav (Fall) 2026"    -> ("FALL", 2026)

    This is what makes the two parallel tracks comparable. Ids cannot do it:
    511 (Fall 2026) and 512 (Zman Stav Fall 2026) run at the same time, so
    ordering by id picks one and hides the other.
    """
    if not term_name:
        return None
    upper = term_name.upper()
    year = re.search(r"(20\d{2})", upper)
    if not year:
        return None
    season = next((s for s in SEASONS if s in upper), None)
    if season is None:
        season = next((v for k, v in ZMAN_SEASON.items() if k in upper), None)
    if season is None:
        return None
    return season, int(year.group(1))


def current_term_id(courses: list[dict]) -> Any:
    """The highest term id present, or None if there is no usable term.

    CORRECTION to docs/api-findings.md: `include[]=concluded` is documented as
    server-computed from course AND term dates, but every YU term has
    start_at/end_at null and every course has end_at null, so `concluded` is
    False on everything and the filter is a no-op. Observed 2026-08-27: it
    returned 16 courses across 5 terms.

    Term ids increment per term (402 Fall'25, 403 Zman Stav'25, 506 Spring'26,
    507 Zman Aviv'26, 511 Fall'26). That ordering is an OBSERVED CONVENTION,
    not a documented contract -- callers must log the term actually chosen so a
    wrong pick is visible rather than silent. Pin CANVAS_TERM_ID to override.
    """
    best: Any = None
    best_n: int | None = None
    for course in courses:
        raw = _term_id(course)
        n = _as_int(raw)
        if n is None or n == DEFAULT_TERM_ID:
            continue
        if best_n is None or n > best_n:
            best, best_n = raw, n
    return best


def without_dropped(courses: list[dict], dropped: set[str]) -> list[dict]:
    """Leave out the courses whose extract has been archived.

    Canvas lags Banner by up to a day. On 2026-09-05 the registrar import
    archived JUD-2640 at 14:22 and Canvas still served it at 15:00, so its
    assignments, roll call and chat links went straight back onto the
    dashboard and roster_sync asked for its extract to be written again.
    Every stage reads active_courses(), so the dropped set is applied there,
    once. Codes compare on the course part of `course_code`
    ("JUD-2640-F42" -> "JUD-2640"), the split roster_sync already uses.
    """
    kept = []
    for course in courses:
        code = (course.get("course_code") or "").rsplit("-", 1)[0]
        if code in dropped:
            log.info("Canvas still serves dropped course %s; excluded",
                     course.get("course_code"))
            continue
        kept.append(course)
    return kept


def select_current_courses(courses: list[dict], term_id: Any = None) -> list[dict]:
    """Filter to one term. Raises AmbiguousTermError rather than returning [].

    An empty result is never treated as "no classes this semester" -- it means
    the term guess or the pin is wrong, and every downstream feature would
    quietly do nothing.
    """
    pinned = term_id is not None
    chosen = term_id if pinned else current_term_id(courses)
    if chosen is None:
        raise AmbiguousTermError(
            f"No usable term id across {len(courses)} courses. "
            "Set CANVAS_TERM_ID in .env to pin one."
        )

    target = _as_int(chosen)
    if pinned:
        selected = [c for c in courses if _as_int(_term_id(c)) == target]
    else:
        # Select by SEASON+YEAR, not by id. YU runs two term tracks at once
        # (511 Fall 2026 alongside 512 Zman Stav Fall 2026); picking the highest
        # id alone drops a whole track. Falls back to id when a term name cannot
        # be parsed, so an unexpected name degrades rather than crashes.
        anchor = next(
            (season_year((c.get("term") or {}).get("name"))
             for c in courses if _as_int(_term_id(c)) == target),
            None,
        )
        if anchor is None:
            selected = [c for c in courses if _as_int(_term_id(c)) == target]
        else:
            selected = [
                c for c in courses
                if _as_int(_term_id(c)) != DEFAULT_TERM_ID
                and season_year((c.get("term") or {}).get("name")) == anchor
            ]
    if not selected:
        raise AmbiguousTermError(
            f"Term {chosen} matched none of {len(courses)} courses. "
            f"Available term ids: {sorted({_as_int(_term_id(c)) for c in courses} - {None})}"
        )

    name = (selected[0].get("term") or {}).get("name", "?")
    log.info("Term %s (%s): %d courses", chosen, name, len(selected))

    if not pinned:
        # A newly-opened future term can outrank the real one before
        # registration completes. Say so; do not silently pick it.
        counts: dict[int, int] = {}
        for c in courses:
            n = _as_int(_term_id(c))
            if n is not None and n != DEFAULT_TERM_ID:
                counts[n] = counts.get(n, 0) + 1
        prior = [n for n in counts if n < target]
        if prior and counts[max(prior)] > len(selected):
            log.warning(
                "Term %s has %d courses but term %s has %d. If registration is "
                "incomplete this is the wrong term -- pin CANVAS_TERM_ID.",
                chosen, len(selected), max(prior), counts[max(prior)],
            )
    return selected


class ModuleFiles:
    """Module `File` items as the file objects the rest of StudyBuddy already ranks.

    One GET of `/files/:id` per content id for the life of the client, which is
    one nightly run. `include[]=content_details` already carries `display_name`
    and `locked_for_user` (Canvas's `content_details` in
    `lib/api/v1/context_module.rb`), so a file that detail describes as locked,
    or that the caller does not want, is not fetched. The download URL exists
    only on the file object, so a file the caller does want is fetched once
    and remembered.
    """

    @staticmethod
    def described(item: dict) -> dict | None:
        """A file-shaped preview from content_details, or None when Canvas did
        not describe the file. `url` is empty: this is not a download."""
        if not isinstance(item, dict) or item.get("type") != "File" or not item.get("content_id"):
            return None
        details = item.get("content_details")
        if not isinstance(details, dict) or "locked_for_user" not in details:
            return None
        name = details.get("display_name")
        if not isinstance(name, str) or not name.strip():
            return None
        return {
            "id": item["content_id"],
            "display_name": name.strip(),
            "locked_for_user": bool(details.get("locked_for_user")),
            "url": "",
        }

    @staticmethod
    def cache_of(client: Any) -> dict[str, dict]:
        """The client's file cache, created on first use so a stand-in client
        shares it across the run too."""
        cache = getattr(client, "_file_by_id", None)
        if isinstance(cache, dict):
            return cache
        cache = {}
        try:
            client._file_by_id = cache
        except (AttributeError, TypeError):
            return cache
        return cache

    @staticmethod
    def fetch(client: Any, content_id: Any) -> dict | None:
        """The file object for this id, from the run's cache or one GET.
        A refusal is not cached: the next caller may still try."""
        key = str(content_id)
        cache = ModuleFiles.cache_of(client)
        if key in cache:
            return cache[key]
        try:
            got = client.get(f"/api/v1/files/{key}")
        except (CanvasError, CanvasPermissionError):
            return None
        if not isinstance(got, dict):
            return None
        cache[key] = got
        return got

    @staticmethod
    def files(client: Any, modules: list[dict] | None, keep: Any) -> list[dict]:
        """File objects for File items, in first-seen order, one GET per id.

        `keep` sees a content_details preview (its `url` may be empty) when
        Canvas sent one, and the fetch is skipped when `keep` returns false.
        An item without content_details is fetched, then dropped when `keep`
        rejects the real object. A duplicate content id is not fetched again.
        """
        cache = ModuleFiles.cache_of(client)
        seen: set[str] = set()
        found: list[dict] = []
        for module in modules or []:
            items = module.get("items") if isinstance(module, dict) else None
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict) or item.get("type") != "File" or not item.get("content_id"):
                    continue
                key = str(item["content_id"])
                if key in seen:
                    continue
                seen.add(key)
                if key in cache:
                    got = cache[key]
                    if keep(got):
                        found.append(got)
                    continue
                preview = ModuleFiles.described(item)
                if preview is not None and not keep(preview):
                    continue
                got = ModuleFiles.fetch(client, key)
                if got is None or not keep(got):
                    continue
                found.append(got)
        return found


class CanvasClient:
    """Single-threaded by design.

    Canvas quota is per-token and its cost model charges a pre-flight penalty
    for concurrent requests. The docs state a client making no more than one
    simultaneous request is unlikely to ever be throttled, which is entirely
    achievable for one student's course load. Do not add threading here.
    """

    def __init__(self, settings: Settings | None = None, *, verify_identity: bool = True) -> None:
        self.settings = settings or Settings.load()
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {self.settings.canvas_token}",
                "Accept": "application/json+canvas-string-ids",
            }
        )
        self._remaining_quota: float | None = None
        self._file_by_id: dict[str, dict] = {}
        # The self-hosted licence is checked against /users/self on every
        # client: a copied folder must fail on a friend's token, and a cache
        # would be the bypass. The hosted night already proved the token at
        # link time and stored canvas_user_id, so it passes verify_identity
        # false and does not spend that call again.
        if verify_identity:
            self._check_licence_binding()

    # ------------------------------------------------------------- licence

    def _check_licence_binding(self) -> None:
        """Refuse to run a licence on a Canvas account it does not name.

        One GET of /users/self per client, every time. There is no cache
        on purpose: a file beside the database travels with a copied
        folder, and editing it would be the bypass. A transport failure
        raises the CanvasError the rest of the sweep already treats as
        "Canvas unreachable"; an authorization failure raises its own
        subclass; both leave the licence unjudged. A malformed answer fails
        closed.
        """
        wanted = self.settings.licence_canvas_id
        if not wanted:
            raise ConfigError(
                "The licence names no Canvas account. Paste the whole STUDYBUDDY_LICENCE "
                "line from your purchase into .env."
            )
        answer = self.get("/api/v1/users/self")
        actual = answer.get("id") if isinstance(answer, dict) else None
        if not isinstance(actual, (int, str)) or isinstance(actual, bool) or not re.fullmatch(
            r"[0-9]+", str(actual)
        ):
            raise ConfigError(
                "StudyBuddy could not confirm which Canvas account this token belongs to: "
                f"Canvas answered {answer!r} to /users/self. Run scripts/set_canvas_token.sh again."
            )
        if str(actual) != wanted:
            raise ConfigError(
                "This licence belongs to a different Canvas account. Each licence is "
                f"signed to one Canvas user ID; this one is for {wanted}, and the token in "
                f".env belongs to {actual}. Buy your own at {PURCHASE_URL}"
            )

    # ---------------------------------------------------------------- core

    @staticmethod
    def _is_throttled(resp: requests.Response) -> bool:
        """Canvas signals throttling as 403 with a marker in the body.

        Matching the body is required: a bare 403 is a real permission denial
        and retrying it wastes quota and can cascade into actual throttling.
        """
        if resp.status_code not in (403, 429):
            return False
        if resp.status_code == 429:
            return True
        return THROTTLE_MARKER in (resp.text or "").lower()

    def _sleep_backoff(self, attempt: int, reason: str) -> None:
        """Exponential backoff with jitter. Canvas sends no Retry-After."""
        delay = min(2 ** attempt, 30) + random.uniform(0, 1)
        log.warning("Canvas %s, sleeping %.1fs (attempt %d)", reason, delay, attempt)
        time.sleep(delay)

    def _on_canvas(self, url: str) -> bool:
        """The bearer token rides on every request. A URL that is not this
        Canvas's origin is refused rather than followed."""
        base = urlparse(self.settings.canvas_base_url)
        dest = urlparse(url)
        return bool(dest.netloc) and dest.scheme == base.scheme and dest.netloc == base.netloc

    def _note_quota(self, resp: requests.Response) -> None:
        raw = resp.headers.get("X-Rate-Limit-Remaining")
        if raw is None:
            return
        try:
            self._remaining_quota = float(raw)
        except ValueError:
            return
        # Proactively slow down rather than waiting to be rejected.
        if self._remaining_quota < LOW_QUOTA:
            log.warning("Canvas quota low (%.1f), pausing", self._remaining_quota)
            time.sleep(1.0)

    def _request(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        if not self._on_canvas(url):
            raise CanvasError(f"Refusing a Canvas request off origin: {url}")
        attempt = 0
        while True:
            attempt += 1
            try:
                resp = self.session.request(method, url, timeout=30, **kwargs)
            except requests.RequestException as exc:
                if attempt >= MAX_RETRIES:
                    raise CanvasError(f"{method} {url} failed: {exc}") from exc
                self._sleep_backoff(attempt, "request failed")
                continue

            self._note_quota(resp)

            if self._is_throttled(resp):
                if attempt >= MAX_RETRIES:
                    raise CanvasError(f"Still throttled after {MAX_RETRIES} attempts: {url}")
                self._sleep_backoff(attempt, "throttled")
                continue

            # 408 is a dropped request, the same class as a 5xx: retry it.
            # A last attempt falls through and raises, so a stuck endpoint
            # cannot loop.
            if resp.status_code in (408, 500, 502, 503, 504) and attempt < MAX_RETRIES:
                self._sleep_backoff(attempt, f"returned {resp.status_code}")
                continue

            if resp.status_code == 401:
                # Ambiguous: Canvas uses 401 both for a dead token and for
                # "this enrollment can't see this". Distinguish on the body so
                # a hidden Files tab does not look like a revoked token.
                body = (resp.text or "").lower()
                if "user not authorized" in body or "unauthorized" in body:
                    raise CanvasPermissionError(
                        f"401 on {url} -- enrollment lacks access to this resource. "
                        "Fall back to another endpoint rather than re-authenticating."
                    )
                raise CanvasAuthError("401 -- token invalid, expired, or revoked.")

            if resp.status_code == 403:
                raise CanvasPermissionError(f"403 Forbidden on {url}: {resp.text[:200]}")

            if resp.status_code == 404:
                raise CanvasNotFoundError(f"404 on {url}: {resp.text[:200]}")

            if 400 <= resp.status_code < 500:
                raise CanvasRequestError(f"{method} {url} -> {resp.status_code}: {resp.text[:400]}")
            if not resp.ok:
                raise CanvasError(f"{method} {url} -> {resp.status_code}: {resp.text[:400]}")
            return resp

    @staticmethod
    def _json(resp: requests.Response, url: str) -> Any:
        """The body as JSON, or CanvasError. A 200 HTML page (a login wall,
        a proxy) must reach the callers that already keep last night's rows
        on CanvasError, not escape as JSONDecodeError and fail the night."""
        try:
            return resp.json()
        except ValueError as exc:
            raise CanvasError(f"{url} did not return JSON") from exc

    def paginate(self, path: str, **params: Any) -> Iterator[dict]:
        """Yield every object across all pages by following Link headers.

        The `next` URL is opaque and already carries every param including
        include[] -- follow it, never rebuild it. A relative next link is
        resolved against the page that sent it. Canvas uses bookmark cursors
        on some endpoints where a page number is meaningless. A page that is
        not a list, or is not JSON, or whose next link leaves this Canvas,
        raises, so a caller never treats a truncated fetch as the full list.
        """
        params.setdefault("per_page", PAGE_SIZE)
        url = urljoin(self.settings.canvas_base_url + "/", path.lstrip("/"))
        first = True
        seen: set[str] = set()

        while url:
            if url in seen:
                raise CanvasError(f"Pagination loop detected at {url}")
            seen.add(url)

            resp = self._request("GET", url, params=params if first else None)
            first = False

            payload = self._json(resp, url)
            if not isinstance(payload, list):
                raise CanvasError(
                    f"{url} returned an object, not a list. Use get() for this endpoint."
                )
            yield from payload

            # requests lowercases header names, so this is case-insensitive.
            # Terminate on absence of `next` only -- `last` is often omitted.
            nxt = (resp.links.get("next") or {}).get("url") or ""
            if not nxt:
                break
            url = urljoin(getattr(resp, "url", None) or url, nxt)

    def get(self, path: str, **params: Any) -> dict:
        url = urljoin(self.settings.canvas_base_url + "/", path.lstrip("/"))
        payload = self._json(self._request("GET", url, params=params), url)
        if not isinstance(payload, dict):
            raise CanvasError(f"{url} returned a list, not an object. Use paginate() for this endpoint.")
        return payload

    # ------------------------------------------------------------ endpoints

    def active_courses(self, include_dropped: bool = False) -> list[dict]:
        """Courses in the current term, minus the ones archived as dropped.

        `include_dropped=True` returns the dropped ones too. Only roster_sync
        wants that: it is the stage that must SAY when Canvas still serves a
        course the archive hides, because an archive made by mistake would
        otherwise be invisible for good.

        `concluded` is kept in the include[] and still filtered on -- it costs
        nothing and is correct where terms have dates -- but it CANNOT be relied
        on here. At YU every term has null dates, so nothing is ever concluded.
        See current_term_id() for the correction and the ordering assumption
        that replaces it.
        """
        courses = list(
            self.paginate(
                "/api/v1/courses",
                enrollment_state="active",
                # `teachers` names the professors of each course. It rides along on a
                # request already being made, so it costs no extra call; Canvas
                # publishes no ADDRESS for them, which is why the dashboard has
                # to match these names against the syllabus text.
                **{"include[]": ["term", "concluded", "total_scores",
                                 "syllabus_body", "teachers"]},
            )
        )
        courses = [c for c in courses if not c.get("concluded")]
        courses = select_current_courses(courses, term_id=self.settings.canvas_term_id)
        if include_dropped:
            return courses
        # Lazy: extract.syllabus imports this module for its error types.
        from .extract.syllabus import EXTRACT_DIR
        from .roster import dropped_codes
        return without_dropped(courses, dropped_codes(EXTRACT_DIR))

    def all_enrolled_courses(self) -> list[dict]:
        """Every active-enrollment course across all terms, unfiltered.

        Kept separate so term selection stays a deliberate call and never a
        default that silently hides coursework.
        """
        return list(
            self.paginate(
                "/api/v1/courses",
                enrollment_state="active",
                # `teachers` as in current_courses(): the hosted connector
                # names the professors from this snapshot.
                **{"include[]": ["term", "concluded", "total_scores", "teachers"]},
            )
        )

    def course(self, course_id: str) -> dict:
        """Needed for `apply_assignment_group_weights` and `hide_final_grades`."""
        return self.get(f"/api/v1/courses/{course_id}")

    def course_settings(self, course_id: str) -> dict:
        """Authoritative hide_final_grades, grading_standard_enabled/_id."""
        return self.get(f"/api/v1/courses/{course_id}/settings")

    def my_enrollments(self) -> list[dict]:
        """All enrollments with their `grades` hash in ONE call.

        Note the shape difference: here grades live in a nested `grades` dict
        (current_score/final_score). On /courses with include[]=total_scores they
        are flattened as computed_current_score. Normalize before use.
        """
        return list(self.paginate("/api/v1/users/self/enrollments"))

    def assignments(self, course_id: str, bucket: str | None = None) -> list[dict]:
        """`due_at` is already override-resolved for the requesting user, so
        all_dates/overrides are unnecessary. bucket does server-side filtering
        (upcoming|overdue|undated|ungraded|unsubmitted|past|future).
        """
        params: dict[str, Any] = {"include[]": ["submission"]}
        if bucket:
            params["bucket"] = bucket
        return list(self.paginate(f"/api/v1/courses/{course_id}/assignments", **params))

    def my_submissions(self, course_id: str) -> list[dict]:
        """The caller's own submission for every assignment, graded or not,
        with the rubric and the comments. Omitting student_ids[] returns the
        calling user's, and a student may list only their own. No
        include[]=assignment: the name and dates come from assignments(),
        already fetched, without a second copy of every description.
        """
        return list(
            self.paginate(
                f"/api/v1/courses/{course_id}/students/submissions",
                **{"include[]": ["rubric_assessment", "submission_comments"]},
            )
        )

    def assignment_groups(self, course_id: str) -> list[dict]:
        """`group_weight` is a percentage 0-100. `rules` may be null, and its
        keys are OMITTED rather than zeroed when unset -- never assume presence.
        CRITICAL: group_weight is populated even when the course does not use
        weighting. Always check course.apply_assignment_group_weights first.
        """
        return list(
            self.paginate(
                f"/api/v1/courses/{course_id}/assignment_groups",
                **{"include[]": ["assignments"]},
            )
        )

    def planner_items(self, start_date: str, end_date: str) -> list[dict]:
        """Everything due across ALL courses in one paginated call.

        Replaces the N-courses x assignments fan-out for "what is due", which
        also removes most rate-limit exposure.
        """
        return list(
            self.paginate("/api/v1/planner/items", start_date=start_date, end_date=end_date)
        )

    def missing_submissions(self) -> list[dict]:
        """Server-computed past-due-with-no-submission. More reliable than
        deriving it from due dates and submission objects."""
        return list(
            self.paginate(
                "/api/v1/users/self/missing_submissions",
                **{"include[]": ["course"], "filter[]": ["current_grading_period"]},
            )
        )

    def files(self, course_id: str) -> list[dict]:
        """Frequently denied for student enrollments (401, not 403).
        Caller must catch CanvasPermissionError and fall back to modules().
        """
        return list(self.paginate(f"/api/v1/courses/{course_id}/files"))

    @staticmethod
    def _items_omitted(module: dict) -> bool:
        """Canvas omits `items` when a module is larger than one page
        (`count <= Api::MAX_PER_PAGE` in module_json), and a short inline
        list whose `items_count` is higher is the same hole. An inline list
        that matches the count is complete."""
        if not isinstance(module, dict):
            return False
        items = module.get("items") if "items" in module else None
        if not isinstance(items, list):
            return True
        count = module.get("items_count")
        if isinstance(count, bool) or not isinstance(count, (int, str)):
            return False
        try:
            return int(count) > len(items)
        except ValueError:
            return False

    def modules(self, course_id: str) -> list[dict]:
        """Modules with their items.

        `include[]=items` only suggests inline items. Canvas omits them, or
        returns fewer than `items_count`, for a large module. Those items are
        fetched here, with content_details, so a caller does not store a
        module that looks empty.
        """
        modules = list(
            self.paginate(
                f"/api/v1/courses/{course_id}/modules",
                **{"include[]": ["items", "content_details"]},
            )
        )
        for module in modules:
            if not self._items_omitted(module):
                continue
            module_id = module.get("id")
            if module_id is None:
                raise CanvasError(
                    f"Course {course_id} returned a module with no items and no id, "
                    "so its items cannot be fetched."
                )
            log.info("module %s omitted items (count %s); fetching them",
                     module_id, module.get("items_count"))
            module["items"] = self.module_items(course_id, str(module_id))
        return modules

    def module_items(self, course_id: str, module_id: str) -> list[dict]:
        """Every item in one module. content_details rides along so a File
        item can be judged without a further GET when the detail is enough."""
        return list(
            self.paginate(
                f"/api/v1/courses/{course_id}/modules/{module_id}/items",
                **{"include[]": "content_details"},
            )
        )

    def announcements(self, course_ids: list[str], start_date: str) -> list[dict]:
        """All-or-nothing: one course the token cannot read fails the WHOLE call.
        Default window is only the last 14 days, so start_date is required here.
        """
        return list(
            self.paginate(
                "/api/v1/announcements",
                start_date=start_date,
                **{"context_codes[]": [f"course_{cid}" for cid in course_ids]},
            )
        )


def self_user_id(base_url: str, token: str) -> str:
    """The Canvas user ID a token belongs to. No Settings, no licence: the
    token script prints this so the buyer can send it before a key exists."""
    resp = requests.get(
        canvas_base_url(base_url) + "/api/v1/users/self",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json+canvas-string-ids"},
        timeout=30,
    )
    resp.raise_for_status()
    return str(resp.json()["id"])


def _main() -> None:
    """Smoke test. `PYTHONPATH=src python -m studybuddy.canvas_client`"""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        client = CanvasClient()
    except ConfigError as exc:
        raise SystemExit(f"Config error: {exc}")

    courses = client.active_courses()
    if not courses:
        raise SystemExit("No active courses returned. Check the token and term.")

    print(f"{len(courses)} active courses\n")
    for c in courses:
        cid = c.get("id")
        detail = client.course(cid)
        weighted = detail.get("apply_assignment_group_weights")
        hidden = detail.get("hide_final_grades")
        print(f"{cid:>8}  {c.get('course_code', '?'):<16} {c.get('name')}")
        print(f"{'':>8}  weighted_groups={weighted}  hide_final_grades={hidden}")


if __name__ == "__main__":
    _main()
