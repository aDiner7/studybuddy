"""With the paywall off (the default since decision 2026-11-16), no page sells anything: the week's end, an ended
account and the account page point at three friends, and a student three friends unlocked is told it is free for
good. The Stripe webhook and the Payment Link settings stay, for the subscribers Stripe still bills."""
import dataclasses
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import text

from studybuddy_server import auth
from studybuddy_server.app import Deps, create_app
from tests.server.test_billing import LINK, _link, _settings


def _client(migrated_db, app_engine, billing_engine):
    settings = dataclasses.replace(_settings(migrated_db["app"]), paywall=False)
    deps = Deps(settings=settings, engine=app_engine, billing=billing_engine, **LINK,
                verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, f"p{uuid.uuid4().hex[:6]}@mail.example", "U"))
    client = TestClient(create_app(deps), follow_redirects=False)
    client.get("/auth/google")
    client.get(f"/auth/google/callback?code=ok&state={client.cookies.get('studybuddy_oauth_state')}")
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    from studybuddy_server import calls
    calls.record(app_engine, sid, "whoami", {}, None, {"name": "Claude"})     # opens the free week
    _link(client, app_engine)
    return client, sid


def _pages(client):
    return {p: client.get(p, follow_redirects=True).text for p in ("/?tab=settings", "/", "/onboarding")}


def test_the_week_running_sells_nothing_and_names_three_friends(owner_engine, app_engine, billing_engine, migrated_db):
    client, _ = _client(migrated_db, app_engine, billing_engine)
    pages = _pages(client)
    for path, page in pages.items():
        assert "buy.stripe.com" not in page and "Subscribe," not in page and "$4.99" not in page, path
    assert "Bring 3 friends who start using StudyBuddy and it stays free for good." in pages["/?tab=settings"]
    assert "3 friends keep it free</a>" in pages["/?tab=settings"]


def test_an_ended_week_points_at_three_friends(owner_engine, app_engine, billing_engine, migrated_db):
    client, sid = _client(migrated_db, app_engine, billing_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired', expires_on = current_date - 1 WHERE id = :s"), {"s": sid})
    pages = _pages(client)
    for path, page in pages.items():
        assert "buy.stripe.com" not in page and "Subscribe," not in page, path
    settings = pages["/?tab=settings"]
    assert "Bring 3 friends who start using StudyBuddy and it opens again, free for good." in settings
    assert "<a class='btn primary' href='/earn'>Bring 3 friends</a>" in settings


def test_a_student_three_friends_unlocked_is_free_for_good(owner_engine, app_engine, billing_engine, migrated_db):
    client, sid = _client(migrated_db, app_engine, billing_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET unlocked_at = now() WHERE id = :s"), {"s": sid})
    page = client.get("/?tab=settings").text
    assert "StudyBuddy: free for good: 3 friends started using StudyBuddy." in page
    assert "Bring 3 friends" not in page.split("<h2>Your plan</h2>")[1].split("</p>")[0]


def test_an_unlocked_student_in_their_week_sees_no_week_ending_and_no_offer(owner_engine, app_engine, billing_engine,
                                                                            migrated_db):
    """Codex pass 1: the unlock left "Free until" on every tab, and Subscribe with the paywall on."""
    client, sid = _client(migrated_db, app_engine, billing_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET unlocked_at = now() WHERE id = :s"), {"s": sid})
    page = client.get("/?tab=settings").text
    assert "Free until" not in page and "class=roffer" not in page


def test_with_the_paywall_on_an_unlocked_student_is_sold_nothing(owner_engine, app_engine, billing_engine, migrated_db):
    from tests.server.test_billing import _signed_in
    client, sid = _signed_in(migrated_db, app_engine, billing_engine, f"q{uuid.uuid4().hex[:6]}@mail.example", agent=True)
    _link(client, app_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET unlocked_at = now() WHERE id = :s"), {"s": sid})
    page = client.get("/?tab=settings").text
    assert "Subscribe" not in page.split("<h2>Your plan</h2>")[1].split("</p>")[0] and "$4.99" not in page
