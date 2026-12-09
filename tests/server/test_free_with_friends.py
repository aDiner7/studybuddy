"""StudyBuddy is free: 7 days, then three activated friends keep it free (decision 2026-11-16). A friend proves who
they are with a Canvas login StudyBuddy proved with a token, or with the school email Google verified at sign-in; each
counts once, ever. The third counted friend unlocks the referrer with no end date: expiry and purge pass over them."""
import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import text

from studybuddy_server import billing
from tests.server.test_activations import MADE, _canvas, _gone, _milestones, _months, _student, _uni  # noqa: F401


def _school(owner_engine, app_engine, code=None, email=None, canvas_user=None, proved=False,
            steps=("canvas_linked", "first_work")):
    """A student signed in on `email` (a fresh school address unless named), referred by `code` when given, with
    Canvas linked by the extension (unchecked) unless `proved`."""
    sid = _student(owner_engine, email or f"s{uuid.uuid4().hex[:8]}@mail.yu.edu")
    if code:
        assert billing.set_referrer(app_engine, sid, code)
    _canvas(owner_engine, sid, canvas_user or uuid.uuid4().int % 10**9, _uni(owner_engine), proved)
    _milestones(owner_engine, sid, *steps)
    return sid


def _state(owner_engine, sid):
    with owner_engine.connect() as c:
        return c.execute(text("SELECT state, expires_on, unlocked_at IS NOT NULL FROM students WHERE id = :s"),
                         {"s": sid}).one()


@pytest.mark.parametrize("raw,want", [
    ("A.B+studybuddy@Mail.YU.edu", "a.b@mail.yu.edu"),
    ("x@miami.edu", "x@miami.edu"),
    ("x@gmail.com", None),
    ("x@edu", None),
    ("x@yu.edu.evil.com", None),
    ("a@b@yu.edu", None),
    (None, None),
])
def test_a_school_email_is_a_verified_edu_address_normalised(owner_engine, raw, want):
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT school_email(:e)"), {"e": raw}).scalar() == want


def test_an_extension_friend_with_a_school_email_counts(owner_engine, app_engine):
    """The loosening Ari asked for: a Miami student with no token counts on the address Google verified."""
    referrer = _school(owner_engine, app_engine, proved=True)
    code = billing.referral_code(app_engine, referrer)
    friend = _school(owner_engine, app_engine, code)
    assert billing.record_activation(app_engine, friend) is True


def test_a_friend_with_neither_proof_counts_for_nothing(owner_engine, app_engine):
    referrer = _school(owner_engine, app_engine, proved=True)
    code = billing.referral_code(app_engine, referrer)
    friend = _school(owner_engine, app_engine, code, email=f"g{uuid.uuid4().hex[:8]}@gmail.com")
    assert billing.record_activation(app_engine, friend) is False


def test_a_school_email_counts_once_ever(owner_engine, app_engine):
    referrer = _school(owner_engine, app_engine, proved=True)
    code = billing.referral_code(app_engine, referrer)
    address = f"twice{uuid.uuid4().hex[:6]}@mail.yu.edu"
    first = _school(owner_engine, app_engine, code, email=address)
    assert billing.record_activation(app_engine, first) is True
    again = _school(owner_engine, app_engine, code, email=address.replace("@", "+2@").upper())
    assert billing.record_activation(app_engine, again) is False, "the same address, a +tag and capitals"
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM students WHERE id = :s"), {"s": first})
    third = _school(owner_engine, app_engine, code, email=address)
    assert billing.record_activation(app_engine, third) is False, "once ever: not again after the account is gone"


def test_a_friend_on_the_referrers_own_address_or_login_counts_for_nothing(owner_engine, app_engine):
    address = f"me{uuid.uuid4().hex[:6]}@mail.yu.edu"
    referrer = _school(owner_engine, app_engine, email=address, canvas_user=81818)
    code = billing.referral_code(app_engine, referrer)
    same_mail = _school(owner_engine, app_engine, code, email=address.replace("@", "+alt@"))
    assert billing.record_activation(app_engine, same_mail) is False
    same_login = _school(owner_engine, app_engine, code, canvas_user=81818)
    assert billing.record_activation(app_engine, same_login) is False, "even a login the extension only named"


def test_an_extension_login_already_counted_refuses_another_account(owner_engine, app_engine):
    """A login a token proved and counted cannot be named again by the extension on a second school address."""
    referrer = _school(owner_engine, app_engine, proved=True)
    code = billing.referral_code(app_engine, referrer)
    first = _school(owner_engine, app_engine, code, canvas_user=72727, proved=True,
                    email=f"t{uuid.uuid4().hex[:6]}@mail.example")
    assert billing.record_activation(app_engine, first) is True
    second = _school(owner_engine, app_engine, code, canvas_user=72727)
    assert billing.record_activation(app_engine, second) is False


def test_a_referrer_proved_only_by_school_email_earns(owner_engine, app_engine):
    referrer = _school(owner_engine, app_engine)                  # extension only, school address
    code = billing.referral_code(app_engine, referrer)
    for _ in range(3):
        assert billing.record_activation(app_engine, _school(owner_engine, app_engine, code)) is True
    assert _state(owner_engine, referrer)[2] is True


def test_three_friends_unlock_studybuddy_for_good_and_reopen_it(owner_engine, app_engine, billing_engine):
    referrer = _school(owner_engine, app_engine, proved=True)
    code = billing.referral_code(app_engine, referrer)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired', expires_on = current_date - 5 WHERE id = :s"),
                  {"s": referrer})
    for _ in range(2):
        billing.record_activation(app_engine, _school(owner_engine, app_engine, code))
    # Each friend buys a week (decision 2026-11-19): two reopen it for two weeks, not for good.
    assert _state(owner_engine, referrer) == ("active", date.today() + timedelta(days=14), False)
    billing.record_activation(app_engine, _school(owner_engine, app_engine, code))
    state, ends, unlocked = _state(owner_engine, referrer)
    assert state == "active" and unlocked is True
    assert _months(owner_engine, referrer) == [(0, "paid", "month")], "the unlock is the reward"
    # Long past the date the reopening wrote: the night neither expires nor purges an unlocked account.
    billing.expire_and_purge(billing_engine, ends + timedelta(days=60))
    assert _state(owner_engine, referrer)[:1] == ("active",)


def test_a_subscribed_referrer_is_unlocked_and_keeps_their_owed_credit(owner_engine, app_engine):
    """No money moves at an unlock, so a Stripe customer is unlocked too; their owed month stays for Approve."""
    referrer = _school(owner_engine, app_engine, proved=True)
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO stripe_customers (customer, student_id) VALUES (:c, :s)"),
                  {"c": "cus_" + uuid.uuid4().hex[:12], "s": referrer})
    code = billing.referral_code(app_engine, referrer)
    for _ in range(3):
        billing.record_activation(app_engine, _school(owner_engine, app_engine, code))
    assert _state(owner_engine, referrer)[2] is True
    assert _months(owner_engine, referrer) == [(0, "owed", "month")]


def test_referrers_already_counted_three_are_unlocked_by_the_night(owner_engine, app_engine, billing_engine):
    """0173 counted three for some referrers before the unlock existed: the night's pass unlocks them."""
    referrer = _school(owner_engine, app_engine, proved=True)
    code = billing.referral_code(app_engine, referrer)
    real = billing.give_months
    billing.give_months = lambda engine, sid=None: 0
    try:
        for _ in range(3):
            billing.record_activation(app_engine, _school(owner_engine, app_engine, code))
    finally:
        billing.give_months = real
    assert _state(owner_engine, referrer)[2] is False
    billing.expire_and_purge(billing_engine)
    assert _state(owner_engine, referrer)[2] is True


def test_a_locked_trial_still_expires(owner_engine, app_engine, billing_engine):
    sid = _school(owner_engine, app_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'active', expires_on = :d WHERE id = :s"),
                  {"d": date.today() - timedelta(days=1), "s": sid})
    billing.expire_and_purge(billing_engine)
    assert _state(owner_engine, sid)[0] == "expired"


def test_the_waiting_friends_include_school_email_friends(owner_engine, app_engine):
    from studybuddy_server.db import student_scope
    referrer = _school(owner_engine, app_engine, proved=True)
    code = billing.referral_code(app_engine, referrer)
    friend = _school(owner_engine, app_engine, code)
    with student_scope(app_engine, referrer) as c:
        assert list(c.execute(text("SELECT * FROM waiting_friends()")).scalars()) == [friend]


def test_a_token_proved_after_an_email_count_cannot_count_again(owner_engine, app_engine):
    """Codex pass 1: the proof gained after counting is added to the friend's row, so a second account on it
    (with no school address) is refused."""
    referrer = _school(owner_engine, app_engine, proved=True)
    code = billing.referral_code(app_engine, referrer)
    first = _school(owner_engine, app_engine, code, canvas_user=63636)
    assert billing.record_activation(app_engine, first) is True
    with owner_engine.begin() as c:
        c.execute(text("UPDATE student_secrets SET canvas_token = 'sealed', canvas_user_id = 64646 WHERE student_id = :s"),
                  {"s": first})
    billing.canvas_linked(app_engine, first)                       # the link step tries the count again
    with owner_engine.connect() as c:
        held = set(c.execute(text("SELECT split_part(ident, ':', 2) FROM student_identities "
                                  "WHERE holder = :f AND kind = 'canvas' AND counted"), {"f": first}).scalars())
    assert held == {"63636", "64646"}
    second = _school(owner_engine, app_engine, code, canvas_user=64646, proved=True,
                     email=f"g{uuid.uuid4().hex[:6]}@mail.example")
    assert billing.record_activation(app_engine, second) is False


def test_one_extension_login_with_two_school_addresses_counts_once(owner_engine, app_engine):
    """Security review 2026-11-16: the login the extension names is kept, and no second friend counts on it."""
    referrer = _school(owner_engine, app_engine, proved=True)
    code = billing.referral_code(app_engine, referrer)
    first = _school(owner_engine, app_engine, code, canvas_user=65656)
    assert billing.record_activation(app_engine, first) is True
    alumni = _school(owner_engine, app_engine, code, canvas_user=65656, email=f"a{uuid.uuid4().hex[:6]}@alumni.yu.edu")
    assert billing.record_activation(app_engine, alumni) is False


def test_an_email_only_referrer_at_the_friends_school_still_lists_the_friend(owner_engine, app_engine):
    """Codex pass 1: the referrer's NULL Canvas login made the self-check NULL, and the night skipped the friend."""
    from studybuddy_server.db import student_scope
    referrer = _student(owner_engine, f"r{uuid.uuid4().hex[:8]}@mail.yu.edu")
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET university_id = :u WHERE id = :s"), {"u": _uni(owner_engine), "s": referrer})
    code = billing.referral_code(app_engine, referrer)
    friend = _school(owner_engine, app_engine, code)
    with student_scope(app_engine, referrer) as c:
        assert list(c.execute(text("SELECT * FROM waiting_friends()")).scalars()) == [friend]
    assert billing.count_waiting_friends(app_engine, referrer) == 1


def _fresh_db(pg_cluster):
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
    return create_engine(url), cfg


def test_the_upgrade_records_every_proof_0173_friends_and_referrers_hold(pg_cluster):
    """Codex passes 1-2: 0173's friends' school addresses and logins go into the identity list, flagged, even for a
    friend whose account is gone; a downgrade refuses rather than drop them."""
    from alembic import command
    owner, cfg = _fresh_db(pg_cluster)
    command.downgrade(cfg, "0176")
    with owner.begin() as c:
        uni = c.execute(text("SELECT id FROM universities LIMIT 1")).scalar_one()
        ids = [c.execute(text("INSERT INTO students (google_sub, email, name) VALUES (:g, :e, 'x') RETURNING id"),
                         {"g": uuid.uuid4().hex, "e": e}).scalar_one() for e in ("Ref@yu.edu", "Pal+x@Mail.YU.edu")]
        c.execute(text("INSERT INTO referral_activations (friend, referrer, university_id, canvas_user_id, "
                       "referrer_university_id, referrer_canvas_user_id) VALUES (:f, :r, :u, 7, :u, 8), "
                       "(NULL, :r, :u, 9, :u, 8)"), {"f": ids[1], "r": ids[0], "u": uni})
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        rows = {(r.holder, r.kind, r.ident, r.counted, r.pinned) for r in c.execute(text(
            "SELECT holder, kind, ident, counted, pinned FROM student_identities"))}
    assert (ids[1], "email", "pal@mail.yu.edu", True, False) in rows
    assert (ids[1], "canvas", f"{uni}:7", True, False) in rows
    assert (None, "canvas", f"{uni}:9", True, False) in rows, "a deleted friend's login is still held"
    assert (ids[0], "email", "ref@yu.edu", False, True) in rows and (ids[0], "canvas", f"{uni}:8", False, True) in rows
    with pytest.raises(Exception, match="downgrading would lose them"):
        command.downgrade(cfg, "0176")
    owner.dispose()


def test_every_login_a_counted_friend_ever_proves_is_held(owner_engine, app_engine):
    """Codex pass 2, finding 1: a counted friend who proved Y then Z left Z free for another account."""
    referrer = _school(owner_engine, app_engine, proved=True)
    code = billing.referral_code(app_engine, referrer)
    friend = _school(owner_engine, app_engine, code, canvas_user=66001)
    assert billing.record_activation(app_engine, friend) is True
    for login in (66002, 66003):
        with owner_engine.begin() as c:
            c.execute(text("UPDATE student_secrets SET canvas_token = 'sealed', canvas_user_id = :c WHERE student_id = :s"),
                      {"c": login, "s": friend})
    for login in (66001, 66002, 66003):
        other = _school(owner_engine, app_engine, code, canvas_user=login, proved=True,
                        email=f"g{uuid.uuid4().hex[:6]}@mail.example")
        assert billing.record_activation(app_engine, other) is False, login


def test_a_login_a_referrer_proves_after_counting_is_held_at_once(owner_engine, app_engine):
    """Codex pass 2, finding 2: an email-only referrer's later token was free until another friend of theirs counted."""
    referrer = _student(owner_engine, f"r{uuid.uuid4().hex[:8]}@mail.yu.edu")
    code = billing.referral_code(app_engine, referrer)
    assert billing.record_activation(app_engine, _school(owner_engine, app_engine, code)) is True
    _canvas(owner_engine, referrer, 67001, _uni(owner_engine), proved=True)
    elsewhere = _school(owner_engine, app_engine, proved=True)
    code2 = billing.referral_code(app_engine, elsewhere)
    same = _school(owner_engine, app_engine, code2, canvas_user=67001, proved=True,
                   email=f"g{uuid.uuid4().hex[:6]}@mail.example")
    assert billing.record_activation(app_engine, same) is False


def test_two_accounts_on_one_login_counting_at_once_count_once(owner_engine, app_engine):
    """Codex pass 2, finding 3: different referrers' locks let both pass the check before either inserted."""
    import threading
    from studybuddy_server.db import student_scope
    refs = [_school(owner_engine, app_engine, proved=True) for _ in range(2)]
    pair = [_school(owner_engine, app_engine, billing.referral_code(app_engine, r), canvas_user=68001) for r in refs]
    counted, release, got = threading.Event(), threading.Event(), {}

    def first():
        with student_scope(app_engine, pair[0]) as c:
            got["a"] = c.execute(text("SELECT record_activation()")).scalar()
            counted.set()
            release.wait(10)

    a = threading.Thread(target=first)
    a.start()
    assert counted.wait(10)
    b = threading.Thread(target=lambda: got.setdefault("b", billing.record_activation(app_engine, pair[1])))
    b.start()
    b.join(1.0)
    assert b.is_alive(), "the second waits on the shared login"
    release.set()
    a.join(10)
    b.join(10)
    assert got == {"a": True, "b": False}


def test_a_deleted_account_keeps_only_the_identities_the_rule_needs(owner_engine, app_engine):
    """Security review and Codex pass 3: identities of an account that never counted go with it; a counted friend's
    and a pinned referrer's stay, with no account named."""
    referrer = _school(owner_engine, app_engine, proved=True)
    code = billing.referral_code(app_engine, referrer)
    friend = _school(owner_engine, app_engine, code)
    assert billing.record_activation(app_engine, friend) is True
    bystander = _school(owner_engine, app_engine)
    with owner_engine.begin() as c:
        mine = {(r.kind, r.ident) for r in c.execute(text(
            "SELECT kind, ident FROM student_identities WHERE holder = :s"), {"s": friend})}
        c.execute(text("DELETE FROM students WHERE id = ANY(:s)"), {"s": [friend, bystander]})
        named = c.execute(text("SELECT count(*) FROM student_identities WHERE holder = ANY(:s)"),
                          {"s": [friend, bystander]}).scalar()
        kept = {(r.kind, r.ident) for r in c.execute(text(
            "SELECT kind, ident FROM student_identities WHERE holder IS NULL AND counted"))}
    assert named == 0, "no row names a deleted account, and the bystander's are gone"
    assert len(mine) == 2 and mine <= kept, "the counted friend's email and login stay"


def test_a_new_school_records_only_the_login_linked_there(owner_engine, app_engine):
    """Codex pass 3: link_canvas moves the school before the Canvas user, so the students trigger recorded the new
    school with the old user number, an identity nobody held."""
    sid = _school(owner_engine, app_engine, canvas_user=69001)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET university_id = :u WHERE id = :s"), {"u": _uni(owner_engine, 1), "s": sid})
        c.execute(text("UPDATE student_secrets SET canvas_user_id = 69002 WHERE student_id = :s"), {"s": sid})
        held = set(c.execute(text("SELECT ident FROM student_identities WHERE holder = :s AND kind = 'canvas'"),
                             {"s": sid}).scalars())
    assert held == {f"{_uni(owner_engine)}:69001", f"{_uni(owner_engine, 1)}:69002"}


def test_the_privacy_page_says_what_referrals_keep_after_deletion():
    from studybuddy_server import legal
    page = " ".join(legal.privacy_html("help@studybuddy.example").split())
    assert "counted toward someone's free StudyBuddy" in page and "counts once" in page


def test_a_stale_flag_does_not_lose_a_counted_friends_identity_at_deletion(owner_engine, app_engine):
    """Codex pass 4: deletion decides from the ledger, before the foreign key clears it, not from the flags."""
    referrer = _school(owner_engine, app_engine, proved=True)
    friend = _school(owner_engine, app_engine, billing.referral_code(app_engine, referrer))
    assert billing.record_activation(app_engine, friend) is True
    with owner_engine.begin() as c:
        mine = {r.ident for r in c.execute(text("SELECT ident FROM student_identities WHERE holder = :s"), {"s": friend})}
        c.execute(text("UPDATE student_identities SET counted = false WHERE holder = :s"), {"s": friend})   # stale
        c.execute(text("DELETE FROM students WHERE id = :s"), {"s": friend})
        kept = set(c.execute(text("SELECT ident FROM student_identities WHERE holder IS NULL AND counted")).scalars())
    assert mine and mine <= kept
