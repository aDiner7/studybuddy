"""The follow gate (plan 00-inbox/2026-10-03-follow-gate-plan.md): access is
kept while the student's Instagram handle is in Ari's uploaded follower list;
a student not on it is warned with a date seven days on, revoked at an upload
after that date, and restored once they follow.

An upload acts on every account in the database, and the test database is
shared by the whole session, so each test here applies its lists inside one
transaction that is rolled back."""
from __future__ import annotations

import json
import uuid
from contextlib import contextmanager
from datetime import date

import pytest
from sqlalchemy import text

from studybuddy_server import follow, tools
from studybuddy_server.db import student_scope
from tests.server.test_billing import _student

DAY = date(2026, 10, 5)
STUDYBUDDY = "studybuddy.school"


def _export(*handles: str) -> bytes:
    return json.dumps([{"title": "", "media_list_data": [],
                        "string_list_data": [{"href": f"https://www.instagram.com/{h}", "value": h,
                                              "timestamp": 1759500000}]} for h in handles]).encode()


def _with_handle(owner_engine, handle: str | None, state: str = "active") -> uuid.UUID:
    sid = _student(owner_engine, f"f{uuid.uuid4().hex[:8]}@y.edu", state=state)
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO preferences (student_id, instagram) VALUES (:s, :h) "
                       "ON CONFLICT (student_id) DO UPDATE SET instagram = EXCLUDED.instagram"), {"s": sid, "h": handle})
    return sid


@contextmanager
def _rolled_back(billing_engine):
    """A billing-role connection whose writes are all undone afterwards."""
    with billing_engine.connect() as c:
        tx = c.begin()
        try:
            yield c
        finally:
            tx.rollback()


def _upload(c, handles: set[str], today: date, mine: set[uuid.UUID], exempt=()) -> dict[uuid.UUID, str]:
    imp = c.execute(text("SELECT follower_import(:h, :x)"), {"h": sorted(handles), "x": uuid.uuid4().hex}).scalar_one()
    t = follow.texts(STUDYBUDDY)
    args = {"i": imp, "d": today, "x": list(exempt), "w": t["warn"], "r": t["revoke"], "s": t["restore"]}
    c.execute(text("SELECT * FROM follow_apply(:i, :d, :x, true, :w, :r, :s)"), args)        # the preview first
    rows = c.execute(text("SELECT student_id, outcome FROM follow_apply(:i, :d, :x, false, :w, :r, :s)"), args).all()
    return {sid: o for sid, o in rows if sid in mine}


def _state(c, sid) -> str:
    return c.execute(text("SELECT state FROM admin_accounts(:s)"), {"s": sid}).one().state


# --- handles and the export ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw,want", [("@Ari.D", "ari.d"), (" ari_d ", "ari_d"), ("https://www.instagram.com/Ari.D/", "ari.d"),
                                      ("instagram.com/_u/ari", "ari"), ("", None), (None, None)])
def test_a_handle_is_stored_lowercase_without_the_at_or_the_url(raw, want):
    assert follow.clean(raw) == want


@pytest.mark.parametrize("raw", ["ari d", "a" * 31, "ari!", "<script>"])
def test_what_is_not_a_handle_is_refused(raw):
    with pytest.raises(ValueError):
        follow.clean(raw)


def test_the_export_gives_every_follower_by_value_or_by_link():
    newer = json.dumps({"relationships_followers": [
        {"string_list_data": [{"href": "https://www.instagram.com/_u/Late.Comer", "timestamp": 1}]}]}).encode()
    handles, newest = follow.parse_export(_export("one", "Two"))
    assert handles == {"one", "two"} and newest.year == 2025
    assert follow.parse_export(newer)[0] == {"late.comer"}


def _zip(files: dict[str, bytes]) -> bytes:
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


ZIP_DIR = "connections/followers_and_following/"


def test_the_zip_as_downloaded_gives_every_followers_file_and_not_the_following_list():
    data = _zip({ZIP_DIR + "followers_1.json": _export("one", "two"), ZIP_DIR + "followers_2.json": _export("three"),
                 ZIP_DIR + "following.json": _export("someone.else")})
    assert follow.parse_export(follow.followers_json(data))[0] == {"one", "two", "three"}
    plain = _export("one")
    assert follow.followers_json(plain) == plain                    # the JSON file alone still works


def test_a_zip_without_the_followers_file_is_refused():
    with pytest.raises(ValueError, match="no followers_1.json"):
        follow.followers_json(_zip({ZIP_DIR + "following.json": _export("x")}))


def test_a_followers_file_too_big_to_be_real_is_refused(monkeypatch):
    monkeypatch.setattr(follow, "ZIP_LIMIT", 100)
    with pytest.raises(ValueError, match="too big"):
        follow.followers_json(_zip({ZIP_DIR + "followers_1.json": _export(*[f"h{i}" for i in range(50)])}))


@pytest.mark.parametrize("data", [b"not json", b"[]", json.dumps({"a": 1}).encode(),
                                  # The following list has the same entries: it must never count as followers.
                                  json.dumps({"relationships_following": json.loads(_export("x"))}).encode()])
def test_a_file_with_no_followers_is_refused(data):
    with pytest.raises(ValueError):
        follow.parse_export(data)


# --- what an upload does ------------------------------------------------------------------------------

def test_a_follower_keeps_access_and_a_missing_one_is_warned_once_with_a_date(owner_engine, billing_engine):
    fan, missing, none = (_with_handle(owner_engine, "fan.one"), _with_handle(owner_engine, "gone.one"),
                          _with_handle(owner_engine, None))
    mine = {fan, missing, none}
    with _rolled_back(billing_engine) as c:
        assert _upload(c, {"fan.one"}, DAY, mine) == {missing: "warned", none: "warned"}
        # The next upload, before the date: nothing new, the date is not moved on.
        assert _upload(c, {"fan.one"}, date(2026, 10, 9), mine) == {}
        assert _upload(c, {"fan.one"}, date(2026, 10, 12), mine) == {}      # the deadline day itself still counts
        assert _state(c, missing) == "active"


def test_still_missing_after_the_date_is_revoked_and_following_restores(owner_engine, billing_engine):
    sid = _with_handle(owner_engine, "late.one")
    with _rolled_back(billing_engine) as c:
        assert _upload(c, {"x"}, DAY, {sid}) == {sid: "warned"}
        assert _upload(c, {"x"}, date(2026, 10, 13), {sid}) == {sid: "revoked"}
        assert _state(c, sid) == "unfollowed"
        assert _upload(c, {"x"}, date(2026, 10, 20), {sid}) == {}              # revoked once, not again
        assert _upload(c, {"x", "late.one"}, date(2026, 10, 21), {sid}) == {sid: "restored"}
        assert _state(c, sid) == "active"
        # Restored with a clean slate: missing again later is a fresh warning, not an instant revoke.
        assert _upload(c, {"x"}, date(2026, 11, 30), {sid}) == {sid: "warned"}


def test_following_before_the_date_clears_the_warning(owner_engine, billing_engine):
    sid = _with_handle(owner_engine, "quick.one")
    with _rolled_back(billing_engine) as c:
        _upload(c, {"x"}, DAY, {sid})
        assert _upload(c, {"x", "quick.one"}, date(2026, 10, 8), {sid}) == {sid: "cleared"}
        assert _upload(c, {"x", "quick.one"}, date(2026, 10, 30), {sid}) == {}
        assert _state(c, sid) == "active"


def test_the_warning_names_the_date_and_leaves_once_they_follow(owner_engine):
    """The billing role cannot read messages, so the owner applies the lists here, on one rolled-back transaction."""
    sid = _with_handle(owner_engine, "msg.one")
    with _rolled_back(owner_engine) as c:
        _upload(c, {"x"}, DAY, {sid})
        bodies = c.execute(text("SELECT body FROM messages WHERE student_id = :s"), {"s": sid}).scalars().all()
        assert len(bodies) == 1 and "Monday, October 12" in bodies[0] and f"@{STUDYBUDDY}" in bodies[0]
        _upload(c, {"x", "msg.one"}, date(2026, 10, 7), {sid})
        assert c.execute(text("SELECT count(*) FROM messages WHERE student_id = :s"), {"s": sid}).scalar() == 0


def test_the_admin_is_exempt_and_other_states_are_left_alone(owner_engine, billing_engine):
    me = _with_handle(owner_engine, None)
    with owner_engine.connect() as c:
        email = c.execute(text("SELECT email FROM students WHERE id = :s"), {"s": me}).scalar_one()
    expired, deleted = _with_handle(owner_engine, None, "expired"), _with_handle(owner_engine, None, "deleted")
    with _rolled_back(billing_engine) as c:
        assert _upload(c, {"x"}, DAY, {me, expired, deleted}, exempt=(email.lower(),)) == {}


def test_a_dry_run_changes_nothing(owner_engine, billing_engine):
    sid = _with_handle(owner_engine, "dry.one")
    with _rolled_back(billing_engine) as c:
        imp = c.execute(text("SELECT follower_import(:h, 'dry')"), {"h": ["x"]}).scalar_one()
        rows = c.execute(text("SELECT student_id, outcome FROM follow_apply(:i, :d, '{}', true, 'w', 'r', 's')"),
                         {"i": imp, "d": DAY}).all()
        assert (sid, "warned") in rows
        # Still pending, and nobody was warned: the real apply warns them now.
        assert {s: o for s, o in c.execute(text(
            "SELECT student_id, outcome FROM follow_apply(:i, :d, '{}', false, 'w', 'r', 's')"),
            {"i": imp, "d": DAY}).all()}[sid] == "warned"


def test_a_list_under_half_the_last_is_refused(billing_engine):
    with _rolled_back(billing_engine) as c:
        _upload(c, {f"h{i}" for i in range(10)}, DAY, set())
        with pytest.raises(Exception, match="too small: 4 followers against 10"):
            with c.begin_nested():
                c.execute(text("SELECT follower_import(:h, 'small')"), {"h": ["a", "b", "c", "d"]})
        assert c.execute(text("SELECT follower_import(:h, 'half')"), {"h": [f"h{i}" for i in range(5)]}).scalar_one()


def test_applying_does_only_what_the_preview_showed(owner_engine, billing_engine):
    """A student who signs up, or fixes their handle, between preview and confirm waits for the next upload."""
    fixer = _with_handle(owner_engine, "fixer.one")
    with _rolled_back(owner_engine) as c:
        _upload(c, {"x"}, DAY, {fixer})                                   # warned
        imp = c.execute(text("SELECT follower_import(:h, 'p2')"), {"h": ["x", "fixer.two"]}).scalar_one()
        c.execute(text("SELECT * FROM follow_apply(:i, :d, '{}', true, 'w', 'r', 's')"), {"i": imp, "d": date(2026, 10, 13)})
        # After the preview (which showed a revocation): a new sign-up, and the fixer corrects their handle.
        late = c.execute(text("INSERT INTO students (google_sub, email, state) VALUES (:g, 'late@y.edu', 'active') "
                              "RETURNING id"), {"g": uuid.uuid4().hex}).scalar_one()
        c.execute(text("UPDATE preferences SET instagram = 'fixer.two' WHERE student_id = :s"), {"s": fixer})
        done = dict(c.execute(text("SELECT student_id, outcome FROM follow_apply(:i, :d, '{}', false, 'w', 'r', 's')"),
                              {"i": imp, "d": date(2026, 10, 13)}).all())
        assert fixer not in done and late not in done
        assert c.execute(text("SELECT state FROM students WHERE id = :s"), {"s": fixer}).scalar() == "active"


def test_a_list_is_never_applied_without_a_preview(billing_engine):
    with _rolled_back(billing_engine) as c:
        imp = c.execute(text("SELECT follower_import(:h, 'np')"), {"h": ["x"]}).scalar_one()
        with pytest.raises(Exception, match="no preview"):
            with c.begin_nested():
                c.execute(text("SELECT * FROM follow_apply(:i, :d, '{}', false, 'w', 'r', 's')"), {"i": imp, "d": DAY})


def test_the_size_check_reads_the_list_applied_last_even_within_one_transaction(billing_engine):
    with _rolled_back(billing_engine) as c:
        _upload(c, {f"a{i}" for i in range(4)}, DAY, set())
        _upload(c, {f"b{i}" for i in range(10)}, DAY, set())
        assert c.execute(text("SELECT follower_last_count()")).scalar() == 10


def test_revoked_twice_leaves_one_notice_and_restore_takes_it_down(owner_engine):
    sid = _with_handle(owner_engine, "twice.one")
    count = lambda c: c.execute(text("SELECT count(*) FROM messages WHERE student_id = :s"), {"s": sid}).scalar()  # noqa: E731
    with _rolled_back(owner_engine) as c:
        _upload(c, {"x"}, DAY, {sid})
        _upload(c, {"x"}, date(2026, 10, 13), {sid})
        c.execute(text("SELECT set_config('studybuddy.follow_reopen', 'on', true)"))      # given time, as comp_student does
        c.execute(text("UPDATE students SET state = 'active' WHERE id = :s"), {"s": sid})
        c.execute(text("SELECT set_config('studybuddy.follow_reopen', '', true)"))
        assert _upload(c, {"x"}, date(2026, 10, 20), {sid}) == {sid: "revoked"}
        assert count(c) == 2                                   # the warning (expired, still stored) and one notice
        _upload(c, {"x", "twice.one"}, date(2026, 10, 27), {sid})
        assert c.execute(text("SELECT count(*) FROM messages WHERE student_id = :s AND body <> :t"),
                         {"s": sid, "t": follow.texts(STUDYBUDDY)["restore"]}).scalar() == 0


def test_a_renewal_does_not_reopen_a_revoked_account_but_give_time_does(owner_engine, billing_engine):
    from datetime import timedelta
    from studybuddy_server import billing
    sid = _with_handle(owner_engine, None, state="unfollowed")
    with billing_engine.begin() as c:            # a Stripe renewal, as the webhook records it
        assert c.execute(text("SELECT record_payment(:s, :x, 1500, 'renewal', CURRENT_DATE + 30, NULL)"),
                         {"s": sid, "x": f"in_{uuid.uuid4().hex}"}).scalar_one()
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT state FROM students WHERE id = :s"), {"s": sid}).scalar() == "unfollowed"
    billing.comp_student(billing_engine, sid, date.today() + timedelta(days=30))
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT state FROM students WHERE id = :s"), {"s": sid}).scalar() == "active"


def test_a_file_applied_before_is_refused(owner_engine, billing_engine):
    """Re-uploading an old export would revoke anyone who has followed since (review, 2026-10-03)."""
    with _rolled_back(billing_engine) as c:
        imp = c.execute(text("SELECT follower_import(:h, 'same-file')"), {"h": ["x"]}).scalar_one()
        c.execute(text("SELECT * FROM follow_apply(:i, :d, '{}', true, 'w', 'r', 's')"), {"i": imp, "d": DAY})
        c.execute(text("SELECT * FROM follow_apply(:i, :d, '{}', false, 'w', 'r', 's')"), {"i": imp, "d": DAY})
        with pytest.raises(Exception, match="already applied"):
            with c.begin_nested():
                c.execute(text("SELECT follower_import(:h, 'same-file')"), {"h": ["x"]})


def test_a_list_replaced_while_waiting_cannot_be_applied(billing_engine):
    """One pending list at a time: a preview's list that another upload replaced is refused, not applied.
    (Two uploads at once queue on one lock, so the second sees the first's size; not reproducible on one connection.)"""
    with _rolled_back(billing_engine) as c:
        first = c.execute(text("SELECT follower_import(:h, 'p')"), {"h": ["a", "b"]}).scalar_one()
        _upload(c, {f"h{i}" for i in range(10)}, DAY, set())
        with pytest.raises(Exception, match="no such pending import"):
            with c.begin_nested():
                c.execute(text("SELECT * FROM follow_apply(:i, :d, '{}', false, 'w', 'r', 's')"), {"i": first, "d": DAY})


def test_turning_the_gate_off_restores_everyone_and_takes_the_messages_down(owner_engine):
    sid = _with_handle(owner_engine, "rel.one")
    with _rolled_back(owner_engine) as c:
        _upload(c, {"x"}, DAY, {sid})
        _upload(c, {"x"}, date(2026, 10, 13), {sid})
        assert c.execute(text("SELECT follow_release()")).scalar() >= 1
        assert c.execute(text("SELECT state FROM students WHERE id = :s"), {"s": sid}).scalar() == "active"
        assert c.execute(text("SELECT count(*) FROM messages WHERE student_id = :s"), {"s": sid}).scalar() == 0
        assert c.execute(text("SELECT count(*) FROM follow_status")).scalar() == 0


def test_an_account_expired_meanwhile_is_not_made_unfollowed(owner_engine):
    """The update is conditional on the state the upload read (review, 2026-10-03)."""
    sid = _with_handle(owner_engine, "exp.one")
    with _rolled_back(owner_engine) as c:
        _upload(c, {"x"}, DAY, {sid})
        c.execute(text("UPDATE students SET state = 'expired' WHERE id = :s"), {"s": sid})
        assert _upload(c, {"x"}, date(2026, 10, 13), {sid}) == {}
        assert c.execute(text("SELECT state FROM students WHERE id = :s"), {"s": sid}).scalar() == "expired"


def test_the_downgrade_leaves_no_account_revoked_and_no_gate_message(owner_engine):
    import importlib
    mig = importlib.import_module("studybuddy_server.migrations.versions.0086_follow_gate")
    sid = _with_handle(owner_engine, "down.one")
    with _rolled_back(owner_engine) as c:
        _upload(c, {"x"}, DAY, {sid})
        _upload(c, {"x"}, date(2026, 10, 13), {sid})
        # What 0148's downgrade does first, in a real downgrade: its actions go before 0086's list comes back.
        c.execute(text("DELETE FROM admin_actions WHERE action IN ('careers_grant', 'careers_revoke', 'creator_on', "
                       "'creator_off')"))
        c.execute(text(mig.DOWN))
        assert c.execute(text("SELECT state FROM students WHERE id = :s"), {"s": sid}).scalar() == "active"
        assert c.execute(text("SELECT count(*) FROM messages WHERE student_id = :s"), {"s": sid}).scalar() == 0
        c.execute(text(mig.UP))                     # and up again, cleanly


# --- what the student and their agent see -------------------------------------------------------------

def test_whoami_tells_the_agent_whom_to_follow_and_by_when(owner_engine, app_engine, monkeypatch):
    sid = _with_handle(owner_engine, "who.one")
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO follow_status (student_id, deadline, warn_batch) VALUES (:s, :d, :b)"),
                  {"s": sid, "d": DAY, "b": uuid.uuid4()})
    monkeypatch.setattr(follow, "STUDYBUDDY", STUDYBUDDY)
    assert tools.whoami(app_engine, sid)["follow"] == {"studybuddy_instagram": STUDYBUDDY, "their_instagram": "who.one",
                                                       "deadline": "2026-10-05"}
    monkeypatch.setattr(follow, "STUDYBUDDY", "")
    assert "follow" not in tools.whoami(app_engine, sid)
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM follow_status WHERE student_id = :s"), {"s": sid})


def test_a_revoked_account_gets_no_night_and_no_agent(owner_engine, app_engine):
    """`unfollowed` is left out by every door that admits active and waitlist, as an expired account is."""
    from studybuddy_server import nightly
    with owner_engine.connect() as c:
        bodies = " ".join(c.execute(text(
            "SELECT pg_get_functiondef(p.oid) FROM pg_proc p WHERE p.proname IN "
            "('linked_students', 'connector_student', 'refresh_student')")).scalars())
    assert bodies.count("state IN ('waitlist', 'active')") == 3
    # Refresh admits an expired account too unless End access marked it (0179); its token reaches only the locked
    # friends answer.
    assert bodies.count("(st.state = 'expired' AND NOT st.access_ended)") == 1
    sid = _with_handle(owner_engine, "off.one", state="unfollowed")
    assert sid not in nightly.linked_students(app_engine)


def _handle(owner_engine, sid):
    with owner_engine.connect() as c:
        return c.execute(text("SELECT instagram FROM preferences WHERE student_id = :s"), {"s": sid}).scalar()


def test_the_handle_is_saved_from_settings_and_a_bad_one_saves_nothing(owner_engine, app_engine):
    from studybuddy_server import dashboard
    sid = _with_handle(owner_engine, None)
    dashboard.save_settings(app_engine, sid, {"instagram": "@New.Handle"})
    assert _handle(owner_engine, sid) == "new.handle"
    with pytest.raises(ValueError):
        dashboard.save_settings(app_engine, sid, {"instagram": "not a handle", "theme": "dark"})
    dashboard.save_settings(app_engine, sid, {"theme": "dark"})          # a form without the field keeps it
    assert _handle(owner_engine, sid) == "new.handle"


# --- the admin page -----------------------------------------------------------------------------------

def _admin(migrated_db, app_engine, billing_engine, monkeypatch):
    from dataclasses import replace
    from tests.server import test_admin
    real = test_admin._settings
    monkeypatch.setattr(test_admin, "_settings", lambda u: replace(real(u), instagram=STUDYBUDDY))
    email = f"admin{uuid.uuid4().hex[:6]}@y.edu"
    return test_admin._client(migrated_db, app_engine, billing_engine, email, admin_email=email)


def _csrf(page: str) -> str:
    import re
    return re.search(r"name=csrf value='?([^' >]+)", page).group(1)


def test_the_admin_checks_a_list_before_anything_changes_then_applies_it(migrated_db, app_engine, billing_engine,
                                                                         owner_engine, monkeypatch):
    cl = _admin(migrated_db, app_engine, billing_engine, monkeypatch)
    _with_handle(owner_engine, f"gone{uuid.uuid4().hex[:6]}")      # not on the list: the preview warns, so it asks
    with owner_engine.connect() as c:
        before = c.execute(text("SELECT count(*) FROM follow_status")).scalar()
    page = cl.get("/admin/followers")
    assert page.status_code == 200 and f"Followers of @{STUDYBUDDY}" in page.text
    r = cl.post("/admin/followers", data={"csrf": _csrf(page.text)},
                files={"file": ("followers_1.json", _export("fan.a", "fan.b"), "application/json")})
    assert r.status_code == 200 and "Apply this list of 2 followers?" in r.text
    with owner_engine.connect() as c:                      # held, not applied: no account was touched
        assert c.execute(text("SELECT count(*) FROM follow_status")).scalar() == before
    import re
    import_id = re.search(r"name=import_id value='([^']+)'", r.text).group(1)
    day = re.search(r"name=day value='([^']+)'", r.text).group(1)
    assert "most recent follow in this file is from October 3, 2025" in r.text
    # Applying for real would warn every account in the shared test database: the door is tested above, so here
    # the route's own work is checked, its call and its log line.
    seen = {}
    monkeypatch.setattr(follow, "apply", lambda db, i, d, x, h, dry: seen.update(i=str(i), d=d.isoformat(), dry=dry)
                        or [(uuid.uuid4(), "warned")])
    form = {"csrf": _csrf(page.text), "import_id": import_id, "day": day, "fresh": "yes"}
    unticked = cl.post("/admin/followers/apply", data={**form, "fresh": ""})
    assert unticked.status_code == 200 and "fresh download" in unticked.text and not seen
    stale = cl.post("/admin/followers/apply", data={**form, "day": "2026-01-01"})
    assert stale.status_code == 200 and "out of date" in stale.text and not seen
    done = cl.post("/admin/followers/apply", data=form)
    assert done.headers["location"] == "/admin/followers?did=followers"
    assert seen == {"i": import_id, "d": day, "dry": False}       # as of the preview's date, not the confirm's
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT detail FROM admin_actions WHERE action = 'followers' ORDER BY at DESC LIMIT 1")
                         ).scalar() == "1 warned"
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM follower_imports"))


def test_the_admin_page_refuses_a_file_that_is_not_the_export(migrated_db, app_engine, billing_engine, monkeypatch):
    cl = _admin(migrated_db, app_engine, billing_engine, monkeypatch)
    page = cl.get("/admin/followers")
    r = cl.post("/admin/followers", data={"csrf": _csrf(page.text)},
                files={"file": ("x.json", b"not json", "application/json")})
    assert r.status_code == 200 and "not a JSON file" in r.text


def test_a_list_that_takes_access_from_no_one_is_applied_without_asking(migrated_db, app_engine, billing_engine,
                                                                        owner_engine, monkeypatch):
    cl = _admin(migrated_db, app_engine, billing_engine, monkeypatch)
    page = cl.get("/admin/followers")
    seen, hashed = [], []
    monkeypatch.setattr(follow, "apply", lambda db, i, d, x, h, dry: seen.append(dry) or [(uuid.uuid4(), "restored")])
    real_stage = follow.stage
    monkeypatch.setattr(follow, "stage", lambda db, h, data: hashed.append(data) or real_stage(db, h, data))
    zipped = _zip({ZIP_DIR + "followers_1.json": _export("fan.c")})
    upload = {"file": ("instagram.zip", zipped, "application/zip")}
    unticked = cl.post("/admin/followers", data={"csrf": _csrf(page.text)}, files=upload, follow_redirects=False)
    # Not said to be fresh: an old export could restore someone who has since unfollowed (review, 2026-10-04)
    assert unticked.status_code == 200 and "Apply this list of 1 followers?" in unticked.text and seen == [True]
    seen.clear()
    r = cl.post("/admin/followers", data={"csrf": _csrf(page.text), "fresh": "yes"}, follow_redirects=False,
                files=upload)
    assert r.status_code == 303 and r.headers["location"] == "/admin/followers?did=followers"
    assert seen == [True, False]                                   # the preview, then the same list applied
    # The file's identity is the upload itself: a later download with the same followers is a new file, and
    # must stage, or no one could be revoked after their date (review, 2026-10-04)
    assert hashed[-1] == zipped
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT detail FROM admin_actions WHERE action = 'followers' ORDER BY at DESC LIMIT 1")
                         ).scalar() == "1 restored"
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM follower_imports"))


def test_a_list_replaced_before_it_is_applied_at_once_says_upload_again(migrated_db, app_engine, billing_engine,
                                                                        owner_engine, monkeypatch):
    cl = _admin(migrated_db, app_engine, billing_engine, monkeypatch)
    page = cl.get("/admin/followers")
    real = follow.apply

    def replaced(db, i, d, x, h, dry):
        if dry:
            return []
        follow.stage(db, {"other"}, b"another upload")             # a second upload lands in between
        return real(db, i, d, x, h, dry)
    monkeypatch.setattr(follow, "apply", replaced)
    r = cl.post("/admin/followers", data={"csrf": _csrf(page.text), "fresh": "yes"},
                files={"file": ("followers_1.json", _export("fan.d"), "application/json")})
    assert r.status_code == 200 and "upload it again" in r.text
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM follower_imports"))


def test_the_setup_and_settings_say_you_lose_access_without_the_follow(monkeypatch):
    """Ari, 2026-10-06: say plainly that not following loses access, where the handle is asked for."""
    from types import SimpleNamespace
    from studybuddy_server import dashboard, follow, onboarding
    monkeypatch.setattr(follow, "STUDYBUDDY", "coastapp")
    assert "you lose access" in onboarding._instagram(SimpleNamespace(instagram="", error=""))
    assert "you lose access" in dashboard._instagram_field("", "")
