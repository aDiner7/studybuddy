"""Creators earn cash on paying students, and nothing before (decision 2026-11-10, migration 0170): $3 at a referred
student's first counted charge, $1 at counted charges 2 to 12, each payable 14 days on and reversed by a refund or
dispute on its own invoice."""
import threading
import uuid
from datetime import date, timedelta

from sqlalchemy import text

from studybuddy_server import billing, stripe_api
from tests.server.test_billing import _earned_before, _event, _free, _invoice, _student, _trial
from tests.server.test_referrals import _pair, _rows


def _creator(owner_engine, app_engine, billing_engine):
    referrer, code, email, friend = _pair(owner_engine, app_engine)
    assert billing.set_creator(billing_engine, referrer, True)
    return referrer, code, email, friend


def _open(billing_engine, email, code, invoice=None, discount=0):
    ev = _event(email, code=code, amount=799)
    ev["data"]["object"].update({"invoice": invoice or "in_" + uuid.uuid4().hex[:10],
                                 "total_details": {"amount_discount": discount}})
    return billing.handle_event(billing_engine, ev, "plink_first")


def _renew(billing_engine, email, days, invoice=None, amount=799, discount=0):
    ev = _invoice(email, date.today() + timedelta(days=days), invoice=invoice, amount=amount)
    if discount:
        ev["data"]["object"]["total_discount_amounts"] = [{"amount": discount}]
    return billing.handle_event(billing_engine, ev, "plink_first")


def _refund(billing_engine, invoice, amount=799, invoice_for=None, full=True):
    ev = {"type": "charge.refunded", "data": {"object": {
        "id": "ch_" + uuid.uuid4().hex[:8], "refunded": full, "amount_refunded": amount, "currency": "usd",
        "invoice": invoice}}}
    return billing.handle_event(billing_engine, ev, "plink_first", invoice_for)


def _cash(owner_engine, referrer):
    with owner_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT stage, amount_cents, status, invoice FROM referrals WHERE student_id = :s ORDER BY created_at, stage"),
            {"s": referrer})]


def _age(owner_engine, referrer, days):
    with owner_engine.begin() as c:
        c.execute(text("UPDATE referrals SET created_at = created_at - make_interval(days => :d) WHERE student_id = :s"),
                  {"d": days, "s": referrer})


def test_a_creator_earns_three_then_one_for_twelve_charges(owner_engine, app_engine, billing_engine):
    referrer, code, email, _ = _creator(owner_engine, app_engine, billing_engine)
    _open(billing_engine, email, code)
    for n in range(1, 13):
        _renew(billing_engine, email, 31 * n + 30)
    rows = _rows(owner_engine, referrer)
    assert [r[0] for r in rows] == list(range(1, 13)), "one reward per counted charge, none for the 13th"
    assert rows[0] == (1, 300, "owed", "cash") and all(r[1:] == (100, "owed", "cash") for r in rows[1:])
    assert sum(r[1] for r in rows) == 1400


def test_trial_promo_zero_and_discounted_charges_earn_nothing_and_use_no_stage(owner_engine, app_engine, billing_engine):
    referrer, code, email, _ = _creator(owner_engine, app_engine, billing_engine)
    assert billing.handle_event(billing_engine, _trial(email, code=code), "plink_first").kind == "activated"
    assert _renew(billing_engine, email, 20, amount=0).kind == "ignored"            # a $0 renewal is no payment at all
    assert _renew(billing_engine, email, 40, amount=400, discount=399).kind == "activated", "a discount still grants access"
    assert _rows(owner_engine, referrer) == []
    _renew(billing_engine, email, 70)
    assert _rows(owner_engine, referrer) == [(1, 300, "owed", "cash")], "the first full-price charge is stage 1"
    referrer2, code2, email2, _ = _creator(owner_engine, app_engine, billing_engine)
    assert billing.handle_event(billing_engine, _free(email2, code=code2), "plink_first").kind == "activated"
    assert _open(billing_engine, email2, code2, discount=200).kind == "activated"
    assert _rows(owner_engine, referrer2) == []


def test_a_comp_earns_nothing(owner_engine, app_engine, billing_engine):
    referrer, code, email, friend = _creator(owner_engine, app_engine, billing_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET referred_by = :r WHERE id = :f"), {"r": referrer, "f": friend})
    billing.comp_student(billing_engine, friend, date.today() + timedelta(days=60))
    assert _rows(owner_engine, referrer) == []


def test_a_founder_earns_a_creator_nothing_even_on_a_real_renewal(owner_engine, app_engine, billing_engine):
    referrer, code, email, friend = _creator(owner_engine, app_engine, billing_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET founding = true, referred_by = :r WHERE id = :f"), {"r": referrer, "f": friend})
    assert _renew(billing_engine, email, 40).kind == "activated"
    assert _rows(owner_engine, referrer) == []
    # A creator who is a founder still earns on a friend who is not.
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET founding = true WHERE id = :r"), {"r": referrer})
    other = f"o{uuid.uuid4().hex[:6]}@y.edu"
    _student(owner_engine, other)
    _open(billing_engine, other, code)
    assert _rows(owner_engine, referrer) == [(1, 300, "owed", "cash")]


def test_the_same_invoice_delivered_twice_earns_once(owner_engine, app_engine, billing_engine):
    referrer, code, email, _ = _creator(owner_engine, app_engine, billing_engine)
    _open(billing_engine, email, code)
    _renew(billing_engine, email, 61, invoice="in_twice")
    assert _renew(billing_engine, email, 61, invoice="in_twice").kind == "duplicate"
    assert [r[0] for r in _rows(owner_engine, referrer)] == [1, 2]


def test_a_refund_reverses_its_own_invoice_whatever_else_is_owed(owner_engine, app_engine, billing_engine):
    referrer, code, email, _ = _creator(owner_engine, app_engine, billing_engine)
    _open(billing_engine, email, code, invoice="in_first")
    _renew(billing_engine, email, 61, invoice="in_second")
    # Out of order: the first charge refunded while stage 2 is owed. The $3 goes, the $1 stands.
    assert _refund(billing_engine, "in_first").kind == "refunded"
    assert _cash(owner_engine, referrer) == [(1, 300, "void", "in_first"), (2, 100, "owed", "in_second")]
    _refund(billing_engine, "in_first")                             # sent again
    _refund(billing_engine, "in_first", amount=100, full=False)     # and a later partial on the same invoice
    assert _cash(owner_engine, referrer) == [(1, 300, "void", "in_first"), (2, 100, "owed", "in_second")]


def test_a_partial_refund_reverses_the_whole_reward(owner_engine, app_engine, billing_engine):
    referrer, code, email, _ = _creator(owner_engine, app_engine, billing_engine)
    _open(billing_engine, email, code, invoice="in_part")
    _refund(billing_engine, "in_part", amount=200, full=False)
    _refund(billing_engine, "in_part", amount=100, full=False)
    assert _cash(owner_engine, referrer) == [(1, 300, "void", "in_part")]


def test_a_paid_reward_is_clawed_back_and_nets_at_once(owner_engine, app_engine, billing_engine):
    referrer, code, email, _ = _creator(owner_engine, app_engine, billing_engine)
    _open(billing_engine, email, code, invoice="in_a")
    _age(owner_engine, referrer, 15)
    rid = next(r["referral_id"] for r in billing.owed_referrals(billing_engine) if r["referrer"] == referrer)
    assert billing.mark_paid(billing_engine, rid)
    _refund(billing_engine, "in_a")
    _renew(billing_engine, email, 61, invoice="in_b")
    assert _cash(owner_engine, referrer) == [(1, 300, "paid", "in_a"), (-1, -300, "owed", "in_a"), (2, 100, "owed", "in_b")]
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT reverses FROM referrals WHERE stage = -1 AND student_id = :s"),
                         {"s": referrer}).scalar() == rid
    owed = {r["stage"]: r for r in billing.owed_referrals(billing_engine) if r["referrer"] == referrer}
    assert owed[-1]["payable_at"] is None, "a clawback has no hold"
    payable = [r for r in owed.values() if r["status"] == "owed" and not billing.held(r)]
    assert [r["amount_cents"] for r in payable] == [-300], "the clawback nets now; the new $1 is still held"
    _age(owner_engine, referrer, 15)
    mine = [r for r in billing.owed_referrals(billing_engine) if r["referrer"] == referrer and r["status"] == "owed"]
    assert sum(r["amount_cents"] for r in mine) == -200
    for r in mine:
        assert billing.mark_paid(billing_engine, r["referral_id"])
    assert all(r[2] == "paid" for r in _cash(owner_engine, referrer))


def test_a_reward_is_paid_no_sooner_than_fourteen_days(owner_engine, app_engine, billing_engine):
    referrer, code, email, _ = _creator(owner_engine, app_engine, billing_engine)
    _open(billing_engine, email, code)
    _age(owner_engine, referrer, 13)
    row = next(r for r in billing.owed_referrals(billing_engine) if r["referrer"] == referrer)
    assert billing.held(row)
    assert not billing.mark_paid(billing_engine, row["referral_id"]), "day 13: refused"
    _age(owner_engine, referrer, 1)
    row = next(r for r in billing.owed_referrals(billing_engine) if r["referrer"] == referrer)
    assert not billing.held(row), "day 14: the page, the summary and the payout agree"
    assert billing.mark_paid(billing_engine, row["referral_id"]), "day 14: paid"


def test_a_refund_before_its_payment_leaves_the_reward_born_void(owner_engine, app_engine, billing_engine):
    referrer, code, email, _ = _creator(owner_engine, app_engine, billing_engine)
    _refund(billing_engine, "in_early")
    _open(billing_engine, email, code, invoice="in_early")
    assert _cash(owner_engine, referrer) == [(1, 300, "void", "in_early")]


def test_a_refund_racing_its_payment_ends_in_one_void_reward(owner_engine, app_engine, billing_engine):
    referrer, code, email, _ = _creator(owner_engine, app_engine, billing_engine)
    hold = billing_engine.connect()
    tx = hold.begin()
    hold.execute(text("SELECT reverse_invoice('in_race')"))           # holds the invoice lock, pending kept
    done = []
    t = threading.Thread(target=lambda: done.append(_open(billing_engine, email, code, invoice="in_race")))
    t.start()
    t.join(1.0)
    assert t.is_alive(), "the payment waits on the refund's lock"
    tx.commit()
    hold.close()
    t.join(10)
    assert done and _cash(owner_engine, referrer) == [(1, 300, "void", "in_race")]


def test_a_dispute_and_a_refund_on_one_invoice_reverse_once(owner_engine, app_engine, billing_engine):
    referrer, code, email, _ = _creator(owner_engine, app_engine, billing_engine)
    _open(billing_engine, email, code, invoice="in_disp")
    _age(owner_engine, referrer, 15)
    rid = next(r["referral_id"] for r in billing.owed_referrals(billing_engine) if r["referrer"] == referrer)
    billing.mark_paid(billing_engine, rid)
    asked = []
    dispute = {"type": "charge.dispute.created", "data": {"object": {
        "id": "du_" + uuid.uuid4().hex[:8], "charge": "ch_x", "payment_intent": "pi_disp"}}}
    assert billing.handle_event(billing_engine, dispute, "plink_first",
                                lambda pi: asked.append(pi) or "in_disp").kind == "refunded"
    _refund(billing_engine, "in_disp")
    assert asked == ["pi_disp"]
    assert [r[:3] for r in _cash(owner_engine, referrer)] == [(1, 300, "paid"), (-1, -300, "owed")]
    for r in billing.owed_referrals(billing_engine):     # settled, so the shared ledger's sums stay as other tests expect
        if r["referrer"] == referrer and r["status"] == "owed":
            billing.mark_paid(billing_engine, r["referral_id"])


def test_a_held_payment_claimed_later_keeps_its_invoice_and_discount(owner_engine, app_engine, billing_engine):
    referrer, code, _, _ = _creator(owner_engine, app_engine, billing_engine)
    late = f"l{uuid.uuid4().hex[:6]}@y.edu"
    assert _open(billing_engine, late, code, invoice="in_held").kind == "held"
    assert _renew(billing_engine, late, 61, invoice="in_held2", amount=500, discount=299).kind == "held"
    friend = _student(owner_engine, late)
    assert billing.claim_held(billing_engine, friend, late) == 2
    assert _cash(owner_engine, referrer) == [(1, 300, "owed", "in_held")], "the discounted renewal earns nothing"


def test_stripe_is_asked_only_while_a_creator_or_a_creators_cash_exists(owner_engine):
    """any_creator() gates the Stripe lookup. Checked in one rolled-back transaction: the test database is shared."""
    with owner_engine.connect() as c:
        tx = c.begin()
        c.execute(text("UPDATE students SET creator = false"))
        c.execute(text("DELETE FROM referrals WHERE invoice IS NOT NULL"))
        c.execute(text("DELETE FROM refund_settlements"))
        c.execute(text("DELETE FROM pending_reversals"))
        assert c.execute(text("SELECT any_creator()")).scalar() is False
        sid = c.execute(text("INSERT INTO students (google_sub, email, creator) VALUES (:g, 'c@y.edu', true) "
                             "RETURNING id"), {"g": uuid.uuid4().hex}).scalar_one()
        assert c.execute(text("SELECT any_creator()")).scalar() is True
        c.execute(text("INSERT INTO referrals (student_id, referred_student_id, session_id, stage, kind, amount_cents, "
                       "invoice) VALUES (:s, :s, 'cs_gate', 1, 'cash', 300, 'in_gate')"), {"s": sid})
        c.execute(text("UPDATE students SET creator = false WHERE id = :s"), {"s": sid})
        assert c.execute(text("SELECT any_creator()")).scalar() is True, "a former creator's cash still counts"
        tx.rollback()


def test_the_invoice_lookup_names_its_api_version():
    seen = {}

    class Resp:
        status_code = 200

        def json(self):
            return {"data": [{"invoice": "in_found", "payment": {"type": "payment_intent"}}]}

    class Http:
        def get(self, url, **kw):
            seen.update(url=url, **kw)
            return Resp()

    assert stripe_api.Stripe("rk_test", Http()).invoice_for("pi_abc") == "in_found"
    assert seen["url"].endswith("/invoice_payments")
    assert seen["headers"]["Stripe-Version"] == stripe_api.INVOICE_VERSION == "2025-03-31.basil"
    assert seen["params"]["payment[payment_intent]"] == "pi_abc"


def test_an_admin_makes_a_creator_and_the_payouts_page_shows_the_hold(owner_engine, app_engine, billing_engine,
                                                                       migrated_db):
    from tests.server.test_admin import _act, _admin, _log
    referrer, code, email, _ = _pair(owner_engine, app_engine)
    cl, _ = _admin(migrated_db, app_engine, billing_engine)
    assert "Make a creator" in cl.get(f"/admin/accounts/{referrer}").text
    first = _act(cl, referrer, "creator_on", confirm=False)
    assert "$3" in first.text and not billing.is_creator(billing_engine, referrer), "the first press changes nothing"
    assert _act(cl, referrer, "creator_on").status_code == 303 and billing.is_creator(billing_engine, referrer)
    assert "Stop paying as a creator" in cl.get(f"/admin/accounts/{referrer}").text
    _open(billing_engine, email, code)
    payouts = cl.get("/admin/referrals").text
    assert "held until" in payouts
    assert _act(cl, referrer, "creator_off").status_code == 303 and not billing.is_creator(billing_engine, referrer)
    assert [a for a, _ in _log(billing_engine, referrer)] == ["creator_off", "creator_on"]


def test_the_migration_goes_down_and_up_again(pg_cluster):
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
    command.downgrade(cfg, "0169")
    with create_engine(url).connect() as c:
        assert c.execute(text("SELECT count(*) FROM pg_proc WHERE proname = 'record_payment'")).scalar() == 1
        assert c.execute(text("SELECT pronargs FROM pg_proc WHERE proname = 'record_payment'")).scalar() == 7
    command.upgrade(cfg, "head")


def test_a_refund_still_reverses_after_the_creator_is_switched_off(owner_engine, app_engine, billing_engine):
    referrer, code, email, _ = _creator(owner_engine, app_engine, billing_engine)
    _open(billing_engine, email, code, invoice="in_off")
    billing.set_creator(billing_engine, referrer, False)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET creator = false"))
    _refund(billing_engine, "in_off")
    assert _cash(owner_engine, referrer) == [(1, 300, "void", "in_off")]


def test_a_stripe_failure_moves_nothing_and_the_resend_does_it_all(owner_engine, app_engine, billing_engine):
    import pytest
    referrer, code, email, friend = _pair(owner_engine, app_engine)
    cus = "cus_" + uuid.uuid4().hex[:10]
    billing.handle_event(billing_engine, _event(email, code=code, customer=cus), "plink_first")
    _earned_before(owner_engine, referrer, friend)                  # a month from before 0170: no invoice
    _creator(owner_engine, app_engine, billing_engine)              # some account is a creator, so Stripe is asked
    def down(pi):
        raise stripe_api.StripeError("could not reach Stripe")
    ev = {"type": "charge.refunded", "data": {"object": {
        "id": "ch_" + uuid.uuid4().hex[:8], "refunded": True, "amount_refunded": 1500, "currency": "usd",
        "customer": cus, "payment_intent": "pi_down"}}}
    with pytest.raises(stripe_api.StripeError):
        billing.handle_event(billing_engine, ev, "plink_first", down)
    assert _rows(owner_engine, referrer) == [(1, 1000, "owed", "month")], "nothing moved before Stripe answered"
    billing.handle_event(billing_engine, ev, "plink_first", lambda pi: None)    # the resend: no invoice, 0054's way
    billing.handle_event(billing_engine, ev, "plink_first", lambda pi: None)    # and again: nothing twice
    assert _rows(owner_engine, referrer) == [(1, 1000, "void", "month")]


def test_a_creators_refund_leaves_the_month_earned_before_untouched(owner_engine, app_engine, billing_engine):
    referrer, code, email, friend = _pair(owner_engine, app_engine)
    cus = "cus_" + uuid.uuid4().hex[:10]
    ev = _event(email, code=code, customer=cus, amount=799)
    ev["data"]["object"]["invoice"] = "in_month"
    billing.handle_event(billing_engine, ev, "plink_first")
    _earned_before(owner_engine, referrer, friend, invoice="in_month")   # a plain referrer's month at payment 1
    billing.set_creator(billing_engine, referrer, True)
    renewal = _invoice(email, date.today() + timedelta(days=61), invoice="in_cash", amount=799, customer=cus)
    billing.handle_event(billing_engine, renewal, "plink_first")         # a creator now: cash at payment 2
    refund = {"type": "charge.refunded", "data": {"object": {
        "id": "ch_" + uuid.uuid4().hex[:8], "refunded": True, "amount_refunded": 799, "currency": "usd",
        "customer": cus, "invoice": "in_cash"}}}
    billing.handle_event(billing_engine, refund, "plink_first")
    assert _rows(owner_engine, referrer) == [(1, 1000, "owed", "month"), (2, 100, "void", "cash")]


def test_a_checkout_naming_no_invoice_earns_no_cash(owner_engine, app_engine, billing_engine):
    referrer, code, email, _ = _creator(owner_engine, app_engine, billing_engine)
    ev = _event(email, code=code, amount=799)
    assert billing.handle_event(billing_engine, ev, "plink_first").kind == "activated"
    assert _rows(owner_engine, referrer) == [], "no invoice, nothing a refund could reach"


def test_a_refund_with_no_way_to_ask_stripe_fails_and_comes_again(owner_engine, app_engine, billing_engine):
    import pytest
    referrer, code, email, _ = _creator(owner_engine, app_engine, billing_engine)
    _open(billing_engine, email, code, invoice="in_nokey")
    ev = {"type": "charge.refunded", "data": {"object": {
        "id": "ch_" + uuid.uuid4().hex[:8], "refunded": True, "amount_refunded": 799, "currency": "usd",
        "payment_intent": "pi_nokey"}}}
    with pytest.raises(stripe_api.StripeError):
        billing.handle_event(billing_engine, ev, "plink_first", None)
    assert _cash(owner_engine, referrer) == [(1, 300, "owed", "in_nokey")]
    billing.handle_event(billing_engine, ev, "plink_first", lambda pi: "in_nokey")    # the resend, with a key
    assert _cash(owner_engine, referrer) == [(1, 300, "void", "in_nokey")]



def test_a_month_from_before_0170_is_reversed_by_its_own_refund_and_not_by_a_creators(owner_engine, app_engine,
                                                                                      billing_engine):
    referrer, code, email, friend = _pair(owner_engine, app_engine)
    cus = "cus_" + uuid.uuid4().hex[:10]
    billing.handle_event(billing_engine, _event(email, code=code, customer=cus), "plink_first")
    _earned_before(owner_engine, referrer, friend)                  # a month from before 0170: no invoice
    billing.set_creator(billing_engine, referrer, True)
    renewal = _invoice(email, date.today() + timedelta(days=61), invoice="in_cash2", amount=799, customer=cus)
    billing.handle_event(billing_engine, renewal, "plink_first")

    def refund(invoice):
        return {"type": "charge.refunded", "data": {"object": {
            "id": "ch_" + uuid.uuid4().hex[:8], "refunded": True, "amount_refunded": 799, "currency": "usd",
            "customer": cus, "invoice": invoice}}}
    billing.handle_event(billing_engine, refund("in_cash2"), "plink_first")
    assert _rows(owner_engine, referrer) == [(1, 1000, "owed", "month"), (2, 100, "void", "cash")]
    billing.handle_event(billing_engine, refund(None), "plink_first")    # a refund no invoice can be named for
    assert _rows(owner_engine, referrer) == [(1, 1000, "void", "month"), (2, 100, "void", "cash")]
    billing.handle_event(billing_engine, refund("in_never_paid"), "plink_first")   # an unmatched invoice waits
    assert _rows(owner_engine, referrer) == [(1, 1000, "void", "month"), (2, 100, "void", "cash")]


def test_a_month_keyed_by_invoice_is_reversed_by_that_invoice_alone(owner_engine, app_engine, billing_engine):
    referrer, code, email, friend = _pair(owner_engine, app_engine)
    cus = "cus_" + uuid.uuid4().hex[:10]
    ev = _event(email, code=code, customer=cus, amount=799)
    ev["data"]["object"]["invoice"] = "in_m1"
    billing.handle_event(billing_engine, ev, "plink_first")
    _earned_before(owner_engine, referrer, friend, invoice="in_m1")
    billing.set_creator(billing_engine, referrer, True)
    billing.handle_event(billing_engine, _invoice(email, date.today() + timedelta(days=61), invoice="in_c2", amount=799,
                                                  customer=cus), "plink_first")
    refund = {"type": "charge.refunded", "data": {"object": {
        "id": "ch_" + uuid.uuid4().hex[:8], "refunded": True, "amount_refunded": 799, "currency": "usd",
        "customer": cus, "invoice": "in_m1"}}}
    billing.handle_event(billing_engine, refund, "plink_first")
    assert _rows(owner_engine, referrer) == [(1, 1000, "void", "month"), (2, 100, "owed", "cash")]



def test_a_partial_refund_leaves_an_ordinary_referrers_month_and_a_full_one_takes_it(owner_engine, app_engine,
                                                                                     billing_engine):
    referrer, code, email, friend = _pair(owner_engine, app_engine)
    cus = "cus_" + uuid.uuid4().hex[:10]
    ev = _event(email, code=code, customer=cus, amount=799)
    ev["data"]["object"]["invoice"] = "in_pm"
    billing.handle_event(billing_engine, ev, "plink_first")
    _earned_before(owner_engine, referrer, friend, invoice="in_pm")
    charge = {"id": "ch_" + uuid.uuid4().hex[:8], "refunded": False, "amount_refunded": 300, "currency": "usd",
              "customer": cus, "invoice": "in_pm"}
    billing.handle_event(billing_engine, {"type": "charge.refunded", "data": {"object": charge}}, "plink_first")
    assert _rows(owner_engine, referrer) == [(1, 1000, "owed", "month")], "a partial refund leaves the month"
    charge.update(refunded=True, amount_refunded=799)
    billing.handle_event(billing_engine, {"type": "charge.refunded", "data": {"object": charge}}, "plink_first")
    assert _rows(owner_engine, referrer) == [(1, 1000, "void", "month")]


def test_a_refund_before_its_payment_takes_its_own_reward_and_not_an_older_month(owner_engine, app_engine,
                                                                                 billing_engine):
    referrer, code, email, friend = _pair(owner_engine, app_engine)
    cus = "cus_" + uuid.uuid4().hex[:10]
    billing.handle_event(billing_engine, _event(email, code=code, customer=cus), "plink_first")
    _earned_before(owner_engine, referrer, friend)                  # a month from before 0170: no invoice
    billing.set_creator(billing_engine, referrer, True)
    billing.handle_event(billing_engine, {"type": "charge.refunded", "data": {"object": {
        "id": "ch_" + uuid.uuid4().hex[:8], "refunded": True, "amount_refunded": 799, "currency": "usd",
        "customer": cus, "invoice": "in_late"}}}, "plink_first")
    assert _rows(owner_engine, referrer) == [(1, 1000, "owed", "month")], "an invoice that matches nothing waits"
    billing.handle_event(billing_engine, _invoice(email, date.today() + timedelta(days=61), invoice="in_late",
                                                  amount=799, customer=cus), "plink_first")
    assert _rows(owner_engine, referrer) == [(1, 1000, "owed", "month"), (2, 100, "void", "cash")]


def test_a_refund_settled_the_old_way_is_not_settled_again_by_invoice(owner_engine, app_engine, billing_engine):
    """A refund's first delivery went 0054's way (no invoice could be named then); once the late payment makes an
    invoice-keyed reward, the same charge's refund delivered again reverses nothing more (Codex pass 6). The global
    gate is not flipped here, the test database being shared: the first delivery names no invoice instead."""
    referrer, code, email, friend = _pair(owner_engine, app_engine)
    cus = "cus_" + uuid.uuid4().hex[:10]
    billing.handle_event(billing_engine, _event(email, code=code, customer=cus), "plink_first")
    _earned_before(owner_engine, referrer, friend)                  # a month from before 0170: no invoice
    charge = {"id": "ch_" + uuid.uuid4().hex[:8], "refunded": True, "amount_refunded": 799, "currency": "usd",
              "customer": cus}
    billing.handle_event(billing_engine, {"type": "charge.refunded", "data": {"object": dict(charge)}}, "plink_first")
    assert _rows(owner_engine, referrer) == [(1, 1000, "void", "month")]
    for days in (61, 92):
        billing.handle_event(billing_engine, _invoice(email, date.today() + timedelta(days=days), amount=799,
                                                      customer=cus,
                                                      invoice="in_third" if days == 92 else None), "plink_first")
    _earned_before(owner_engine, referrer, friend, stage=3, invoice="in_third")   # the third payment's month, as it was
    again = {**charge, "invoice": "in_third"}
    billing.handle_event(billing_engine, {"type": "charge.refunded", "data": {"object": again}}, "plink_first")
    assert _rows(owner_engine, referrer) == [(1, 1000, "void", "month"), (3, 1000, "owed", "month")]


def test_a_refund_the_old_way_that_took_nothing_does_not_close_the_charge(owner_engine, app_engine, billing_engine):
    """0054's way found nothing to take (the payment was late); a later delivery naming the invoice still reverses
    the reward that payment made (Codex pass 7)."""
    referrer, code, email, friend = _pair(owner_engine, app_engine)
    cus = "cus_" + uuid.uuid4().hex[:10]
    billing.handle_event(billing_engine, _trial(email, code=code, customer=cus), "plink_first")   # customer linked
    charge = {"id": "ch_" + uuid.uuid4().hex[:8], "refunded": True, "amount_refunded": 799, "currency": "usd",
              "customer": cus}
    billing.handle_event(billing_engine, {"type": "charge.refunded", "data": {"object": dict(charge)}}, "plink_first")
    assert _rows(owner_engine, referrer) == []
    billing.handle_event(billing_engine, _invoice(email, date.today() + timedelta(days=40), amount=799, customer=cus,
                                                  invoice="in_lateone"), "plink_first")
    _earned_before(owner_engine, referrer, friend, invoice="in_lateone")    # the month that late payment made, as it was
    assert _rows(owner_engine, referrer) == [(1, 1000, "owed", "month")]
    billing.handle_event(billing_engine, {"type": "charge.refunded", "data": {"object": {**charge, "invoice": "in_lateone"}}},
                         "plink_first")
    assert _rows(owner_engine, referrer) == [(1, 1000, "void", "month")]


def test_a_duplicate_refund_waits_on_the_first_and_then_does_nothing(owner_engine, app_engine, billing_engine):
    referrer, code, email, friend = _pair(owner_engine, app_engine)
    cus = "cus_" + uuid.uuid4().hex[:10]
    billing.handle_event(billing_engine, _event(email, code=code, customer=cus), "plink_first")
    _earned_before(owner_engine, referrer, friend)                  # a month from before 0170: no invoice
    ch = "ch_" + uuid.uuid4().hex[:8]
    hold = billing_engine.connect()
    tx = hold.begin()
    hold.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('studybuddy.refund:' || :ch, 0))"), {"ch": ch})
    refund = {"type": "charge.refunded", "data": {"object": {
        "id": ch, "refunded": True, "amount_refunded": 799, "currency": "usd", "customer": cus}}}
    t = threading.Thread(target=lambda: billing.handle_event(billing_engine, refund, "plink_first"))
    t.start()
    t.join(1.0)
    assert t.is_alive(), "the second delivery waits on the charge's lock"
    hold.execute(text("SELECT settle_refund(:ch, 'legacy')"), {"ch": ch})     # as if the first had taken a reward
    tx.commit()
    hold.close()
    t.join(10)
    assert _rows(owner_engine, referrer) == [(1, 1000, "owed", "month")], "settled: the duplicate takes nothing"


def test_a_refund_left_waiting_on_its_invoice_never_goes_the_old_way_later(owner_engine, app_engine, billing_engine):
    """Codex pass 8: an early refund leaves a pending reversal; if a later delivery could name no invoice (the last
    creator switched off), it must not take 0054's way as well. The second delivery names no invoice here instead of
    flipping the shared gate."""
    referrer, code, email, friend = _pair(owner_engine, app_engine)
    cus = "cus_" + uuid.uuid4().hex[:10]
    billing.handle_event(billing_engine, _event(email, code=code, customer=cus), "plink_first")
    _earned_before(owner_engine, referrer, friend)                  # a month from before 0170: no invoice
    charge = {"id": "ch_" + uuid.uuid4().hex[:8], "refunded": True, "amount_refunded": 799, "currency": "usd",
              "customer": cus}
    billing.handle_event(billing_engine, {"type": "charge.refunded", "data": {"object": {**charge, "invoice": "in_wait"}}},
                         "plink_first")
    billing.handle_event(billing_engine, {"type": "charge.refunded", "data": {"object": dict(charge)}}, "plink_first")
    assert _rows(owner_engine, referrer) == [(1, 1000, "owed", "month")], "the old month stays"
    billing.handle_event(billing_engine, _invoice(email, date.today() + timedelta(days=40), amount=799, customer=cus,
                                                  invoice="in_wait"), "plink_first")
    assert _rows(owner_engine, referrer) == [(1, 1000, "owed", "month")], "the second paid charge earns no month"
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT invoice FROM pending_reversals WHERE invoice = 'in_wait'")).scalar() == "in_wait"


def test_a_partial_then_full_refund_before_the_payment_is_kept_whole(owner_engine, app_engine, billing_engine):
    """Codex pass 9: a partial refund leaves a partial pending reversal; the full refund later must make it whole,
    whatever the creator gate says, since the event names its invoice."""
    referrer, code, email, _ = _pair(owner_engine, app_engine)
    charge = {"id": "ch_" + uuid.uuid4().hex[:8], "refunded": False, "amount_refunded": 200, "currency": "usd",
              "invoice": "in_pf"}
    billing.handle_event(billing_engine, {"type": "charge.refunded", "data": {"object": dict(charge)}}, "plink_first")
    charge.update(refunded=True, amount_refunded=799)
    billing.handle_event(billing_engine, {"type": "charge.refunded", "data": {"object": dict(charge)}}, "plink_first",
                         lambda pi: (_ for _ in ()).throw(AssertionError("an inline invoice needs no lookup")))
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT whole FROM pending_reversals WHERE invoice = 'in_pf'")).scalar() is True


def test_the_gate_holds_while_a_reversal_waits(owner_engine):
    with owner_engine.connect() as c:
        tx = c.begin()
        c.execute(text("UPDATE students SET creator = false"))
        c.execute(text("DELETE FROM referrals WHERE invoice IS NOT NULL"))
        c.execute(text("DELETE FROM refund_settlements"))
        c.execute(text("DELETE FROM pending_reversals"))
        assert c.execute(text("SELECT any_creator()")).scalar() is False
        c.execute(text("INSERT INTO pending_reversals (invoice, whole) VALUES ('in_g', false)"))
        assert c.execute(text("SELECT any_creator()")).scalar() is True
        tx.rollback()


def test_the_inbox_tells_a_creator_what_a_sign_up_will_earn(owner_engine, app_engine, billing_engine, migrated_db):
    from tests.server.test_billing import _link, _signed_in
    client, referrer = _signed_in(migrated_db, app_engine, billing_engine, f"c{uuid.uuid4().hex[:6]}@y.edu")
    _link(client, app_engine)
    billing.set_creator(billing_engine, referrer, True)
    friend_email = f"fc{uuid.uuid4().hex[:6]}@mail.yu.edu"
    friend = _student(owner_engine, friend_email)
    assert billing.set_referrer(app_engine, friend, billing.referral_code(app_engine, referrer))
    page = client.get("/?tab=inbox").text
    assert "signed up with your link. You earn $3 when they start paying." in page
    assert "You get a free month when they start paying" not in page
