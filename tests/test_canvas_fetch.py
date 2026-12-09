"""Canvas list fetches: omitted module items, pagination, and retries.

These are the requests the nightly ingest spends. A truncated page must not
look like the whole list, and a blip must not fail the call on the first try.
"""
import json
from pathlib import Path

import pytest
import requests

from studybuddy.canvas_client import (CanvasAuthError, CanvasClient, CanvasError, CanvasPermissionError,
                                 CanvasRequestError)
from studybuddy.config import Settings

BASE = "https://yu.instructure.com"


def _client() -> CanvasClient:
    settings = Settings(
        canvas_base_url=BASE,
        canvas_token="1~abc",
        db_path=Path("/nonexistent"),
        default_target_grade="A-",
        canvas_term_id=None,
        licence_canvas_id="4242",
    )
    return CanvasClient(settings, verify_identity=False)


class Resp:
    def __init__(self, payload, status=200, links=None, url=None, headers=None, text=None):
        self._payload = payload
        self.status_code = status
        self.ok = 200 <= status < 300
        self.links = links or {}
        self.url = url or f"{BASE}/api/v1/courses"
        self.headers = headers or {}
        if text is not None:
            self.text = text
        elif isinstance(payload, str):
            self.text = payload
        else:
            self.text = json.dumps(payload)

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def _http(monkeypatch, responses):
    client = _client()
    calls = []

    def request(method, url, timeout=30, **kwargs):
        calls.append((method, url, kwargs.get("params")))
        nxt = responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt

    monkeypatch.setattr(client.session, "request", request)
    monkeypatch.setattr("studybuddy.canvas_client.time.sleep", lambda *_a, **_k: None)
    return client, calls


def test_a_module_without_items_is_filled_from_module_items():
    client = _client()
    asked = {}

    def paginate(path, **params):
        asked["modules"] = (path, params)
        return iter([{"id": 50, "name": "Week 1", "items_count": 120}])

    def module_items(course_id, module_id):
        asked["items"] = (course_id, module_id)
        return [{"id": 7, "type": "File", "content_id": 9, "title": "notes.pdf",
                 "content_details": {"display_name": "notes.pdf", "locked_for_user": False}}]

    client.paginate = paginate
    client.module_items = module_items
    got = client.modules("80290")
    assert asked["items"] == ("80290", "50")
    assert got[0]["items"][0]["content_id"] == 9
    assert asked["modules"][1]["include[]"] == ["items", "content_details"]


def test_a_complete_inline_item_list_is_not_fetched_again():
    client = _client()

    def paginate(path, **params):
        return iter([{"id": 50, "items_count": 1, "items": [{"id": 1, "type": "Page"}]}])

    def module_items(course_id, module_id):
        raise AssertionError("items were fetched again")

    client.paginate = paginate
    client.module_items = module_items
    got = client.modules("80290")
    assert got[0]["items"] == [{"id": 1, "type": "Page"}]


def test_a_short_inline_list_is_replaced_from_module_items():
    """items_count higher than the inline list is the same omission as a
    missing items key: the short list is not the module."""
    client = _client()

    def paginate(path, **params):
        return iter([{"id": "50", "items_count": "4", "items": [{"id": 1}]}])

    def module_items(course_id, module_id):
        return [{"id": n} for n in range(4)]

    client.paginate = paginate
    client.module_items = module_items
    got = client.modules("80290")
    assert [item["id"] for item in got[0]["items"]] == [0, 1, 2, 3]


def test_module_items_are_requested_with_content_details():
    client = _client()
    seen = {}

    def paginate(path, **params):
        seen["path"] = path
        seen["params"] = params
        return iter([])

    client.paginate = paginate
    assert client.module_items("80290", "50") == []
    assert seen == {
        "path": "/api/v1/courses/80290/modules/50/items",
        "params": {"include[]": "content_details"},
    }


def test_a_failed_item_fetch_does_not_look_like_an_empty_module():
    client = _client()
    client.paginate = lambda path, **params: iter([{"id": 50, "items_count": 40}])

    def module_items(course_id, module_id):
        raise CanvasPermissionError("403")

    client.module_items = module_items
    with pytest.raises(CanvasPermissionError):
        client.modules("80290")


def test_a_module_with_no_id_and_no_items_cannot_be_completed():
    client = _client()
    client.paginate = lambda path, **params: iter([{"name": "Week 1", "items_count": 3}])
    with pytest.raises(CanvasError, match="no id"):
        client.modules("80290")


def test_pagination_follows_the_next_link_verbatim_and_stops():
    page = f"{BASE}/api/v1/courses/9/assignments"
    client = _client()
    responses = [
        Resp([{"id": "1"}], links={"next": {"url": f"{page}?page=2&per_page=10"}}, url=page),
        Resp([{"id": "2"}], url=f"{page}?page=2&per_page=10"),
    ]
    calls = []

    def request(method, url, timeout=30, **kwargs):
        calls.append((method, url, kwargs.get("params")))
        return responses.pop(0)

    client.session.request = request
    got = list(client.paginate("/api/v1/courses/9/assignments", **{"include[]": ["submission"]}))
    assert [row["id"] for row in got] == ["1", "2"]
    assert calls[0][2]["per_page"] == 100
    assert calls[0][2]["include[]"] == ["submission"]
    assert calls[1][1] == f"{page}?page=2&per_page=10"
    assert calls[1][2] is None


def test_a_relative_next_link_stays_on_this_canvas():
    client = _client()
    page = f"{BASE}/api/v1/courses/9/files?page=1"
    responses = [
        Resp([{"id": "1"}], links={"next": {"url": "/api/v1/courses/9/files?page=2"}}, url=page),
        Resp([{"id": "2"}]),
    ]
    calls = []

    def request(method, url, timeout=30, **kwargs):
        calls.append(url)
        return responses.pop(0)

    client.session.request = request
    assert [row["id"] for row in client.paginate("/api/v1/courses/9/files")] == ["1", "2"]
    assert calls[1] == f"{BASE}/api/v1/courses/9/files?page=2"


def test_a_next_link_off_this_canvas_is_refused_before_it_is_requested():
    client = _client()
    calls = []

    def request(method, url, timeout=30, **kwargs):
        calls.append(url)
        return Resp([{"id": "1"}], links={"next": {"url": "https://evil.example/steal"}},
                    url=f"{BASE}/api/v1/courses")

    client.session.request = request
    with pytest.raises(CanvasError, match="off origin"):
        list(client.paginate("/api/v1/courses"))
    assert calls == [f"{BASE}/api/v1/courses"]


def test_an_absolute_path_to_another_host_is_refused():
    client = _client()

    def request(*_a, **_k):
        raise AssertionError("requested")

    client.session.request = request
    with pytest.raises(CanvasError, match="off origin"):
        client.get("https://evil.example/api/v1/users/self")


def test_a_pagination_loop_is_an_error():
    client = _client()
    url = f"{BASE}/api/v1/courses/9/files"
    calls = []

    def request(method, requested, timeout=30, **kwargs):
        calls.append(requested)
        return Resp([{"id": "1"}], links={"next": {"url": url}}, url=url)

    client.session.request = request
    with pytest.raises(CanvasError, match="Pagination loop"):
        list(client.paginate("/api/v1/courses/9/files"))
    assert calls == [url]


def test_a_page_that_is_not_json_is_a_canvas_error():
    client = _client()
    client.session.request = lambda *a, **k: Resp(ValueError("Expecting value"), text="<html>login</html>")
    with pytest.raises(CanvasError, match="did not return JSON"):
        list(client.paginate("/api/v1/courses"))


def test_a_page_that_is_an_object_is_a_canvas_error():
    client = _client()
    client.session.request = lambda *a, **k: Resp({"errors": []})
    with pytest.raises(CanvasError, match="not a list"):
        list(client.paginate("/api/v1/courses"))


def test_a_get_that_returns_a_list_is_a_canvas_error():
    client = _client()
    client.session.request = lambda *a, **k: Resp([{"id": "1"}])
    with pytest.raises(CanvasError, match="not an object"):
        client.get("/api/v1/courses/9")


@pytest.mark.parametrize("status", [408, 500, 502, 503, 504])
def test_a_transient_status_is_retried(monkeypatch, status):
    page = Resp([{"id": "1"}])
    client, calls = _http(monkeypatch, [Resp("", status=status, text="nope"), page])
    assert list(client.paginate("/api/v1/courses/9/assignments")) == [{"id": "1"}]
    assert len(calls) == 2


def test_a_transient_status_gives_up_after_the_retry_budget(monkeypatch):
    client, calls = _http(monkeypatch, [Resp("", status=503, text="down") for _ in range(6)])
    with pytest.raises(CanvasError, match="503"):
        list(client.paginate("/api/v1/courses"))
    assert len(calls) == 5


def test_a_dropped_connection_is_retried(monkeypatch):
    client, calls = _http(monkeypatch, [
        requests.ConnectionError("reset"),
        Resp([{"id": "1"}]),
    ])
    assert list(client.paginate("/api/v1/courses")) == [{"id": "1"}]
    assert len(calls) == 2


def test_a_throttle_403_is_retried_and_a_bare_403_is_not(monkeypatch):
    client, calls = _http(monkeypatch, [
        Resp("", status=403, text="403 Forbidden (Rate Limit Exceeded)"),
        Resp([{"id": "1"}]),
    ])
    assert list(client.paginate("/api/v1/courses")) == [{"id": "1"}]
    assert len(calls) == 2

    bare, bare_calls = _http(monkeypatch, [Resp("", status=403, text='{"status":"unauthorized"}')])
    with pytest.raises(CanvasPermissionError):
        list(bare.paginate("/api/v1/courses"))
    assert len(bare_calls) == 1


def test_a_401_is_permission_or_a_dead_token_by_the_body(monkeypatch):
    denied, _ = _http(monkeypatch, [Resp("", status=401, text='{"status":"unauthorized"}')])
    with pytest.raises(CanvasPermissionError):
        denied.get("/api/v1/courses/9/files")

    dead, _ = _http(monkeypatch, [Resp("", status=401, text="Invalid access token.")])
    with pytest.raises(CanvasAuthError):
        dead.get("/api/v1/users/self")


def test_a_client_error_is_not_retried(monkeypatch):
    client, calls = _http(monkeypatch, [Resp("", status=400, text="bad")])
    with pytest.raises(CanvasRequestError):
        client.get("/api/v1/courses/9")
    assert len(calls) == 1


def test_my_submissions_asks_for_the_callers_own_with_rubric_and_comments():
    client = _client()
    asked = {}

    def paginate(path, **params):
        asked["call"] = (path, params)
        return iter([{"assignment_id": 1, "score": 8}])

    client.paginate = paginate
    assert client.my_submissions("80290") == [{"assignment_id": 1, "score": 8}]
    path, params = asked["call"]
    assert path == "/api/v1/courses/80290/students/submissions"
    assert params == {"include[]": ["rubric_assessment", "submission_comments"]}   # no student_ids[]: the caller's own
