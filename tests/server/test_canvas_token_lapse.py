"""A Canvas token running out (2026-11-22): YU refused every renewal from 2026-10-24 with a 400 that StudyBuddy threw away,
so three students' tokens lapsed and their nights failed for weeks with nobody told. The renewal now keeps Canvas's
reason, asks again under a lifetime cap Canvas names, and a token about to lapse or already refused is said to the
student's agent (whoami) and on the setup page, which takes a new one."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from studybuddy_server import token_health, tools
from tests.server.test_dashboard import _csrf, client  # noqa: F401
from tests.server.test_onboarding_in_claude import _fresh
from tests.server.test_onboarding_in_muse import TOKEN, _canvas
from tests.server.test_token_health import NOW, FakeCanvasTokens, _keys, _stored, _student

CAP = {"errors": {"expires_at": [{"attribute": "expires_at", "type": "invalid",
                                  "message": "Expiration date cannot be more than 60 days in the future"}]}}


class CappedCanvas(FakeCanvasTokens):
    """Canvas with a lifetime cap: a create past it is a 400 with `refusal` as the body."""

    def __init__(self, cap_days: int | None = 60, refusal=CAP):
        super().__init__("2026-09-12T00:00:00Z")
        self.cap, self.refusal = cap_days, refusal
        self.asked: list[str] = []

    def __call__(self, method, url, token, body):
        if method == "POST" and url.endswith("/users/self/tokens"):
            want = body["token"]["expires_at"]
            self.asked.append(want)
            if self.cap is None or datetime.fromisoformat(want) - NOW > timedelta(days=self.cap):
                self.calls.append((method, "users/self/tokens", token))
                return 400, self.refusal
        return super().__call__(method, url, token, body)


def test_a_cap_canvas_names_is_asked_again_just_under_it(owner_engine, app_engine):
    keys = _keys()
    sid = _student(owner_engine, app_engine, keys)
    http = CappedCanvas(60)
    st = token_health.check_and_renew(app_engine, keys, sid, http=http, now=NOW)
    assert st.renewed and st.expires_on == "2026-11-06", st      # NOW + 59 days
    assert len(http.asked) == 2 and http.asked[1].startswith("2026-11-06")
    token, exp = _stored(owner_engine, keys, sid)
    assert token == "1721~newtokenvalue" and str(exp) == "2026-11-06"


def test_a_refusal_studybuddy_does_not_recognise_is_kept_and_not_retried(owner_engine, app_engine):
    keys = _keys()
    sid = _student(owner_engine, app_engine, keys)
    http = CappedCanvas(None, refusal={"errors": [{"message": "Purpose is too long"}]})
    st = token_health.check_and_renew(app_engine, keys, sid, http=http, now=NOW)
    assert not st.renewed and len(http.asked) == 1
    assert st.note == "Canvas token check failed: token create returned 400: Purpose is too long"
    assert _stored(owner_engine, keys, sid)[0] == "1721~oldtokenvalue"


def test_a_cap_refused_again_is_reported_with_its_reason_after_one_retry(owner_engine, app_engine):
    keys = _keys()
    sid = _student(owner_engine, app_engine, keys)
    http = CappedCanvas(None)
    st = token_health.check_and_renew(app_engine, keys, sid, http=http, now=NOW)
    assert not st.renewed and len(http.asked) == 2
    assert "returned 400: Expiration date cannot be more than 60 days in the future" in st.note


def test_the_reason_never_carries_a_token_and_is_short():
    body = {"errors": [{"message": "bad 1721~abcdefABCDEF0123456789 " + "x" * 400}]}
    reason = token_health.refusal(body)
    assert "1721~" not in reason and len(reason) <= 160
    assert token_health.refusal(None) == "" and token_health.refusal("<html>") == ""
    assert token_health.refusal({"message": "Invalid access token."}) == "Invalid access token."


def _token(owner_engine, sid, expires_on=None):
    """Stored a month ago, so tonight's refusal is newer than it."""
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO student_secrets (student_id, canvas_token, canvas_user_id, canvas_expires_on, "
                       "canvas_token_at) VALUES (:s, :t, 4242, :e, now() - interval '30 days') ON CONFLICT (student_id) "
                       "DO UPDATE SET canvas_token = :t, canvas_expires_on = :e, canvas_token_at = now() - interval '30 days'"),
                  {"s": sid, "t": b"x", "e": expires_on})


def _night(owner_engine, sid, status, error=None, days_ago=0):
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO runs (student_id, kind, started_at, finished_at, status, failed_step, error) "
                       "VALUES (:s, 'nightly', now() - make_interval(days => :d), now() - make_interval(days => :d), "
                       ":st, :f, :e)"),
                  {"s": sid, "d": days_ago, "st": status, "f": "ingest" if error else None, "e": error})


def _bare(owner_engine):
    from tests.server.test_extension import _student as plain
    return plain(owner_engine)


def test_whoami_says_nothing_of_a_healthy_token(owner_engine, app_engine):
    sid = _bare(owner_engine)
    _token(owner_engine, sid, (datetime.now(timezone.utc) + timedelta(days=30)).date())
    _night(owner_engine, sid, "ok")
    assert "canvas_token" not in tools.whoami(app_engine, sid)


def test_whoami_tells_the_agent_a_token_runs_out_within_a_week(owner_engine, app_engine):
    sid = _bare(owner_engine)
    soon = (datetime.now(timezone.utc) + timedelta(days=3)).date()
    _token(owner_engine, sid, soon)
    got = tools.whoami(app_engine, sid)["canvas_token"]
    assert got["expires_on"] == soon.isoformat() and got["refused"] is False
    assert "/onboarding" in got["rule"] and "never" in got["rule"].lower()


def test_whoami_tells_the_agent_canvas_refused_the_token(owner_engine, app_engine):
    sid = _bare(owner_engine)
    _token(owner_engine, sid, (datetime.now(timezone.utc) + timedelta(days=50)).date())    # revoked, not expired
    _night(owner_engine, sid, "ok", days_ago=2)
    _night(owner_engine, sid, "failed", "CanvasAuthError: 401 -- token invalid, expired, or revoked.")
    assert tools.whoami(app_engine, sid)["canvas_token"]["refused"] is True
    _night(owner_engine, sid, "ok")                                    # a new token pasted, a good night after
    assert "canvas_token" not in tools.whoami(app_engine, sid)


def test_an_extension_student_has_no_token_to_warn_about(owner_engine, app_engine):
    sid = _bare(owner_engine)
    _night(owner_engine, sid, "failed", "CanvasAuthError: 401 -- token invalid, expired, or revoked.")
    assert "canvas_token" not in tools.whoami(app_engine, sid)


def test_a_refused_token_sends_the_student_to_the_extension(client, app_engine, owner_engine):
    """Decision 2026-11-27: no new token is asked for; the setup page asks for StudyBuddy for Canvas. The route still
    takes one (a token student's tests and the sandbox use it), unoffered."""
    sid = _fresh(client, app_engine)
    _canvas(client)
    page = client.get("/onboarding").text
    assert "Canvas connected." in page and "action='/onboarding/canvas'" not in page, "a healthy token: no form"
    _night(owner_engine, sid, "failed", "CanvasAuthError: 401 -- token invalid, expired, or revoked.")
    page = client.get("/onboarding").text
    assert "Canvas stopped accepting StudyBuddy's token" in page and "Chrome on your computer" in page
    assert "action='/onboarding/canvas'" not in page and "New Access Token" not in page
    r = client.post("/onboarding/canvas", data={"token": TOKEN, "university": "yu",
                                                "csrf": _csrf(client)})
    assert r.status_code == 200 and "Canvas connected." in r.text
    assert "Canvas stopped accepting" not in r.text, "the new token is newer than the refusal"
    assert "canvas_token" not in tools.whoami(app_engine, sid)


def test_a_fully_set_up_student_sees_the_ask_at_the_link_whoami_gives(client, app_engine, owner_engine):
    # Codex gate pass 1 P1: "You're set" came first, so the plain /onboarding link never showed the form.
    from tests.server.test_connector import _connect, _tool
    sid = _fresh(client, app_engine)
    _canvas(client)
    client.post("/onboarding/agent", data={"agent": "claude", "csrf": _csrf(client)})
    _, tok = _connect(client, "Claude")
    _tool(client, tok["access_token"], "whoami")
    assert "You're set" in client.get("/onboarding").text
    _night(owner_engine, sid, "failed", "CanvasAuthError: 401 -- token invalid, expired, or revoked.")
    page = client.get("/onboarding").text
    assert "Canvas stopped accepting StudyBuddy's token" in page and "Chrome on your computer" in page


def test_a_google_reconnect_does_not_hide_a_refused_canvas_token(owner_engine, app_engine):
    # Codex gate pass 1 P2: student_secrets.updated_at moves with Google; the refusal is judged against the Canvas
    # token's own stored time.
    sid = _bare(owner_engine)
    _token(owner_engine, sid, (datetime.now(timezone.utc) + timedelta(days=50)).date())
    _night(owner_engine, sid, "failed", "CanvasAuthError: 401 -- token invalid, expired, or revoked.")
    with owner_engine.begin() as c:
        c.execute(text("UPDATE student_secrets SET google_status = 'ok', updated_at = now() + interval '1 minute' "
                       "WHERE student_id = :s"), {"s": sid})
    assert tools.whoami(app_engine, sid)["canvas_token"]["refused"] is True


def test_a_night_that_renews_then_is_refused_still_counts(owner_engine, app_engine):
    # Codex gate pass 1 P2: a token swapped during a run that then fails is judged by when the run finished.
    sid = _bare(owner_engine)
    _token(owner_engine, sid, (datetime.now(timezone.utc) + timedelta(days=80)).date())
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO runs (student_id, kind, started_at, finished_at, status, failed_step, error) "
                       "VALUES (:s, 'nightly', now() - interval '10 minutes', now(), 'failed', 'ingest', "
                       "'CanvasAuthError: 401') "), {"s": sid})
        c.execute(text("UPDATE student_secrets SET canvas_token_at = now() - interval '5 minutes' "
                       "WHERE student_id = :s"), {"s": sid})
    assert tools.whoami(app_engine, sid)["canvas_token"]["refused"] is True


def test_a_token_stored_before_0188_lets_a_refusal_on_file_count(owner_engine, app_engine):
    # Codex gate pass 2 P2: no backfill from updated_at, which may be Google's time.
    sid = _bare(owner_engine)
    _token(owner_engine, sid, (datetime.now(timezone.utc) + timedelta(days=50)).date())
    _night(owner_engine, sid, "failed", "CanvasAuthError: 401 -- token invalid, expired, or revoked.", days_ago=40)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE student_secrets SET canvas_token_at = NULL WHERE student_id = :s"), {"s": sid})
    assert tools.whoami(app_engine, sid)["canvas_token"]["refused"] is True


def test_a_later_failure_that_is_not_canvas_refusing_keeps_the_warning(owner_engine, app_engine):
    # Codex gate pass 3 P2: only a good night or a new paste clears a refusal, not a timeout after it.
    sid = _bare(owner_engine)
    _token(owner_engine, sid, (datetime.now(timezone.utc) + timedelta(days=50)).date())
    _night(owner_engine, sid, "failed", "CanvasAuthError: 401 -- token invalid, expired, or revoked.", days_ago=1)
    _night(owner_engine, sid, "failed", "ReadTimeout: Canvas took too long")
    assert tools.whoami(app_engine, sid)["canvas_token"]["refused"] is True


def test_a_token_only_running_out_is_not_called_an_outage(owner_engine, app_engine):
    # Codex gate pass 3 P3: before the expiry StudyBuddy still reads Canvas; the rule says so.
    sid = _bare(owner_engine)
    _token(owner_engine, sid, (datetime.now(timezone.utc) + timedelta(days=3)).date())
    rule = tools.whoami(app_engine, sid)["canvas_token"]["rule"]
    assert "still reads" in rule and "When refused is true" in rule


def test_a_token_renewal_will_take_tonight_is_not_warned_about(owner_engine, app_engine):
    # Train 98 review P2: renewal fires inside 7 days, so the warning waits until it has had nights to try.
    from studybuddy.token_rotation import ROTATE_WITHIN_DAYS
    assert token_health.LAPSE_DAYS <= ROTATE_WITHIN_DAYS - 2, "the warning comes after renewal has had a night to try"
    sid = _bare(owner_engine)
    _token(owner_engine, sid, (datetime.now(timezone.utc) + timedelta(days=7)).date())
    assert "canvas_token" not in tools.whoami(app_engine, sid)


def test_a_new_token_for_another_canvas_account_is_refused(owner_engine, app_engine):
    # Train 98 review P2: the paste form must not re-bind StudyBuddy to someone else's Canvas.
    import pytest
    from studybuddy_server import canvas_link
    keys = _keys()
    sid = _student(owner_engine, app_engine, keys)                  # linked as Canvas user 4242
    with pytest.raises(canvas_link.LinkError, match="different Canvas account"):
        canvas_link.link_canvas(app_engine, keys, sid, "yu", "1721~othertokenvalue", prove=lambda o, t: "9999")
    assert _stored(owner_engine, keys, sid)[0] == "1721~oldtokenvalue"
    canvas_link.link_canvas(app_engine, keys, sid, "yu", "1721~newtokenvalue", prove=lambda o, t: "4242")
    assert _stored(owner_engine, keys, sid)[0] == "1721~newtokenvalue"


def test_the_wrong_account_refusal_reaches_the_page_in_its_own_words():
    # Train 98 review pass 2 P2: the mismatch read "Canvas did not accept that token".
    from studybuddy_server import app as app_mod, canvas_link
    code = app_mod.error_code(canvas_link.LinkError(canvas_link.OTHER_ACCOUNT))
    assert code == "other" and app_mod.ERRORS[code] == canvas_link.OTHER_ACCOUNT
