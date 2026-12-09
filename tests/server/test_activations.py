"""Three activated friends earn a free month (decision 2026-11-14). A referred friend is activated when they
have linked Canvas and their agent's first piece of school work was accepted; every third activated friend
writes the referrer one owed month at stage 0, which no refund of a friend's charge can reach. A Canvas login
(school and Canvas user) counts once, ever. A friend's payment earns a student referrer nothing."""
import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import text

from studybuddy_server import billing, tools
from studybuddy_server.db import student_scope
from tests.server.test_billing import _event, _invoice, _student as _billing_student
from tests.server.test_dashboard import _seed, client  # noqa: F401 - the fixture
from tests.server.test_submit_retention import _notes_args


MADE: list[uuid.UUID] = []


@pytest.fixture(autouse=True)
def _gone(owner_engine):
    """The accounts a test made, deleted after it: Canvas-linked students and owed months left in the shared
    database would be counted by the nightly tick and the morning alert's tests."""
    yield
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM students WHERE id = ANY(:ids)"), {"ids": list(MADE)})
    MADE.clear()


def _student(owner_engine, email):
    sid = _billing_student(owner_engine, email)
    MADE.append(sid)
    return sid


def _uni(owner_engine, n=0):
    with owner_engine.connect() as c:
        return c.execute(text("SELECT id FROM universities ORDER BY slug OFFSET :n LIMIT 1"), {"n": n}).scalar_one()


def _canvas(owner_engine, sid, canvas_user, uni, proved=True):
    """Canvas linked: by a token StudyBuddy checked (proved), or by the extension's unchecked listing."""
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET university_id = :u WHERE id = :s"), {"u": uni, "s": sid})
        c.execute(text("INSERT INTO student_secrets (student_id, canvas_user_id, canvas_token) VALUES (:s, :c, :t) "
                       "ON CONFLICT (student_id) DO UPDATE SET canvas_user_id = EXCLUDED.canvas_user_id, "
                       "canvas_token = EXCLUDED.canvas_token"),
                  {"s": sid, "c": canvas_user, "t": b"sealed" if proved else None})


def _milestones(owner_engine, sid, *names):
    with owner_engine.begin() as c:
        for n in names:
            c.execute(text("INSERT INTO milestones (student_id, name) VALUES (:s, :n) ON CONFLICT DO NOTHING"),
                      {"s": sid, "n": n})


def _referrer(owner_engine, app_engine, billed=True):
    """A referrer; `billed` gives them a Stripe customer, so an earned month waits for Approve (a subscriber's
    Stripe credit) rather than being given at once."""
    sid = _student(owner_engine, f"r{uuid.uuid4().hex[:6]}@mail.example")
    _canvas(owner_engine, sid, 900000 + uuid.uuid4().int % 99999, _uni(owner_engine))
    if billed:
        with owner_engine.begin() as c:
            c.execute(text("INSERT INTO stripe_customers (customer, student_id) VALUES (:c, :s)"),
                      {"c": "cus_" + uuid.uuid4().hex[:12], "s": sid})
    return sid, billing.referral_code(app_engine, sid)


def _friend(owner_engine, app_engine, code, canvas_user=None, uni=None, steps=("canvas_linked", "first_work"),
            proved=True):
    """A referred friend with Canvas linked (a fresh Canvas user unless named) and the given milestones."""
    email = f"f{uuid.uuid4().hex[:6]}@mail.example"   # not a school address: these tests prove by Canvas token
    sid = _student(owner_engine, email)
    assert billing.set_referrer(app_engine, sid, code)
    _canvas(owner_engine, sid, canvas_user or uuid.uuid4().int % 10**9, uni or _uni(owner_engine), proved)
    _milestones(owner_engine, sid, *steps)
    return sid, email


def _unschool(owner_engine, sid):
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET email = :e WHERE id = :s"), {"e": f"{sid.hex[:8]}@mail.example", "s": sid})
        # The identity list keeps every identity ever held: the seed's fixed address and Canvas user (4242) are
        # forgotten here, test-only, so each seeded friend is a new person.
        c.execute(text("UPDATE student_secrets SET canvas_user_id = :c WHERE student_id = :s"),
                  {"c": 10**12 + uuid.UUID(int=sid.int).int % 10**9, "s": sid})
        c.execute(text("DELETE FROM student_identities WHERE holder = :s"), {"s": sid})


def _months(owner_engine, referrer):
    with owner_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT stage, status, kind FROM referrals WHERE student_id = :s ORDER BY created_at"), {"s": referrer})]


def _activate(owner_engine, app_engine, code, n):
    out = []
    for _ in range(n):
        f, email = _friend(owner_engine, app_engine, code)
        assert billing.record_activation(app_engine, f) is True
        out.append((f, email))
    return out


def test_three_activated_friends_earn_one_free_month(owner_engine, app_engine):
    referrer, code = _referrer(owner_engine, app_engine)
    _activate(owner_engine, app_engine, code, 2)
    assert _months(owner_engine, referrer) == [], "two friends earn nothing yet"
    _activate(owner_engine, app_engine, code, 1)
    assert _months(owner_engine, referrer) == [(0, "owed", "month")]


def test_more_friends_after_three_earn_nothing_more(owner_engine, app_engine):
    """Decision 2026-11-16: the third friend unlocks StudyBuddy for good; there is no second reward."""
    referrer, code = _referrer(owner_engine, app_engine)
    _activate(owner_engine, app_engine, code, 8)
    assert _months(owner_engine, referrer) == [(0, "owed", "month")]


def test_a_friend_counts_once_however_often_they_are_activated(owner_engine, app_engine):
    referrer, code = _referrer(owner_engine, app_engine)
    (f, _), = _activate(owner_engine, app_engine, code, 1)
    assert billing.record_activation(app_engine, f) is False
    assert billing.record_activation(app_engine, f) is False
    _activate(owner_engine, app_engine, code, 1)
    assert _months(owner_engine, referrer) == [], "the same friend three times is one friend"


def test_a_friend_without_canvas_or_without_work_is_not_activated(owner_engine, app_engine):
    referrer, code = _referrer(owner_engine, app_engine)
    no_work, _ = _friend(owner_engine, app_engine, code, steps=("canvas_linked",))
    no_canvas, _ = _friend(owner_engine, app_engine, code, steps=("first_work",))
    assert billing.record_activation(app_engine, no_work) is False
    assert billing.record_activation(app_engine, no_canvas) is False
    _milestones(owner_engine, no_work, "first_work")
    assert billing.record_activation(app_engine, no_work) is True, "the second step completes it"


def test_a_student_nobody_referred_activates_for_nobody(owner_engine, app_engine):
    sid = _student(owner_engine, f"n{uuid.uuid4().hex[:6]}@mail.example")
    _canvas(owner_engine, sid, 777, _uni(owner_engine))
    _milestones(owner_engine, sid, "canvas_linked", "first_work")
    assert billing.record_activation(app_engine, sid) is False


def test_a_canvas_login_counts_once_ever_across_accounts(owner_engine, app_engine):
    referrer, code = _referrer(owner_engine, app_engine)
    uni = _uni(owner_engine)
    first, _ = _friend(owner_engine, app_engine, code, canvas_user=4321, uni=uni)
    again, _ = _friend(owner_engine, app_engine, code, canvas_user=4321, uni=uni)
    assert billing.record_activation(app_engine, first) is True
    assert billing.record_activation(app_engine, again) is False, "a second account on the same Canvas login"
    other_school, _ = _friend(owner_engine, app_engine, code, canvas_user=4321, uni=_uni(owner_engine, 1))
    assert billing.record_activation(app_engine, other_school) is True, "the same number at another school is another person"


def test_a_friend_on_the_referrers_own_canvas_login_counts_for_nothing(owner_engine, app_engine):
    referrer, code = _referrer(owner_engine, app_engine)
    with owner_engine.connect() as c:
        mine = c.execute(text("SELECT canvas_user_id FROM student_secrets WHERE student_id = :s"),
                         {"s": referrer}).scalar_one()
    me_again, _ = _friend(owner_engine, app_engine, code, canvas_user=mine)
    assert billing.record_activation(app_engine, me_again) is False


def test_a_friends_payment_earns_a_student_referrer_nothing(owner_engine, app_engine, billing_engine):
    referrer, code = _referrer(owner_engine, app_engine)
    _, email = _friend(owner_engine, app_engine, code)
    billing.handle_event(billing_engine, _event(email, code=code), "plink_first")
    for days in (61, 92):
        billing.handle_event(billing_engine, _invoice(email, date.today() + timedelta(days=days)), "plink_first")
    assert _months(owner_engine, referrer) == []


def test_a_refund_on_the_third_friends_charge_leaves_the_month(owner_engine, app_engine, billing_engine):
    referrer, code = _referrer(owner_engine, app_engine)
    *_, (third, email) = _activate(owner_engine, app_engine, code, 3)
    billing.handle_event(billing_engine, _event(email, code=code), "plink_first")
    with owner_engine.begin() as c:
        c.execute(text("SELECT refund_referrals(:f, 'ch_refund_1')"), {"f": third})
    assert _months(owner_engine, referrer) == [(0, "owed", "month")]


def test_an_earned_month_can_be_approved(owner_engine, app_engine, billing_engine):
    referrer, code = _referrer(owner_engine, app_engine)
    _activate(owner_engine, app_engine, code, 3)
    with owner_engine.connect() as c:
        rid = c.execute(text("SELECT id FROM referrals WHERE student_id = :s"), {"s": referrer}).scalar_one()
    assert billing.approve_month(billing_engine, rid) == date.today() + timedelta(days=31)
    assert _months(owner_engine, referrer) == [(0, "paid", "month")]


def test_a_student_can_only_activate_themself(owner_engine, app_engine):
    referrer, code = _referrer(owner_engine, app_engine)
    friend, _ = _friend(owner_engine, app_engine, code)
    with student_scope(app_engine, referrer) as c:
        assert c.execute(text("SELECT record_activation()")).scalar() is False, "the referrer's scope, not the friend's"
    assert billing.record_activation(app_engine, friend) is True


def test_the_first_accepted_notes_activate_a_referred_friend(owner_engine, app_engine, client):
    referrer, code = _referrer(owner_engine, app_engine)
    _activate(owner_engine, app_engine, code, 2)
    sid = _seed(owner_engine, app_engine, client)
    MADE.append(sid)
    _unschool(owner_engine, sid)     # the seed signs in on one fixed address and Canvas user, counted once ever
    assert billing.set_referrer(app_engine, sid, code)
    _canvas(owner_engine, sid, 55501, _uni(owner_engine))
    _milestones(owner_engine, sid, "canvas_linked")
    with student_scope(app_engine, sid) as c:
        course = c.execute(text("SELECT course_id FROM enrolments WHERE student_id = :s"), {"s": sid}).scalar_one()
        item = c.execute(text(
            "INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
            "VALUES (:s, 'notes', :c, 'act-1', 'PHY-1021: Chapter 9', '{}', 'queued') RETURNING id"),
            {"s": sid, "c": course}).scalar_one()
    tools.call(app_engine, sid, "submit_notes", _notes_args(item))
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM milestones WHERE student_id = :s AND name = 'first_work'"),
                         {"s": sid}).scalar_one() == 1
    assert _months(owner_engine, referrer) == [(0, "owed", "month")]


def test_a_creators_friends_earn_no_months(owner_engine, app_engine, billing_engine):
    referrer, code = _referrer(owner_engine, app_engine)
    assert billing.set_creator(billing_engine, referrer, True)
    for _ in range(3):
        f, _ = _friend(owner_engine, app_engine, code)
        assert billing.record_activation(app_engine, f) is False
    assert _months(owner_engine, referrer) == [], "a creator is paid in cash, never in months"


def test_linking_canvas_after_the_first_work_counts_the_friend(owner_engine, app_engine):
    referrer, code = _referrer(owner_engine, app_engine)
    _activate(owner_engine, app_engine, code, 2)
    friend, _ = _friend(owner_engine, app_engine, code, steps=("first_work",))
    billing.canvas_linked(app_engine, friend)
    assert _months(owner_engine, referrer) == [(0, "owed", "month")]


def test_the_link_and_the_work_landing_together_still_count_the_friend(owner_engine, app_engine):
    """Codex 2026-11-14: each side's check ran before the other committed, so neither counted the friend. The
    friend's lock is taken before anything is read, so the second waits for the first and sees its milestone."""
    import threading
    referrer, code = _referrer(owner_engine, app_engine)
    friend, _ = _friend(owner_engine, app_engine, code, steps=())
    work_checked, release, got = threading.Event(), threading.Event(), {}

    def work():
        with student_scope(app_engine, friend) as c:
            c.execute(text("SELECT record_milestone(:s, 'first_work')"), {"s": friend})
            got["work"] = c.execute(text("SELECT record_activation()")).scalar()
            work_checked.set()
            release.wait(10)

    def link():
        with student_scope(app_engine, friend) as c:
            c.execute(text("SELECT record_milestone(:s, 'canvas_linked')"), {"s": friend})
            got["link"] = c.execute(text("SELECT record_activation()")).scalar()

    a = threading.Thread(target=work)
    a.start()
    assert work_checked.wait(10)
    b = threading.Thread(target=link)
    b.start()
    b.join(1.0)
    assert b.is_alive(), "the link waits on the friend's lock while the work is uncommitted"
    release.set()
    a.join(10)
    b.join(10)
    assert got == {"work": False, "link": True}


def test_the_migration_will_not_go_down_over_counted_friends(pg_cluster):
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
    owner = create_engine(url)
    cfg = Config()
    cfg.set_main_option("script_location", str(db.MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", url)
    command.downgrade(cfg, "0172")          # empty: down and back up
    command.upgrade(cfg, "head")
    with owner.begin() as c:
        uni = c.execute(text("SELECT id FROM universities LIMIT 1")).scalar_one()
        c.execute(text("INSERT INTO referral_activations (university_id, canvas_user_id, referrer_university_id, "
                       "referrer_canvas_user_id) VALUES (:u, 1, :u, 2)"), {"u": uni})
    with pytest.raises(Exception, match="downgrading would lose them"):
        command.downgrade(cfg, "0172")
    with owner.connect() as c:
        assert c.execute(text("SELECT count(*) FROM referral_activations")).scalar() == 1
    owner.dispose()


def test_a_canvas_login_the_extension_only_claimed_counts_for_nothing(owner_engine, app_engine):
    """Security review 2026-11-14: the extension's listing names a Canvas user StudyBuddy never checked, so throwaway
    accounts could claim invented logins. Only a token StudyBuddy proved with that Canvas counts."""
    referrer, code = _referrer(owner_engine, app_engine)
    claimed, _ = _friend(owner_engine, app_engine, code, proved=False)
    assert billing.record_activation(app_engine, claimed) is False
    _activate(owner_engine, app_engine, code, 3)
    assert _months(owner_engine, referrer) == [(0, "owed", "month")], "the claimed login is not one of the three"


def test_an_earned_month_outlives_the_friend_who_completed_it(owner_engine, app_engine, billing_engine):
    """Codex gate pass 1: the month named its third friend with ON DELETE CASCADE, so a deleted or purged friend
    took the referrer's owed month with them."""
    referrer, code = _referrer(owner_engine, app_engine)
    *_, (third, email) = _activate(owner_engine, app_engine, code, 3)
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM students WHERE id = :s"), {"s": third})
    assert _months(owner_engine, referrer) == [(0, "owed", "month")]
    row = next(r for r in billing.owed_referrals(billing_engine) if r["referrer"] == referrer)
    assert row["referred_email"] == "(account deleted)"


def test_code_homework_completes_an_activation_too(owner_engine, app_engine, client):
    """Codex gate pass 1: school work handed in as source code counts; only Careers work does not."""
    referrer, code = _referrer(owner_engine, app_engine)
    _activate(owner_engine, app_engine, code, 2)
    sid = _seed(owner_engine, app_engine, client)
    MADE.append(sid)
    _unschool(owner_engine, sid)     # the seed signs in on one fixed address and Canvas user, counted once ever
    assert billing.set_referrer(app_engine, sid, code)
    _canvas(owner_engine, sid, 55502, _uni(owner_engine))
    _milestones(owner_engine, sid, "canvas_linked")
    with student_scope(app_engine, sid) as c:
        course = c.execute(text("SELECT course_id FROM enrolments WHERE student_id = :s"), {"s": sid}).scalar_one()
        item = c.execute(text(
            "INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
            "VALUES (:s, 'homework', :c, 'act-code', 'CS-1: Lab 3', '{}', 'queued') RETURNING id"),
            {"s": sid, "c": course}).scalar_one()
    tools.call(app_engine, sid, "submit_draft", {"id": str(item), "kind": "source", "filename": "lab3.py",
                                                 "content": "print('hello')\n"})
    assert _months(owner_engine, referrer) == [(0, "owed", "month")]


def test_a_referrer_stripe_never_billed_gets_the_month_at_once_and_reopens(owner_engine, app_engine):
    """Decision 2026-11-14, point 5: no money moves, so no Approve: a read-only referrer is active again."""
    referrer, code = _referrer(owner_engine, app_engine, billed=False)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired', expires_on = current_date - 5 WHERE id = :s"),
                  {"s": referrer})
    _activate(owner_engine, app_engine, code, 3)
    assert _months(owner_engine, referrer) == [(0, "paid", "month")]
    with owner_engine.connect() as c:
        state, unlocked = c.execute(text("SELECT state, unlocked_at IS NOT NULL FROM students WHERE id = :s"),
                                    {"s": referrer}).one()
    assert state == "active" and unlocked, "the first friend's week reopened it; the third unlocks it for good"


def test_a_founder_who_brings_three_friends_is_unlocked_too(owner_engine, app_engine):
    """Decision 2026-11-16: the unlock is the reward, and a founder is open for good either way."""
    referrer, code = _referrer(owner_engine, app_engine, billed=False)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET founding = true, state = 'active' WHERE id = :s"), {"s": referrer})
    _activate(owner_engine, app_engine, code, 3)
    assert _months(owner_engine, referrer) == [(0, "paid", "month")]


def test_an_expired_referrer_with_a_counted_friend_is_not_purged(owner_engine, app_engine, billing_engine):
    """Decision 2026-11-14, point 6: kept past the 30 days while they work toward three; one with none is purged."""
    held, code = _referrer(owner_engine, app_engine, billed=False)
    gone, _ = _referrer(owner_engine, app_engine, billed=False)
    _activate(owner_engine, app_engine, code, 1)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired', expires_on = current_date - 40 WHERE id = ANY(:s)"),
                  {"s": [held, gone]})
    billing.expire_and_purge(billing_engine)
    with owner_engine.connect() as c:
        left = set(c.execute(text("SELECT id FROM students WHERE id = ANY(:s)"), {"s": [held, gone]}).scalars())
    assert left == {held}


def test_a_friend_who_proves_a_token_after_the_extension_is_counted(owner_engine, app_engine):
    """Codex pass 2: an extension-linked friend already had both milestones when they proved a token, so nothing
    tried the activation again. Every link tries it."""
    referrer, code = _referrer(owner_engine, app_engine)
    _activate(owner_engine, app_engine, code, 2)
    friend, _ = _friend(owner_engine, app_engine, code, proved=False)
    assert billing.record_activation(app_engine, friend) is False
    with owner_engine.begin() as c:     # the token link stores the proved login (canvas_link.link_canvas)
        c.execute(text("UPDATE student_secrets SET canvas_token = 'sealed' WHERE student_id = :s"), {"s": friend})
    billing.canvas_linked(app_engine, friend)
    assert _months(owner_engine, referrer) == [(0, "owed", "month")]


def test_a_purge_waits_for_a_first_count_and_then_keeps_the_referrer(owner_engine, app_engine, billing_engine):
    """Codex pass 2: the purge's snapshot missed a first count still being committed. Both take the referrer's lock."""
    import threading
    referrer, code = _referrer(owner_engine, app_engine, billed=False)
    friend, _ = _friend(owner_engine, app_engine, code)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired', expires_on = current_date - 40 WHERE id = :s"),
                  {"s": referrer})
    counted, release, got = threading.Event(), threading.Event(), {}

    def count():
        with student_scope(app_engine, friend) as c:
            got["counted"] = c.execute(text("SELECT record_activation()")).scalar()
            counted.set()
            release.wait(10)

    a = threading.Thread(target=count)
    a.start()
    assert counted.wait(10)
    b = threading.Thread(target=lambda: got.setdefault("purged", billing.expire_and_purge(billing_engine)))
    b.start()
    b.join(1.0)
    assert b.is_alive(), "the purge waits on the referrer's lock"
    release.set()
    a.join(10)
    b.join(10)
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM students WHERE id = :s"), {"s": referrer}).scalar() == 1
    assert got["counted"] is True


def test_a_referrer_who_never_proved_a_canvas_login_earns_nothing(owner_engine, app_engine):
    """Codex pass 3: an unlinked referrer let one person count their own login on a second account."""
    sid = _student(owner_engine, f"u{uuid.uuid4().hex[:6]}@mail.example")
    code = billing.referral_code(app_engine, sid)
    friend, _ = _friend(owner_engine, app_engine, code)
    assert billing.record_activation(app_engine, friend) is False


def test_a_month_the_moment_could_not_give_is_given_by_the_night(owner_engine, app_engine, billing_engine,
                                                                  monkeypatch):
    """The month is given in its own transaction after the friend's (Codex pass 3: inside it, two students who
    referred each other could deadlock and lose a submission). One not given then is given before the night's expiry."""
    referrer, code = _referrer(owner_engine, app_engine, billed=False)
    real = billing.give_months
    monkeypatch.setattr(billing, "give_months", lambda engine, sid=None: 0)
    _activate(owner_engine, app_engine, code, 3)
    assert _months(owner_engine, referrer) == [(0, "owed", "month")]
    monkeypatch.setattr(billing, "give_months", real)
    billing.expire_and_purge(billing_engine)
    assert _months(owner_engine, referrer) == [(0, "paid", "month")]


def _link(app_engine, owner_engine, sid, canvas_user):
    """A token link proving `canvas_user` at the first university, as canvas_link.link_canvas runs it."""
    import base64
    import os
    from studybuddy_server import crypto
    from studybuddy_server.canvas_link import link_canvas
    with owner_engine.connect() as c:
        slug = c.execute(text("SELECT slug FROM universities WHERE id = :u"), {"u": _uni(owner_engine)}).scalar_one()
    keys = crypto.MasterKeys.from_env("k1:" + base64.b64encode(os.urandom(32)).decode())
    return link_canvas(app_engine, keys, sid, slug, "1~abc", prove=lambda o, t: str(canvas_user))


def test_a_referrer_with_counted_friends_keeps_their_canvas_login(owner_engine, app_engine):
    """Codex pass 4: a referrer relinked onto a login already counted as their friend. Counted logins are pinned."""
    from studybuddy_server.canvas_link import LinkError
    referrer, code = _referrer(owner_engine, app_engine)
    with owner_engine.connect() as c:
        mine = c.execute(text("SELECT canvas_user_id FROM student_secrets WHERE student_id = :s"),
                         {"s": referrer}).scalar_one()
    friend, _ = _friend(owner_engine, app_engine, code, canvas_user=70001)
    assert billing.record_activation(app_engine, friend) is True
    with pytest.raises(LinkError):
        _link(app_engine, owner_engine, referrer, 70001)        # the friend's login
    with pytest.raises(LinkError):
        _link(app_engine, owner_engine, referrer, 70002)        # any other login
    _link(app_engine, owner_engine, referrer, mine)             # their own, again


def test_a_counted_friends_login_is_theirs_until_the_account_is_gone(owner_engine, app_engine):
    from studybuddy_server.canvas_link import LinkError
    referrer, code = _referrer(owner_engine, app_engine)
    friend, _ = _friend(owner_engine, app_engine, code, canvas_user=70011)
    assert billing.record_activation(app_engine, friend) is True
    other = _student(owner_engine, f"o{uuid.uuid4().hex[:6]}@mail.example")
    with pytest.raises(LinkError):
        _link(app_engine, owner_engine, other, 70011)
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM students WHERE id = :s"), {"s": friend})
    _link(app_engine, owner_engine, other, 70011)                # released, and never counted again


def test_friends_who_finished_first_count_when_the_referrer_links_canvas(owner_engine, app_engine):
    """Codex pass 5: a referrer who shares their link before connecting Canvas left three ready friends uncounted."""
    sid = _student(owner_engine, f"l{uuid.uuid4().hex[:6]}@mail.example")
    code = billing.referral_code(app_engine, sid)
    for _ in range(3):
        f, _ = _friend(owner_engine, app_engine, code)
        assert billing.record_activation(app_engine, f) is False, "the referrer has no proved login yet"
    _canvas(owner_engine, sid, 70101, _uni(owner_engine))
    billing.canvas_linked(app_engine, sid)
    assert _months(owner_engine, sid) == [(0, "paid", "month")], "never billed: given at once"


def test_the_night_counts_friends_the_link_did_not(owner_engine, app_engine, billing_engine):
    sid = _student(owner_engine, f"n{uuid.uuid4().hex[:6]}@mail.example")
    code = billing.referral_code(app_engine, sid)
    for _ in range(3):
        _friend(owner_engine, app_engine, code)
    _canvas(owner_engine, sid, 70102, _uni(owner_engine))      # proved, but no link step ran
    billing.expire_and_purge(billing_engine)
    assert _months(owner_engine, sid) == [(0, "paid", "month")]


def test_a_student_cannot_count_another_referrers_friends(owner_engine, app_engine):
    referrer, code = _referrer(owner_engine, app_engine)
    friend, _ = _friend(owner_engine, app_engine, code)
    stranger, _ = _referrer(owner_engine, app_engine)
    with student_scope(app_engine, stranger) as c:
        assert list(c.execute(text("SELECT * FROM waiting_friends()")).scalars()) == []
        assert c.execute(text("SELECT count_waiting_friend(:f)"), {"f": friend}).scalar() is False
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM referral_activations WHERE referrer = :r"),
                         {"r": referrer}).scalar() == 0


def test_a_chain_counts_whoever_finishes_first(owner_engine, app_engine):
    """Codex pass 6: A refers B, B refers C. C counting first pinned B's login as C's referrer, and that pin then
    refused B as A's friend. A student's own referrer pin is no bar to their being counted."""
    a, code_a = _referrer(owner_engine, app_engine)
    b, _ = _friend(owner_engine, app_engine, code_a, steps=("canvas_linked",))
    code_b = billing.referral_code(app_engine, b)
    c, _ = _friend(owner_engine, app_engine, code_b)
    assert billing.record_activation(app_engine, c) is True          # pins b's login as c's referrer
    _milestones(owner_engine, b, "first_work")
    assert billing.record_activation(app_engine, b) is True


def test_the_night_counts_friends_one_transaction_each(owner_engine, app_engine, billing_engine, monkeypatch):
    """Codex pass 6: one transaction counting several friends held their locks and deadlocked with a friend's submit."""
    sid = _student(owner_engine, f"t{uuid.uuid4().hex[:6]}@mail.example")
    code = billing.referral_code(app_engine, sid)
    for _ in range(2):
        _friend(owner_engine, app_engine, code)
    _canvas(owner_engine, sid, 70103, _uni(owner_engine))
    opened = []
    real = billing.shared_scope

    def counting(engine):
        opened.append(1)
        return real(engine)
    monkeypatch.setattr(billing, "shared_scope", counting)
    assert billing.count_waiting_friends(billing_engine) >= 2
    assert len(opened) >= 3, "one to list, then one per friend"


def test_friends_who_can_never_count_are_not_listed_again(owner_engine, app_engine, billing_engine):
    """Codex pass 7: a creator's friends were tried again at every link and every night, forever."""
    creator, code = _referrer(owner_engine, app_engine)
    assert billing.set_creator(billing_engine, creator, True)
    _friend(owner_engine, app_engine, code)
    with student_scope(app_engine, creator) as c:
        assert list(c.execute(text("SELECT * FROM waiting_friends()")).scalars()) == []
    plain, code2 = _referrer(owner_engine, app_engine)
    ready, _ = _friend(owner_engine, app_engine, code2)
    with student_scope(app_engine, plain) as c:
        assert list(c.execute(text("SELECT * FROM waiting_friends()")).scalars()) == [ready]


def test_a_failed_count_of_waiting_friends_does_not_fail_the_link(owner_engine, app_engine, monkeypatch):
    sid, _ = _referrer(owner_engine, app_engine)

    def boom(*a, **k):
        raise RuntimeError("the database blinked")
    monkeypatch.setattr(billing, "count_waiting_friends", boom)
    billing.canvas_linked(app_engine, sid)
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM milestones WHERE student_id = :s AND name = 'canvas_linked'"),
                         {"s": sid}).scalar() == 1
