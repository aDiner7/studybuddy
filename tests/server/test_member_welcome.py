"""Where membership shows (plan 2026-10-03, slices 2 and 3): a welcome
message in the Inbox (Ari, 2026-10-03), a line in Settings with the total, and a card
at /member/card that carries the name and the number."""
from sqlalchemy import text

from studybuddy_server import agentpath, inclaude, tools
from tests.server.test_dashboard import _csrf, _seed, client  # noqa: F401


def _join(app_engine, owner_engine, sid) -> int:
    tools.report_run(app_engine, sid, tools.ReportRun(summary="run", completed=[], skipped={}))
    with owner_engine.connect() as c:
        return c.execute(text("SELECT member_no FROM students WHERE id = :s"), {"s": sid}).scalar_one()


def _messages(owner_engine, sid) -> list:
    with owner_engine.connect() as c:
        return c.execute(text("SELECT id, body, link FROM messages WHERE student_id = :s AND body LIKE 'You''re member%'"),
                         {"s": sid}).all()


def test_the_welcome_is_one_message_in_the_inbox_not_a_box_on_today(client, app_engine, owner_engine):
    """Ari, 2026-10-03: the welcome goes to the Inbox. The door that numbers the student sends it,
    once, and Done on it is the dismissal."""
    sid = _seed(owner_engine, app_engine, client)
    page = client.get("/").text
    assert "member #" not in page and "Member #" not in page, "signing up is not joining"
    no = _join(app_engine, owner_engine, sid)
    _join(app_engine, owner_engine, sid)
    sent = _messages(owner_engine, sid)
    assert len(sent) == 1, "a second run sends nothing"
    assert sent[0].body.startswith(f"You're member #{no}. StudyBuddy is human-first")
    assert sent[0].link == "/member/card", "the welcome links the card (Ari, 2026-10-04)"
    page = client.get("/").text
    inbox = page[page.index("id=inboxlist"):]
    assert f"You&#x27;re member #{no}." in inbox
    assert page.count(f"You&#x27;re member #{no}.") == 1, "only in the Inbox, never on Today"
    assert "<a class=mlink href='/member/card'>See your card</a>" in inbox
    with owner_engine.connect() as c:
        total = c.execute(text("SELECT n FROM member_counter")).scalar_one()
    assert f"Member #{no} · {total} members so far." in page, "Settings carries the total"
    r = client.post("/inbox/done", data={"csrf": _csrf(client), "id": str(sent[0].id)})
    assert r.status_code == 303
    assert "You&#x27;re member #" not in client.get("/").text, "Done: gone"
    assert f"Member #{no} · " in client.get("/").text, "the Settings line stays"


def test_the_card_carries_the_name_and_the_number(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    assert client.get("/member/card").headers["location"] == "/", "no number yet: no card"
    no = _join(app_engine, owner_engine, sid)
    r = client.get("/member/card")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert f"data-no='{no}'" in r.text and "/static/member-card.js?v=" in r.text
    assert "class=t-tilt" in r.text and "<script>" not in r.text, "the policy allows no inline script"
    assert "data-name='Dee'" in r.text, "the name Google gave at sign-in (Ari, 2026-10-03)"
    assert "d@y.edu" not in r.text and "members so far" not in r.text
    client.cookies.clear()
    assert client.get("/member/card").headers["location"] == "/", "signed out: no card"


def test_the_card_carries_the_invite_and_where_to_find_studybuddy(client, app_engine, owner_engine):
    """Share invites friends (Ari, 2026-10-04): the student's own /r/ link rides with the picture,
    and the card itself names StudyBuddy's Instagram and address, the only part a story keeps."""
    sid = _seed(owner_engine, app_engine, client)
    _join(app_engine, owner_engine, sid)
    r = client.get("/member/card").text
    with owner_engine.connect() as c:
        code = c.execute(text("SELECT referral_code FROM students WHERE id = :s"), {"s": sid}).scalar_one()
    assert code and f"data-invite='{tools.BASE_URL}/r/{code}'" in r
    assert "data-handle='" in r and "data-site" not in r, "the handle only, until StudyBuddy has a domain"
    assert "id=mshare hidden" in r, "Share shows only where the phone can share a picture"
    assert client.get("/member/card").text.count(f"/r/{code}") == 1, "the code is made once"


def test_a_member_numbered_before_the_inbox_gets_the_message_once(pg_cluster):
    """0084 sends the welcome to anyone numbered under 0083 who never pressed Got it, and to no one else."""
    import uuid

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
    command.downgrade(cfg, "0083")
    owner = create_engine(url)
    with owner.begin() as c:
        ids = [c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, :e) RETURNING id"),
                         {"g": g, "e": f"{g}@y.edu"}).scalar_one() for g in ("waiting", "welcomed", "never")]
        c.execute(text("UPDATE students SET member_no = 1 WHERE id = :s"), {"s": ids[0]})
        c.execute(text("UPDATE students SET member_no = 2 WHERE id = :s"), {"s": ids[1]})
        c.execute(text("UPDATE preferences SET member_welcomed = true WHERE student_id = :s"), {"s": ids[1]})
    command.upgrade(cfg, "0084")
    with owner.connect() as c:
        got = c.execute(text("SELECT student_id, body FROM messages")).all()
    assert [(s, b[:18]) for s, b in got] == [(ids[0], "You're member #1. ")]
    owner.dispose()


def test_welcomes_sent_before_the_link_get_it(pg_cluster):
    """0088 links the card from every welcome already in an Inbox, and from no other message."""
    import uuid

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
    command.downgrade(cfg, "0087")
    owner = create_engine(url)
    with owner.begin() as c:
        sid = c.execute(text("INSERT INTO students (google_sub, email) VALUES ('w', 'w@y.edu') RETURNING id")).scalar_one()
        for body in ("You're member #1. StudyBuddy is human-first, enabled by AI: the hours school took.",
                     "You're member #2 in line for the lab.", "Classes start Monday."):
            c.execute(text("INSERT INTO messages (student_id, batch, body) VALUES (:s, gen_random_uuid(), :b)"),
                      {"s": sid, "b": body})
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        got = [tuple(r) for r in c.execute(text("SELECT left(body, 10), link FROM messages")).all()]
    want = [("Classes st", None), ("You're mem", None), ("You're mem", "/member/card")]
    assert sorted(got, key=lambda r: (r[0], r[1] or "")) == want, \
        "only the welcome itself"
    owner.dispose()


def test_two_first_loads_of_the_card_keep_one_invite(client, app_engine, owner_engine):
    """Codex, 2026-10-04: two first loads at once each made a code and the last write won, so the
    first card carried a dead link. A load that finds the code being made waits and returns that one."""
    import threading

    from studybuddy_server import billing
    from studybuddy_server.db import student_scope
    sid = _seed(owner_engine, app_engine, client)
    got = {}
    with student_scope(app_engine, sid) as c:             # the first load, between its write and its commit
        c.execute(text("UPDATE students SET referral_code = 'cfirst' WHERE id = :s"), {"s": sid})
        t = threading.Thread(target=lambda: got.setdefault("second", billing.referral_code(app_engine, sid)))
        t.start()
        t.join(0.5)
        assert t.is_alive(), "the second load waits on the first"
    t.join(5)
    assert got["second"] == "cfirst"
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT referral_code FROM students WHERE id = :s"), {"s": sid}).scalar_one() == "cfirst"
