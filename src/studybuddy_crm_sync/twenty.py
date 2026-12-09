"""A thin Twenty REST client.

Only the four calls the sync needs: look a Person up by the `studybuddyUserId`
custom field, create one, update one, and (for ``--check-fields``) read the
object metadata. HTTP goes through an injectable `opener` so the tests drive
it with no network and no mocking library; the default opener is stdlib
`urllib`.

The bearer token is sent in the Authorization header and never placed in a
URL, a log line, or an exception: error messages are built from status and a
redacted body only.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import quote

from . import config

# opener(method, url, headers, body) -> (status, body_bytes)
Opener = Callable[[str, str, dict[str, str], bytes | None], tuple[int, bytes]]


def _urllib_opener(method: str, url: str, headers: dict[str, str],
                   body: bytes | None) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:  # localhost CRM, operator-run
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


class TwentyError(Exception):
    pass


@dataclass
class TwentyClient:
    base_url: str
    api_key: str
    opener: Opener = field(default=_urllib_opener)

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        url = self.base_url + path
        headers = {"Authorization": f"Bearer {self.api_key}", "Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        try:
            status, raw = self.opener(method, url, headers, data)
        except urllib.error.URLError as e:
            raise TwentyError(f"Twenty request to {path} failed: {config.redact(e.reason)}") from None
        if status >= 400:
            # The body may echo back the request; redact before it is raised.
            snippet = config.redact(raw.decode("utf-8", "replace"))[:500]
            raise TwentyError(f"Twenty {method} {path} -> HTTP {status}: {snippet}")
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except json.JSONDecodeError as e:
            raise TwentyError(f"Twenty {method} {path} returned invalid JSON: {e}") from None

    def find_person_by_studybuddy_id(self, studybuddy_id: str, field_name: str) -> dict | None:
        """The first Person whose `field_name` equals `studybuddy_id`, or None.

        Uses Twenty's documented filter syntax, `filter=field[eq]:value`.
        """
        path = f"/rest/people?filter={field_name}[eq]:{quote(studybuddy_id, safe='')}&limit=1"
        data = self._request("GET", path).get("data") or {}
        people = data.get("people") or []
        return people[0] if people else None

    def create_person(self, payload: dict) -> dict:
        return self._request("POST", "/rest/people", payload)

    def update_person(self, record_id: str, payload: dict) -> dict:
        return self._request("PATCH", f"/rest/people/{quote(record_id, safe='')}", payload)

    def metadata_objects(self) -> dict:
        return self._request("GET", "/rest/metadata/objects")
