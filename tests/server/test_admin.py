"""The admin dashboard, look only (decision 2026-09-30): every account with
its plan, its health and its counts, never the work itself."""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError

from studybuddy_server import admin, auth, billing
from studybuddy_server.app import Deps, create_app
from studybuddy_server.canvas_link import link_canvas
from studybuddy_server.db import shared_scope, student_scope
from tests.server.test_billing import LINK, _event, _settings, _student

MARKER = "zebra-quartz-marker"
# /admin's SQL, however many accounts: the gate (the session, the email), the accounts, what is owed.
# A count that only goes down (decision 2026-09-25): lower it here in the commit that lowers it.
# 6 (2026-10-06): +1, raised on purpose: the shared chapters' totals (share_totals), the line that
# decides whether the Share button stays (decision 2026-10-06).
# 7 (2026-10-22): +1, raised on purpose: the activation number (admin_activation), the share of the
# last 30 days' sign-ups with a first artifact within 24h (G2 activation).
ADMIN_LIST_QUERIES = 7
NOW = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)


def _client(migrated_db, app_engine, billing_engine, email, admin_email=""):
    settings = replace(_settings(migrated_db["app"]), admin_emails=(admin_email,) if admin_email else ())
    refuse = lambda *a, **k: (_ for _ in ()).throw(AssertionError("a test reached out"))     # noqa: E731
    deps = Deps(settings=settings, engine=app_engine, billing=billing_engine, **LINK,
                verify=lambda c, u: auth.GoogleIdentity(uuid.uuid4().hex, email, "x"),
                canvas_delete=refuse, google_revoke=refuse)
    cl = TestClient(create_app(deps), follow_redirects=False)
    cl.get("/auth/google")
    cl.get(f"/auth/google/callback?code=ok&state={cl.cookies.get('studybuddy_oauth_state')}")
    return cl


def _with_work(owner_engine, app_engine, email) -> uuid.UUID:
    """A student with a finished note whose text carries the marker, a card, and a failed night."""
    sid = _student(owner_engine, email, state="active")
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET expires_on = '2026-12-01' WHERE id = :s"), {"s": sid})
    # A real blob, through the real door: the rewrap test reads every secret in the cluster.
    link_canvas(app_engine, _settings("x").master_keys, sid, "yu", "1~abc",
                prove=lambda o, t: str(uuid.uuid4().int % 10 ** 12))
    from tests.server.test_dashboard import _past_setup
    _past_setup(app_engine, sid)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE student_secrets SET canvas_expires_on = CURRENT_DATE + 2 WHERE student_id = :s"), {"s": sid})
        item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status) "
                              f"VALUES (:s, 'notes', 'n', 'PHY: {MARKER} title', :b, 'done') RETURNING id"),
                         {"s": sid, "b": json.dumps({"rule": MARKER})}).scalar_one()
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                       "VALUES (:s, 'homework', 'h', 'PHY: set', '{}')"), {"s": sid})
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content) "
                       f"VALUES (:s, :i, 'notes', 1, 'x', 'The {MARKER} is the note.')"), {"s": sid, "i": item})
        c.execute(text("INSERT INTO cards (student_id, item_id, card_hash, question, answer) "
                       f"VALUES (:s, :i, 'k', 'What is {MARKER}?', '{MARKER}')"), {"s": sid, "i": item})
        c.execute(text("INSERT INTO runs (student_id, kind, finished_at, status, failed_step, error) "
                       f"VALUES (:s, 'nightly', now(), 'failed', 'ingest', 'CanvasError: {MARKER} leaked')"), {"s": sid})
        c.execute(text("INSERT INTO feedback (student_id, verdict, body, tab) VALUES (:s, 'off', 'the plan is late', 'now')"),
                  {"s": sid})
    return sid


def test_only_an_admin_opens_the_admin_pages(owner_engine, app_engine, billing_engine, migrated_db):
    sid = _student(owner_engine, f"a{uuid.uuid4().hex[:6]}@y.edu")
    paths = ["/admin", f"/admin/accounts/{sid}"]
    signed_out = TestClient(create_app(Deps(settings=_settings(migrated_db["app"]), engine=app_engine,
                                            billing=billing_engine, **LINK,
                                            verify=lambda c, u: auth.GoogleIdentity("x", "x@y.edu", "x"))),
                             follow_redirects=False)
    student = _client(migrated_db, app_engine, billing_engine, f"s{uuid.uuid4().hex[:6]}@y.edu",
                      admin_email="someone-else@y.edu")
    for path in paths:
        assert signed_out.get(path).status_code == 403, path
        assert student.get(path).status_code == 403, path
    # The doors are the billing role's: the web role cannot open them, whoever is signed in.
    for call in ("SELECT * FROM admin_accounts()", "SELECT * FROM admin_timeline(:a)"):
        with pytest.raises(DBAPIError, match="permission denied"):
            with student_scope(app_engine, sid) as c:
                c.execute(text(call), {"a": sid})


def test_the_nav_links_the_admin_pages_for_an_admin_only(owner_engine, app_engine, billing_engine, migrated_db):
    admin_email, email = f"admin{uuid.uuid4().hex[:6]}@y.edu", f"s{uuid.uuid4().hex[:6]}@y.edu"

    def dashboard_of(who: str) -> str:
        cl = _client(migrated_db, app_engine, billing_engine, who, admin_email=admin_email)
        with owner_engine.begin() as c:
            sid = c.execute(text("UPDATE students SET state = 'active' WHERE email = :e RETURNING id"), {"e": who}).scalar_one()
        link_canvas(app_engine, _settings("x").master_keys, sid, "yu", "1~abc",
                    prove=lambda o, t: str(uuid.uuid4().int % 10 ** 12))
        from tests.server.test_dashboard import _past_setup
        _past_setup(app_engine, sid)
        page = cl.get("/")
        assert page.status_code == 200, page.headers.get("location")
        return page.text
    # In the menu with Feedback and Settings: the rail's foot on a desktop, the three-line menu on a phone.
    menu = re.search(r"<div class=menu>(.*?)</div>", dashboard_of(admin_email), re.S).group(1)
    assert "<a class=pgbtn href='/admin'>" in menu and menu.endswith("<span>Admin</span></a>")
    assert "/admin" not in dashboard_of(email)


def test_the_admin_pages_wear_the_admins_theme_and_sign_out(owner_engine, app_engine, billing_engine, migrated_db):
    admin_email = f"admin{uuid.uuid4().hex[:6]}@y.edu"
    cl = _client(migrated_db, app_engine, billing_engine, admin_email, admin_email=admin_email)
    system = cl.get("/admin").text
    assert "<html lang=en>" in system and "action='/auth/signout'" in system
    with owner_engine.begin() as c:
        sid = c.execute(text("SELECT id FROM students WHERE email = :e"), {"e": admin_email}).scalar_one()
        c.execute(text("INSERT INTO preferences (student_id, theme, text_size) VALUES (:s, 'dark', 2) "
                       "ON CONFLICT (student_id) DO UPDATE SET theme = 'dark', text_size = 2"), {"s": sid})
    # Settings' Appearance, not the machine's: every admin page, as the dashboard reads it.
    for path in ("/admin", f"/admin/accounts/{sid}", "/admin/log", "/admin/referrals", "/admin/comp"):
        assert "<html lang=en data-theme=dark data-type=2>" in cl.get(path).text, path


def test_the_list_shows_every_account_and_never_the_work(owner_engine, app_engine, billing_engine, migrated_db):
    admin_email = f"admin{uuid.uuid4().hex[:6]}@y.edu"
    email = f"w{uuid.uuid4().hex[:6]}@y.edu"
    sid = _with_work(owner_engine, app_engine, email)
    other = f"o{uuid.uuid4().hex[:6]}@y.edu"
    _student(owner_engine, other)
    cl = _client(migrated_db, app_engine, billing_engine, admin_email, admin_email=admin_email)
    page = cl.get("/admin")
    assert page.status_code == 200 and email in page.text and other in page.text
    assert f"<a href='/admin/accounts/{sid}'>{email}</a>" in page.text
    row = page.text.split("<h2>Accounts</h2>")[1].split(f"/admin/accounts/{sid}'>")[1].split("</tr>")[0]
    assert "1 notes" in row and "1 cards" in row and "1 waiting" in row and "failed" in row
    # Search is the server's: ?q= keeps the matching emails.
    found = cl.get(f"/admin?q={email[:5]}").text
    assert email in found and other not in found
    account = cl.get(f"/admin/accounts/{sid}")
    assert account.status_code == 200 and email in account.text
    assert "the plan is late" in account.text, "what the student sent through the form is the operator's to read"
    assert "failed at ingest (CanvasError)" in account.text
    # An error with no class before a colon is all message: none of it shows.
    with owner_engine.begin() as c:
        c.execute(text(f"UPDATE runs SET error = '{MARKER} with no class' WHERE student_id = :s"), {"s": sid})
    bare = cl.get(f"/admin/accounts/{sid}").text
    assert "failed at ingest</td>" in bare
    for html in (page.text, found, account.text, bare, cl.get("/admin").text):
        assert MARKER not in html, "no title, brief, note, card or error text reaches an admin page"
    assert cl.get(f"/admin/accounts/{uuid.uuid4()}").status_code == 404
    assert cl.get("/admin/accounts/not-a-uuid").status_code in (404, 422)


def test_needs_attention_names_the_account_and_why(owner_engine, app_engine, billing_engine, migrated_db):
    admin_email = f"admin{uuid.uuid4().hex[:6]}@y.edu"
    email = f"t{uuid.uuid4().hex[:6]}@y.edu"
    sid = _with_work(owner_engine, app_engine, email)
    cl = _client(migrated_db, app_engine, billing_engine, admin_email, admin_email=admin_email)
    block = cl.get("/admin").text.split("<h2>Needs attention</h2>")[1].split("<h2>")[0]
    line = block.split(f"/admin/accounts/{sid}'>")[1].split("</li>")[0]
    assert "last night&#x27;s run failed at ingest" in line and "1 item waiting, no agent connected" in line


def test_the_list_counts_work_an_active_agent_leaves(owner_engine, app_engine, billing_engine, migrated_db):
    email = f"l{uuid.uuid4().hex[:6]}@y.edu"
    sid = _with_work(owner_engine, app_engine, email)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE work_items SET created_at = now() - interval '4 days' WHERE student_id = :s AND kind = 'homework'"),
                  {"s": sid})
        # Under a live claim it is being written; a claim six hours dead is a run that died.
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status, claimed_until, created_at) "
                       "VALUES (:s, 'notes', 'live', 'x', '{}', 'claimed', now() + interval '1 hour', now() - interval '4 days'), "
                       "(:s, 'notes', 'dead', 'x', '{}', 'claimed', now() - interval '7 hours', now() - interval '1 day'), "
                       "(:s, 'notes', 'new', 'x', '{}', 'queued', NULL, now())"), {"s": sid})
        # Careers items wait unoffered while Careers is off, as the alert counts them.
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, created_at) "
                       "VALUES (:s, 'job_fit', 'j', 'x', '{}', now() - interval '5 days')"), {"s": sid})
    [r] = admin.accounts(billing_engine, sid)
    assert (r["stalled"], r["abandoned"], r["left_kinds"]) == (1, 1, "homework, notes")
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO preferences (student_id, careers_on) VALUES (:s, true) "
                       "ON CONFLICT (student_id) DO UPDATE SET careers_on = true"), {"s": sid})
    [r] = admin.accounts(billing_engine, sid)
    assert (r["stalled"], r["left_kinds"]) == (2, "homework, job_fit, notes"), "with Careers on, its items are offered"


def test_what_counts_as_trouble():
    base = dict(id=uuid.uuid4(), email="s@y.edu", state="active", expires_on=date(2026, 12, 1), created_at=NOW - timedelta(days=9),
                canvas_linked=True, canvas_expires_on=date(2026, 12, 1), google_status="ok", plan="first_month", paid_n=1,
                run_status="ok", run_step=None, run_error="", run_finished_at=NOW - timedelta(hours=8), agents=1,
                agent_used=NOW - timedelta(hours=7), waiting=0, milestones=[])
    assert admin.trouble(base, NOW) == []
    assert admin.trouble({**base, "canvas_expires_on": date(2026, 10, 3)}, NOW) == ["Canvas token expires in 3 days"]
    assert admin.trouble({**base, "canvas_expires_on": date(2026, 9, 29)}, NOW) == ["Canvas token expired"]
    assert admin.trouble({**base, "google_status": "broken"}, NOW) == ["Google connection broken"]
    assert admin.trouble({**base, "run_status": "partial", "run_step": "extract", "run_error": "Timeout"}, NOW) == [
        "last night's run partial at extract (Timeout)"]
    assert admin.trouble({**base, "run_finished_at": NOW - timedelta(hours=40)}, NOW) == ["no nightly run for 40h"]
    assert admin.trouble({**base, "waiting": 2, "agent_used": NOW - timedelta(hours=50)}, NOW) == [
        "2 items waiting, agent silent for 50h"]
    assert admin.trouble({**base, "plan": "trial", "paid_n": 0, "expires_on": date(2026, 10, 2)}, NOW) == ["trial ends in 2 days"]
    # An ended or unlinked account is not the night's problem.
    assert admin.trouble({**base, "state": "expired", "run_status": "failed"}, NOW) == []
    assert admin.trouble({**base, "canvas_linked": False, "run_status": None, "run_finished_at": None}, NOW) == []
    # Linked for two days and the night has never run; an account made this morning is not late yet.
    never = {**base, "run_status": None, "run_finished_at": None}
    assert admin.trouble(never, NOW) == ["no nightly run yet"]
    assert admin.trouble({**never, "created_at": NOW - timedelta(hours=5)}, NOW) == []


def test_an_agent_that_calls_and_leaves_work_is_trouble():
    # Any connector call stamps last_used, so a chat opening or the dashboard drawing kept an
    # account green while its queue sat (2026-10-11). The 07:00 alert's rule, on the account.
    base = dict(id=uuid.uuid4(), email="s@y.edu", state="active", expires_on=date(2026, 12, 1), created_at=NOW - timedelta(days=9),
                canvas_linked=True, canvas_expires_on=date(2026, 12, 1), google_status="ok", plan="first_month", paid_n=1,
                run_status="ok", run_step=None, run_error="", run_finished_at=NOW - timedelta(hours=8), agents=1,
                agent_used=NOW - timedelta(hours=2), waiting=4, stalled=0, abandoned=0, left_kinds=None, milestones=[])
    assert admin.trouble(base, NOW) == [], "work staged last night is the next run's, not a miss"
    assert admin.trouble({**base, "stalled": 3, "left_kinds": "notes"}, NOW) == [
        "agent active but leaves work (notes): 3 waiting over 3 days"]
    assert admin.trouble({**base, "stalled": 1, "abandoned": 2, "left_kinds": "homework, notes"}, NOW) == [
        "agent active but leaves work (homework, notes): 1 waiting over 3 days, 2 claimed and abandoned"]
    assert admin.trouble({**base, "abandoned": 2, "left_kinds": "notes"}, NOW) == [
        "agent active but leaves work (notes): 2 claimed and abandoned"]
    # A silent agent keeps its own line; the two are not both said.
    assert admin.trouble({**base, "stalled": 3, "agent_used": NOW - timedelta(hours=50)}, NOW) == [
        "4 items waiting, agent silent for 50h"]


def test_revenue_counts_who_pays_and_the_funnel_counts_each_step():
    def row(**kw):
        return {"state": "active", "plan": "first_month", "paid_n": 1, "paid_cents": 1500, "canvas_linked": True, "agents": 1,
                "run_status": "ok", "milestones": [], "expires_on": date.today() + timedelta(days=20), **kw}
    rows = [row(), row(plan="renewal", paid_n=3, paid_cents=4500), row(plan="comp", paid_n=0, paid_cents=0),
            row(plan="trial", paid_n=0, paid_cents=0, agents=0, run_status=None),
            row(state="expired", plan="trial", paid_n=0, paid_cents=0, canvas_linked=False, agents=0, run_status=None)]
    money = admin.revenue(rows)
    assert (money["paying"], money["mrr"], money["collected"]) == (2, 998, 6000)
    # A founder whose old subscription renewed once and then stopped stays active, but is not recurring (Codex).
    lapsed = row(plan="renewal", expires_on=date.today() - timedelta(days=1))
    assert admin.revenue(rows + [lapsed])["mrr"] == 998
    assert (money["trial"], money["comped"], money["ended"]) == (1, 1, 1)
    assert admin.funnel(rows) == [("Signed up", 5), ("Canvas linked", 4), ("Agent connected", 3), ("First run", 3), ("Paid", 2)]


def test_the_list_costs_the_same_queries_however_many_accounts(owner_engine, app_engine, billing_engine, migrated_db):
    admin_email = f"admin{uuid.uuid4().hex[:6]}@y.edu"
    cl = _client(migrated_db, app_engine, billing_engine, admin_email, admin_email=admin_email)

    def count() -> int:
        seen: list[str] = []
        note = lambda *a: seen.append(a[2])     # noqa: E731
        for eng in (app_engine, billing_engine):
            event.listen(eng, "before_cursor_execute", note)
        try:
            assert cl.get("/admin").status_code == 200
        finally:
            for eng in (app_engine, billing_engine):
                event.remove(eng, "before_cursor_execute", note)
        return len(seen)
    before = count()
    for _ in range(3):
        _with_work(owner_engine, app_engine, f"n{uuid.uuid4().hex[:6]}@y.edu")
    assert count() == before == ADMIN_LIST_QUERIES, f"the list ran {before} queries: pin ADMIN_LIST_QUERIES to it"


def test_the_admin_migration_goes_down_and_back_up(pg_cluster):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine
    from studybuddy_server import db
    sock = pg_cluster["sock"]
    name = "studybuddy_" + uuid.uuid4().hex[:8]
    with create_engine(f"postgresql+psycopg://postgres@/postgres?host={sock}", isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}" OWNER studybuddy_owner'))
    url = f"postgresql+psycopg://studybuddy_owner@/{name}?host={sock}"
    db.migrate(url, app_password="app-pw", billing_password="billing-pw")
    cfg = Config()
    cfg.set_main_option("script_location", str(db.MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", url)
    owner = create_engine(url)
    has = "SELECT count(*) FROM pg_proc WHERE proname IN ('admin_accounts', 'admin_timeline')"
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 2
        assert c.execute(text("SELECT has_function_privilege('studybuddy_billing', 'admin_accounts(uuid)', 'EXECUTE')")).scalar()
        assert not c.execute(text("SELECT has_function_privilege('studybuddy_app', 'admin_accounts(uuid)', 'EXECUTE')")).scalar()
    command.downgrade(cfg, "0058")
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 0
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 2
    owner.dispose()


def test_a_payment_shows_on_the_account_and_in_the_plan(owner_engine, app_engine, billing_engine, migrated_db):
    admin_email = f"admin{uuid.uuid4().hex[:6]}@y.edu"
    email = f"p{uuid.uuid4().hex[:6]}@y.edu"
    sid = _student(owner_engine, email)
    billing.handle_event(billing_engine, _event(email, code=sid.hex), "plink_first")
    with shared_scope(billing_engine) as c:
        row = dict(c.execute(text("SELECT * FROM admin_accounts(:s)"), {"s": sid}).mappings().one())
    assert (row["plan"], row["paid_n"], row["paid_cents"], row["state"]) == ("first_month", 1, 1500, "active")
    cl = _client(migrated_db, app_engine, billing_engine, admin_email, admin_email=admin_email)
    account = cl.get(f"/admin/accounts/{sid}").text
    assert "paying" in account and "first_month $15" in account


# ---------------------------------------------------------------- slice 2: the dashboard acts

def _csrf(cl) -> str:
    return auth.csrf_token("csrf-secret", cl.cookies.get(auth.COOKIE))


def _log(billing_engine, sid) -> list[tuple[str, str]]:
    with shared_scope(billing_engine) as c:
        return [(r.action, r.detail) for r in c.execute(text("SELECT * FROM admin_action_log(:s)"), {"s": sid})]


def _row(billing_engine, sid) -> dict:
    with shared_scope(billing_engine) as c:
        return dict(c.execute(text("SELECT * FROM admin_accounts(:s)"), {"s": sid}).mappings().one())


def _admin(migrated_db, app_engine, billing_engine):
    email = f"admin{uuid.uuid4().hex[:6]}@y.edu"
    return _client(migrated_db, app_engine, billing_engine, email, admin_email=email), email


def _act(cl, sid, action, confirm=True, **fields):
    data = {"csrf": _csrf(cl), "action": action, **fields, **({"confirm": "yes"} if confirm else {})}
    return cl.post(f"/admin/accounts/{sid}/act", data=data)


def test_only_an_admin_acts_and_only_with_the_form_token(owner_engine, app_engine, billing_engine, migrated_db):
    sid = _student(owner_engine, f"a{uuid.uuid4().hex[:6]}@y.edu", state="active")
    student = _client(migrated_db, app_engine, billing_engine, f"s{uuid.uuid4().hex[:6]}@y.edu", admin_email="other@y.edu")
    assert _act(student, sid, "end").status_code == 403
    assert student.post("/admin/broadcast", data={"csrf": _csrf(student), "body": "hi", "confirm": "yes"}).status_code == 403
    assert student.get("/admin/log").status_code == 403
    cl, _ = _admin(migrated_db, app_engine, billing_engine)
    assert cl.post(f"/admin/accounts/{sid}/act", data={"action": "end", "confirm": "yes"}).status_code == 403   # no token
    assert cl.get(f"/admin/accounts/{sid}/act").status_code == 405, "a link never acts"
    assert _row(billing_engine, sid)["state"] == "active" and _log(billing_engine, sid) == []
    for call in ("SELECT admin_end_access(:a)", "SELECT admin_extend_trial(:a, '2099-01-01')", "SELECT admin_message(:a, 'x')",
                 "SELECT admin_log('x', 'end', :a, '')", "SELECT * FROM admin_action_log()", "SELECT * FROM admin_actions"):
        with pytest.raises(DBAPIError, match="permission denied"):
            with student_scope(app_engine, sid) as c:
                c.execute(text(call), {"a": sid})


def test_nothing_happens_until_it_is_confirmed(owner_engine, app_engine, billing_engine, migrated_db):
    email = f"e{uuid.uuid4().hex[:6]}@y.edu"
    sid = _student(owner_engine, email, state="active")
    cl, _ = _admin(migrated_db, app_engine, billing_engine)
    page = _act(cl, sid, "end", confirm=False)
    assert page.status_code == 200 and "End access for" in page.text and email in page.text
    assert "name=confirm value=yes" in page.text
    assert _row(billing_engine, sid)["state"] == "active" and _log(billing_engine, sid) == []
    assert _act(cl, sid, "nonsense").status_code == 400


def test_ending_access_is_read_only_now_and_warns_about_a_subscriber(owner_engine, app_engine, billing_engine, migrated_db):
    email = f"p{uuid.uuid4().hex[:6]}@y.edu"
    sid = _student(owner_engine, email)
    billing.handle_event(billing_engine, _event(email, code=sid.hex), "plink_first")
    cl, admin_email = _admin(migrated_db, app_engine, billing_engine)
    assert "cancel their subscription in Stripe" in _act(cl, sid, "end", confirm=False).text
    done = _act(cl, sid, "end")
    assert done.status_code == 303 and done.headers["location"] == f"/admin/accounts/{sid}?did=end"
    row = _row(billing_engine, sid)
    assert row["state"] == "expired" and row["expires_on"] == date.today()
    assert _log(billing_engine, sid) == [("end", "")]
    page = cl.get(done.headers["location"]).text
    assert "Access ended." in page and admin_email in page.split("<h2>Admin actions</h2>")[1]
    # Ended here, Stripe may still be charging: the delete page says so too.
    assert "cancel their subscription in Stripe first" in _act(cl, sid, "delete", confirm=False).text
    # A second press finds nothing to end and logs nothing.
    assert _act(cl, sid, "end").headers["location"].endswith("?did=nothing") and len(_log(billing_engine, sid)) == 1


def test_giving_time_moves_the_end_date(owner_engine, app_engine, billing_engine, migrated_db):
    sid = _student(owner_engine, f"c{uuid.uuid4().hex[:6]}@y.edu")
    cl, _ = _admin(migrated_db, app_engine, billing_engine)
    until = date.today() + timedelta(days=45)
    assert _act(cl, sid, "comp", until=until.isoformat()).headers["location"].endswith("?did=comp")
    row = _row(billing_engine, sid)
    assert (row["state"], row["expires_on"], row["plan"]) == ("active", until, "comp")
    assert _log(billing_engine, sid) == [("comp", f"until {until.isoformat()}")]
    assert _act(cl, sid, "comp", until="yesterday").status_code == 400
    assert _act(cl, sid, "comp", until=(date.today() - timedelta(days=1)).isoformat()).status_code == 400


def test_giving_time_reads_the_campus_date_not_the_server_clock(owner_engine, app_engine, billing_engine, migrated_db,
                                                                monkeypatch):
    """Codex gate pass 1 (2026-12-01): the form's "in the future" is the campus's, as the page that shows it."""
    from studybuddy_server import campus
    sid = _student(owner_engine, f"c{uuid.uuid4().hex[:6]}@y.edu")
    cl, _ = _admin(migrated_db, app_engine, billing_engine)
    monkeypatch.setattr(campus, "default_today", lambda: date(2099, 12, 31))
    assert _act(cl, sid, "comp", until="2099-12-31").status_code == 400
    assert _row(billing_engine, sid)["state"] != "active"


def test_a_trial_is_extended_as_a_trial_and_nothing_else_is(owner_engine, app_engine, billing_engine, migrated_db):
    from tests.server.test_billing import _signed_in
    _, sid = _signed_in(migrated_db, app_engine, billing_engine, f"t{uuid.uuid4().hex[:6]}@y.edu", agent=True)   # opens the no-card trial
    cl, _ = _admin(migrated_db, app_engine, billing_engine)
    until = date.today() + timedelta(days=20)
    assert _act(cl, sid, "trial", until=until.isoformat()).headers["location"].endswith("?did=trial")
    row = _row(billing_engine, sid)
    assert (row["plan"], row["expires_on"], row["state"]) == ("trial", until, "active")
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT expires_on FROM payments WHERE student_id = :s AND product = 'trial'"),
                         {"s": sid}).scalar_one() == until
    # An account that has paid is not a trial: refused, unchanged, unlogged.
    paid_email = f"p{uuid.uuid4().hex[:6]}@y.edu"
    paid = _student(owner_engine, paid_email)
    billing.handle_event(billing_engine, _event(paid_email, code=paid.hex), "plink_first")
    before = _row(billing_engine, paid)["expires_on"]
    assert _act(cl, paid, "trial", until=until.isoformat()).headers["location"].endswith("?did=nothing")
    assert _row(billing_engine, paid)["expires_on"] == before and _log(billing_engine, paid) == []


def test_signing_out_everywhere_ends_the_browser_and_the_agents(owner_engine, app_engine, billing_engine, migrated_db):
    from tests.server.test_billing import _signed_in
    student, sid = _signed_in(migrated_db, app_engine, billing_engine, f"o{uuid.uuid4().hex[:6]}@y.edu")
    assert auth.resolve(app_engine, student.cookies.get(auth.COOKIE)) == sid
    with owner_engine.connect() as c:
        generation = c.execute(text("SELECT auth_generation FROM students WHERE id = :s"), {"s": sid}).scalar_one()
    cl, _ = _admin(migrated_db, app_engine, billing_engine)
    assert _act(cl, sid, "signout").headers["location"].endswith("?did=signout")
    assert auth.resolve(app_engine, student.cookies.get(auth.COOKIE)) is None
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT auth_generation FROM students WHERE id = :s"), {"s": sid}).scalar_one() == generation + 1
    assert [a for a, _ in _log(billing_engine, sid)] == ["signout"]


def test_delete_needs_the_email_typed_and_leaves_only_a_number(owner_engine, app_engine, billing_engine, migrated_db):
    email = f"d{uuid.uuid4().hex[:6]}@y.edu"
    sid = _with_work(owner_engine, app_engine, email)
    cl, _ = _admin(migrated_db, app_engine, billing_engine)
    ask = _act(cl, sid, "delete", confirm=False)
    assert "cannot be undone" in ask.text and "name=email" in ask.text
    for wrong in ("", "someone@else.edu", email.upper() + "x"):
        assert _act(cl, sid, "delete", email=wrong).status_code == 400
    assert _row(billing_engine, sid)["email"] == email and _log(billing_engine, sid) == []
    gone = _act(cl, sid, "delete", email=email)
    assert gone.status_code == 303 and gone.headers["location"] == "/admin/log?did=delete"
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM students WHERE id = :s"), {"s": sid}).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM submissions WHERE student_id = :s"), {"s": sid}).scalar_one() == 0
        kept = c.execute(text("SELECT action, target, detail, admin_email FROM admin_actions WHERE target = :s"), {"s": sid}).all()
    assert [k.action for k in kept] == ["delete"] and email not in " ".join(str(v) for k in kept for v in k)
    log_page = cl.get(gone.headers["location"]).text
    assert f"account {str(sid)[:8]} (deleted)" in log_page and email not in log_page
    assert cl.get(f"/admin/accounts/{sid}").status_code == 404


def test_a_message_reaches_one_inbox_and_a_broadcast_says_how_many(owner_engine, app_engine, billing_engine, migrated_db):
    from tests.server.test_billing import _link, _signed_in
    student, sid = _signed_in(migrated_db, app_engine, billing_engine, f"m{uuid.uuid4().hex[:6]}@y.edu")
    _link(student, app_engine)
    cl, _ = _admin(migrated_db, app_engine, billing_engine)
    said = f"Your syllabus is in, {uuid.uuid4().hex[:6]}."
    ask = _act(cl, sid, "message", confirm=False, body=said)
    assert said in ask.text and said not in student.get("/?tab=inbox").text
    assert _act(cl, sid, "message", body=said).headers["location"].endswith("?did=message")
    assert said in student.get("/?tab=inbox").text
    assert _log(billing_engine, sid) == [("message", f"{len(said)} characters")], "the log keeps no message text"
    assert _act(cl, sid, "message", body="   ").status_code == 400
    assert _act(cl, sid, "message", body="x" * 2001).status_code == 400
    # Everyone: the confirm page states the count, and that many rows are written.
    with owner_engine.connect() as c:
        living = c.execute(text("SELECT count(*) FROM students WHERE state <> 'deleted'")).scalar_one()
    news = f"No class Monday, {uuid.uuid4().hex[:6]}."
    ask = cl.post("/admin/broadcast", data={"csrf": _csrf(cl), "body": news})
    assert ask.status_code == 200 and news in ask.text and f"to all {living} accounts" in ask.text
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM messages WHERE body = :b"), {"b": news}).scalar_one() == 0
    sent = cl.post("/admin/broadcast", data={"csrf": _csrf(cl), "body": news, "confirm": "yes"})
    assert sent.status_code == 303 and sent.headers["location"] == "/admin/log?did=broadcast"
    with owner_engine.connect() as c:
        rows = c.execute(text("SELECT count(*), count(DISTINCT batch) FROM messages WHERE body = :b"), {"b": news}).one()
    assert rows[0] >= living and rows[1] == 1
    assert news in student.get("/?tab=inbox").text
    assert news not in cl.get("/admin/log").text


def test_a_message_reaches_only_the_accounts_ticked(owner_engine, app_engine, billing_engine, migrated_db):
    mail = {x: f"{x}{uuid.uuid4().hex[:6]}@y.edu" for x in "abc"}
    a, b, c = (_student(owner_engine, mail[x], state="active") for x in "abc")
    cl, _ = _admin(migrated_db, app_engine, billing_engine)
    # A box on every row, posted with the message form below the table; the header's ticks all shown (studybuddy.js).
    page = cl.get("/admin").text
    assert all(f"<input type=checkbox name=to value='{sid}' form=sel aria-label=" in page for sid in (a, b, c))
    assert "<form id=sel method=post action='/admin/message'" in page and "<input type=checkbox id=selall" in page
    said = f"Room change, {uuid.uuid4().hex[:6]}."

    def post(cl=cl, **fields):
        return cl.post("/admin/message", data={"csrf": _csrf(cl), "body": said, **fields})

    def reached() -> dict:
        with owner_engine.connect() as conn:
            return dict(conn.execute(text("SELECT student_id, count(*) FROM messages WHERE body = :b GROUP BY 1"),
                                     {"b": said}).all())
    # Nothing ticked is refused, never read as everyone; so is an id that is no account.
    assert post(confirm="yes").status_code == 400
    assert post(to=["not-an-id"], confirm="yes").status_code == 400
    assert post(to=[str(a), str(uuid.uuid4())], confirm="yes").status_code == 400
    assert cl.post("/admin/message", data={"csrf": _csrf(cl), "body": " ", "to": [str(a)]}).status_code == 400
    # The first press names who and what, and sends nothing. An account ticked twice is one.
    ask = post(to=[str(a), str(b), str(a)])
    assert ask.status_code == 200 and said in ask.text and "Yes, send to 2" in ask.text
    assert mail["a"] in ask.text and mail["b"] in ask.text and mail["c"] not in ask.text
    assert reached() == {}
    sent = post(to=[str(a), str(b), str(a)], confirm="yes")
    assert sent.status_code == 303 and sent.headers["location"] == "/admin/log?did=message"
    assert reached() == {a: 1, b: 1}
    # Logged on each account, as one message to it is; the log keeps no text.
    assert _log(billing_engine, a) == _log(billing_engine, b) == [("message", f"{len(said)} characters")]
    assert _log(billing_engine, c) == [] and said not in cl.get("/admin/log").text
    student = _client(migrated_db, app_engine, billing_engine, f"s{uuid.uuid4().hex[:6]}@y.edu", admin_email="other@y.edu")
    assert post(cl=student, to=[str(c)], confirm="yes").status_code == 403 and reached() == {a: 1, b: 1}


def test_the_actions_migration_goes_down_and_back_up(pg_cluster):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine
    from studybuddy_server import db
    sock = pg_cluster["sock"]
    name = "studybuddy_" + uuid.uuid4().hex[:8]
    with create_engine(f"postgresql+psycopg://postgres@/postgres?host={sock}", isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}" OWNER studybuddy_owner'))
    url = f"postgresql+psycopg://studybuddy_owner@/{name}?host={sock}"
    db.migrate(url, app_password="app-pw", billing_password="billing-pw")
    cfg = Config()
    cfg.set_main_option("script_location", str(db.MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", url)
    owner = create_engine(url)
    has = ("SELECT (SELECT count(*) FROM pg_proc WHERE proname IN ('admin_log', 'admin_action_log', 'admin_end_access', "
           "'admin_extend_trial', 'admin_message')) + (SELECT count(*) FROM pg_class WHERE relname = 'admin_actions')")
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 6
        assert not c.execute(text("SELECT has_table_privilege('studybuddy_app', 'admin_actions', 'SELECT')")).scalar()
    command.downgrade(cfg, "0059")
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 0
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 6
    owner.dispose()


def test_the_admin_cannot_end_or_delete_their_own_account_here(owner_engine, app_engine, billing_engine, migrated_db):
    cl, email = _admin(migrated_db, app_engine, billing_engine)
    me = auth.resolve(app_engine, cl.cookies.get(auth.COOKIE))
    assert _act(cl, me, "end").status_code == 400 and _act(cl, me, "delete", email=email).status_code == 400
    assert _row(billing_engine, me)["email"] == email and _log(billing_engine, me) == []


def test_time_is_given_to_the_account_opened_not_to_its_email(owner_engine, app_engine, billing_engine, migrated_db):
    """Two sign-ins can share an email; student_by_email takes the older. The page acts on the id."""
    email = f"twin{uuid.uuid4().hex[:6]}@y.edu"
    older, newer = _student(owner_engine, email), _student(owner_engine, email)
    cl, _ = _admin(migrated_db, app_engine, billing_engine)
    until = date.today() + timedelta(days=40)
    assert _act(cl, newer, "comp", until=until.isoformat()).headers["location"].endswith("?did=comp")
    assert _row(billing_engine, newer)["expires_on"] == until and _row(billing_engine, older)["expires_on"] is None


# ---------------------------------------------------------------- the redesign of 2026-10-02

def _full(**kw) -> dict:
    """One account as admin_accounts returns it: paying, linked, a clean night."""
    return {"id": uuid.uuid4(), "email": f"{uuid.uuid4().hex[:6]}@y.edu", "name": "S", "state": "active",
            "expires_on": date(2026, 12, 1), "created_at": NOW - timedelta(days=9), "canvas_linked": True,
            "canvas_expires_on": date(2026, 12, 1), "google_status": "ok", "plan": "first_month", "paid_n": 1,
            "paid_cents": 1500, "run_status": "ok", "run_step": None, "run_error": "", "run_finished_at": NOW - timedelta(hours=8),
            "agents": 1, "agent_client": "Claude", "agent_used": NOW - timedelta(hours=7), "waiting": 0, "parked": 0,
            "milestones": [], "notes": 2, "drafts": 1, "exams": 0, "cards": 3, "last_signin": NOW, "referred_by": None,
            "friends": 0, "feedback_n": 0, "errors_7d": 0, **kw}


def test_every_admin_page_carries_the_same_links(owner_engine, app_engine, billing_engine, migrated_db):
    sid = _student(owner_engine, f"a{uuid.uuid4().hex[:6]}@y.edu", state="active")
    cl, _ = _admin(migrated_db, app_engine, billing_engine)
    for path, here in (("/admin", "/admin"), (f"/admin/accounts/{sid}", ""), ("/admin/log", "/admin/log"),
                       ("/admin/referrals", "/admin/referrals")):
        nav = cl.get(path).text.split("<nav class=admnav aria-label=Admin>")[1].split("</nav>")[0]
        # Signed in, / sends the admin back here, so the way out is Sign out (2026-10-04).
        assert "<a href='/'>" not in nav, path
        assert "<form method=post action='/auth/signout'" in nav and "name=csrf value=" in nav, path
        assert all(f"<a href='{h}'" in nav for h in ("/admin", "/admin/referrals", "/admin/log")), path
        assert nav.count("aria-current=page") == (1 if here else 0), path
        assert not here or f"<a href='{here}' aria-current=page>" in nav, path
    # The filter is the server's, as the search is.
    only = cl.get("/admin?show=ended").text.split("<h2>Accounts</h2>")[1]
    assert f"/admin/accounts/{sid}'" not in only and "<a href='/admin?show=ended' aria-current=true>" in only
    # Pressed, it ends the session and lands on the landing page.
    out = cl.post("/auth/signout", data={"csrf": nav.split("name=csrf value='")[1].split("'")[0]}, follow_redirects=False)
    assert out.status_code == 303 and out.headers["location"] == "/"
    assert cl.get("/admin", follow_redirects=False).status_code != 200


def test_the_list_filters_by_plan_and_says_why_on_the_row():
    paying, trial = _full(), _full(plan="trial", paid_n=0, paid_cents=0)
    comped, ended = _full(plan="comp", paid_n=0, paid_cents=0), _full(state="expired")
    late = _full(run_status="failed", run_step="ingest", run_error="CanvasError")
    rows = [paying, trial, comped, ended, late]

    def listed(show: str = "", q: str = "") -> str:
        return admin.home(rows, q, (0, 0, 0), NOW, timezone.utc, show=show).split("<h2>Accounts</h2>")[1]

    def shown(page: str) -> set:
        return {r["email"] for r in rows if f"/admin/accounts/{r['id']}'" in page}
    assert shown(listed()) == {r["email"] for r in rows}
    assert shown(listed("trial")) == {trial["email"]} and shown(listed("comped")) == {comped["email"]}
    assert shown(listed("paying")) == {paying["email"], late["email"]} and shown(listed("ended")) == {ended["email"]}
    assert shown(listed("look")) == {late["email"]} and shown(listed("no-such")) == {r["email"] for r in rows}
    # Each filter says how many it holds, the chosen one is marked, and a search survives a filter.
    page = listed("look", q="y.edu")
    assert "<a href='/admin?show=look&amp;q=y.edu' aria-current=true>Needs a look <b>1</b></a>" in page
    assert "<a href='/admin?q=y.edu'>All <b>5</b></a>" in page and "<input type=hidden name=show value='look'>" in page
    # Why an account needs a look, on its own row.
    row = listed().split(f"/admin/accounts/{late['id']}'>")[1].split("</tr>")[0]
    assert "<span class=why>last night&#x27;s run failed at ingest (CanvasError)</span>" in row
    assert "class=why" not in listed().split(f"/admin/accounts/{paying['id']}'>")[1].split("</tr>")[0]


@pytest.mark.parametrize("now", [NOW, datetime(2099, 3, 1, 0, 30, tzinfo=timezone.utc)])
def test_paying_is_judged_on_the_day_the_page_is_given_not_the_server_clock(now):
    """The page is handed campus now; a period ending that day is still paying, one ending the day before is not,
    in the list's filter and in the count strip alike, whatever the server's own clock says."""
    today = now.date()
    current, lapsed = _full(expires_on=today), _full(expires_on=today - timedelta(days=1))
    page = admin.home([current, lapsed], "", (0, 0, 0), now, timezone.utc, show="paying")
    shown = page.split("<h2>Accounts</h2>")[1]
    assert f"/admin/accounts/{current['id']}'" in shown and f"/admin/accounts/{lapsed['id']}'" not in shown
    assert "<dt>Paying</dt><dd>1</dd>" in page


def test_one_message_box_under_the_list_sends_to_the_ticked_or_to_everyone():
    page = admin.home([_full()], "", (0, 0, 0), NOW, timezone.utc, "<input type=hidden name=csrf value=t>")
    form = page.split("<form id=sel method=post action='/admin/message'")[1].split("</form>")[0]
    assert page.count("<textarea") == 1 and "name=csrf" in form and "id=seln" in form
    # Two buttons, two routes: each still opens its own confirm page.
    assert "<button>Review, then send to the selected</button>" in form
    assert "<button formaction='/admin/broadcast' class=quiet>Review, then send to every account</button>" in form


def test_an_account_page_groups_what_it_shows_and_sets_delete_apart():
    r = _full(plan="trial", paid_n=0, paid_cents=0)
    page = admin.account(r, [], NOW, timezone.utc, "<input type=hidden name=csrf value=t>")
    heads = re.findall(r"<h2>(.*?)</h2>", page)
    assert heads == ["Plan and money", "Connections", "Activity", "Time", "Message", "Access", "Delete",
                     "Admin actions", "What happened"]
    part = {h: page.split(f"<h2>{h}</h2>")[1].split("<h2>")[0] for h in heads}
    assert "value=comp>" in part["Time"] and "value=trial>" in part["Time"]
    assert "value=signout>" in part["Access"] and "value=end>" in part["Access"]
    assert "path_on" not in page and "path_off" not in page, "no switch: every account is on the agent path (2026-10-03)"
    # Delete alone, last of the actions, and still only a way to its confirm page.
    assert part["Delete"].count("<form") == 1 and "value=delete>" in part["Delete"]
    assert "value=delete>" not in part["Access"] and "name=confirm" not in page


def test_the_accounts_say_last_used_not_last_sign_in(owner_engine, app_engine, billing_engine, migrated_db):
    # The StudyBuddy page in Claude opens a short session of its own (inclaude.py), so the column is any use.
    sid = _student(owner_engine, f"u{uuid.uuid4().hex[:6]}@y.edu")
    email = f"ad{uuid.uuid4().hex[:6]}@y.edu"
    admin = _client(migrated_db, app_engine, billing_engine, email, admin_email=email)
    for path in ("/admin", f"/admin/accounts/{sid}"):
        page = admin.get(path).text
        assert "Last used" in page and "Last sign-in" not in page, path


def test_ended_access_cannot_be_undone_by_reconnecting_the_agent(owner_engine, app_engine, billing_engine, migrated_db):
    """Ari, 2026-10-04: End access disconnected the ChatGPT connector and reconnecting brought it straight back."""
    from tests.server.test_connector import REDIRECT, _connect, _pkce, _rpc
    student = _client(migrated_db, app_engine, billing_engine, f"e{uuid.uuid4().hex[:6]}@y.edu")
    sid = auth.resolve(app_engine, student.cookies.get(auth.COOKIE))
    cid, tok = _connect(student, "ChatGPT")
    assert _rpc(student, tok["access_token"], "tools/list").status_code == 200
    cl, _ = _admin(migrated_db, app_engine, billing_engine)
    assert _act(cl, sid, "end").headers["location"].endswith("?did=end")
    assert _rpc(student, tok["access_token"], "tools/list").status_code == 401
    # The agent's own refresh token gets no new access.
    again = student.post("/oauth/token", data={"grant_type": "refresh_token", "client_id": cid,
                                                "refresh_token": tok["refresh_token"]})
    assert again.status_code == 400 or _rpc(student, again.json()["access_token"], "tools/list").status_code == 401
    # Reconnecting from the same signed-in browser is refused.
    reg = student.post("/oauth/register", json={"client_name": "ChatGPT", "redirect_uris": [REDIRECT]}).json()
    _, challenge = _pkce()
    q = {"client_id": reg["client_id"], "redirect_uri": REDIRECT, "response_type": "code", "state": "s",
         "code_challenge": challenge, "code_challenge_method": "S256", "resource": "http://testserver/mcp"}
    ok = student.post("/oauth/authorize", data={**q, "decision": "approve", "csrf": _csrf(student)})
    assert "code=" not in ok.text, ok.text[:300]
    assert _row(billing_engine, sid)["state"] == "expired"


def test_a_waiting_account_reads_free_now_studybuddy_is_free():
    # StudyBuddy is free (decision 2026-10-03), so nothing opens a waiting account any more: it is
    # a free account, not one that has not started (Ari, 2026-10-08).
    assert admin.plan_words({"state": "waitlist", "plan": None}) == "free"


def test_the_left_work_migration_goes_down_and_back_up(pg_cluster):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine
    from studybuddy_server import db
    name = "studybuddy_" + uuid.uuid4().hex[:8]
    with create_engine(f"postgresql+psycopg://postgres@/postgres?host={pg_cluster['sock']}",
                       isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}" OWNER studybuddy_owner'))
    url = f"postgresql+psycopg://studybuddy_owner@/{name}?host={pg_cluster['sock']}"
    db.migrate(url, app_password="app-pw", billing_password="billing-pw")
    cfg = Config()
    cfg.set_main_option("script_location", str(db.MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", url)
    owner = create_engine(url)
    cols = ("SELECT array_to_string(proargnames, ',') FROM pg_proc WHERE proname = 'admin_accounts'")
    billing = "SELECT has_function_privilege('studybuddy_billing', 'admin_accounts(uuid)', 'EXECUTE')"
    with owner.connect() as c:
        assert "stalled" in c.execute(text(cols)).scalar() and c.execute(text(billing)).scalar()
    command.downgrade(cfg, "0104")
    with owner.connect() as c:
        assert "stalled" not in c.execute(text(cols)).scalar() and c.execute(text(billing)).scalar()
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        assert "stalled" in c.execute(text(cols)).scalar()
    owner.dispose()


def test_left_work_follows_list_work_s_rules(owner_engine, app_engine, billing_engine, migrated_db):
    """Codex review of c00db28: a hidden or unticked class's work, a Careers kind added after the
    first list and a restaged item are not work the agent left."""
    from tests.server.test_health import _hide_all
    sid = _with_work(owner_engine, app_engine, f"r{uuid.uuid4().hex[:6]}@y.edu")
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM work_items WHERE student_id = :s"), {"s": sid})
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status, claimed_until, created_at) "
                       "VALUES (:s, 'notes', 'dead', 'x', '{}', 'claimed', now() - interval '7 hours', now() - interval '4 days')"),
                  {"s": sid})
    _hide_all(owner_engine, sid)
    [r] = admin.accounts(billing_engine, sid)
    assert (r["stalled"], r["abandoned"]) == (0, 0), "a hidden class"
    with owner_engine.begin() as c:
        c.execute(text("UPDATE enrolments SET dropped = false, finn_on = false WHERE student_id = :s"), {"s": sid})
    [r] = admin.accounts(billing_engine, sid)
    assert (r["stalled"], r["abandoned"]) == (0, 0), "an unticked class"
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM work_items WHERE student_id = :s"), {"s": sid})
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, created_at) VALUES "
                       "(:s, 'interview_prep', 'i', 'x', '{}', now() - interval '5 days'), "
                       "(:s, 'offer_review', 'o', 'x', '{}', now() - interval '5 days')"), {"s": sid})
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, created_at, queued_at) "
                       "VALUES (:s, 'homework', 'h', 'x', '{}', now() - interval '9 days', now())"), {"s": sid})
    [r] = admin.accounts(billing_engine, sid)
    assert r["stalled"] == 0, "Careers is off, and the homework went back on the queue just now"
