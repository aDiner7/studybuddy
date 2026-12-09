"""Stripe (hosted-behavior §11, PRD §8). One Payment Link, a $4.99 a month
subscription (decision 2026-11-08). The webhook is verified with Stripe's
signing secret (the v1 scheme, five-minute tolerance, no SDK). Two events
matter: checkout.session.completed is the opening payment, recorded as
product `first_month` with the session's referral code, and invoice.paid
for a `subscription_cycle` is a renewal, recorded as product `renewal`
keyed by the invoice id. Either moves the account through the door to
`active` with an expiry: the paid period's end plus a few days of grace
for Stripe's card retries. Cancelling needs nothing from StudyBuddy: no
renewal arrives, so the account expires on its own. A referred friend
earns their referrer a free month at their first and at their
third paid charge (decision 2026-09-29, migration 0054; a month only since 2026-11-08); the referrer is
the one `/r/<code>` stored at sign-up, else a code a payment carried. A
refunded charge voids what is owed, or books a negative line against what
was paid. A checkout a promotion code brought to $0 opens the same month
as product `promo_month`, and pays no referral (2026-09-23). An email
nobody has signed in with is held, and claimed when they do.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import Engine, text

from studybuddy_server import campus
from studybuddy_server.db import shared_scope, student_scope

log = logging.getLogger(__name__)

MONTH_DAYS = 31        # a calendar month at its longest: Stripe bills on the same date next month
GRACE_DAYS = 3         # a failed card gets Stripe's retries before the account goes read-only
REFERRALS = True       # set by the app from STUDYBUDDY_REFERRALS (decision 2026-11-21); off, a friend awards nothing
TRIAL_DAYS = 7         # the free trial, opened at the agent's first call with no card (decision 2026-11-08)
STRIPE_TRIAL_DAYS = 7  # the card-first week of 2026-09-25, for the accounts Stripe still carries
TOLERANCE = 300


class SignatureError(ValueError):
    pass


def verify(payload: bytes, header: str | None, secret: str, now: float | None = None) -> None:
    """Stripe-Signature: t=<ts>,v1=<hmac>. Raises SignatureError."""
    if not header or not secret:
        raise SignatureError("missing signature")
    parts = dict(p.split("=", 1) for p in header.split(",") if "=" in p)
    try:
        ts = int(parts.get("t", ""))
    except ValueError as exc:
        raise SignatureError("bad timestamp") from exc
    if abs((now if now is not None else time.time()) - ts) > TOLERANCE:
        raise SignatureError("stale signature")
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    given = [v for k, v in (p.split("=", 1) for p in header.split(",") if "=" in p) if k == "v1"]
    if not any(hmac.compare_digest(expected, g) for g in given):
        raise SignatureError("signature does not match")


def sign(payload: bytes, secret: str, ts: int | None = None) -> str:
    """For tests and the CLI check: a header Stripe would send."""
    ts = ts if ts is not None else int(time.time())
    return f"t={ts},v1={hmac.new(secret.encode(), f'{ts}.'.encode() + payload, hashlib.sha256).hexdigest()}"


@dataclass(frozen=True)
class Outcome:
    kind: str            # activated | held | duplicate | refunded | ignored
    student_id: uuid.UUID | None = None
    product: str = ""
    expires_on: date | None = None


def month_from(today: date | None = None) -> date:
    """The expiry an opening payment buys: a month, plus the grace."""
    return (today or date.today()) + timedelta(days=MONTH_DAYS + GRACE_DAYS)


def _usd(obj: dict, amount_key: str) -> bool:
    return int(obj.get(amount_key) or 0) > 0 and str(obj.get("currency") or "").lower() == "usd"


def parse_reference(raw: str | None) -> tuple[uuid.UUID | None, str | None]:
    """A checkout's `client_reference_id` as (account, referral code).

    `<32 hex>_<code>` is the subscribe button: the account that pressed it
    and, after the underscore, the referral code of whoever the link belonged to.
    A bare code is a link shared with a friend, and is every link already
    in the wild, so it keeps working unchanged (2026-09-15)."""
    raw = (raw or "").strip()
    if not raw:
        return None, None
    head, _, rest = raw.partition("_")
    try:
        return uuid.UUID(hex=head), (rest or None)
    except ValueError:
        return None, raw


def _opening(session: dict, payment_link_id: str) -> tuple[str, str, int, str, date, str | None,
                                                           uuid.UUID | None, str | None] | None:
    """(key, email, cents, product, expiry, code, account, customer) for a paid
    session on StudyBuddy's link, else None: a paid session on any other link buys nothing.
    A session a promotion code discounted to $0 is a `promo_month` (2026-09-23):
    the same month, and no referral, because nothing was paid. A $0
    subscription session with no discount is the free week (2026-09-25): the
    card is taken and nothing charged, and the referral waits for the first
    real charge."""
    if not payment_link_id or session.get("payment_link") != payment_link_id:
        return None
    expires = month_from()
    if session.get("payment_status") == "paid" and _usd(session, "amount_total"):
        product = "first_month"
    elif _free(session):
        product = "promo_month"
    elif _trial(session):
        product, expires = "trial", date.today() + timedelta(days=STRIPE_TRIAL_DAYS + GRACE_DAYS)
    else:
        return None
    email = ((session.get("customer_details") or {}).get("email") or session.get("customer_email") or "").strip()
    account, code = parse_reference(session.get("client_reference_id"))
    return (session.get("id") or "", email, int(session["amount_total"]), product, expires, code, account,
            _customer(session))


def _free(session: dict) -> bool:
    """$0 because a discount covered the whole price, not $0 for any other reason."""
    subtotal = int(session.get("amount_subtotal") or 0)
    discount = int((session.get("total_details") or {}).get("amount_discount") or 0)
    return (session.get("payment_status") in ("paid", "no_payment_required")
            and int(session.get("amount_total") or 0) == 0 and subtotal > 0 and discount == subtotal
            and str(session.get("currency") or "").lower() == "usd")


def _trial(session: dict) -> bool:
    """The Payment Link's trial: a subscription checkout that charged
    nothing and discounted nothing. The card is on file; the first charge
    is the subscription_cycle invoice a week on. Stripe marks it `paid`
    (read off a sandbox trial checkout, 2026-09-28); `no_payment_required`,
    what 458b6dd assumed, is still accepted."""
    discount = int((session.get("total_details") or {}).get("amount_discount") or 0)
    return (session.get("mode") == "subscription"
            and session.get("payment_status") in ("paid", "no_payment_required")
            and int(session.get("amount_total") or 0) == 0 and discount == 0
            and str(session.get("currency") or "").lower() == "usd")


def _customer(obj: dict) -> str | None:
    """Stripe's `cus_` id, on the checkout and on every invoice; an object
    rather than an id when the event was expanded."""
    cust = obj.get("customer")
    if isinstance(cust, dict):
        cust = cust.get("id")
    return str(cust).strip() if cust else None


def _renewal(invoice: dict) -> tuple[str, str, int, str, date, None, None, str | None] | None:
    """A paid `subscription_cycle` invoice: the next month, keyed by the
    invoice id. The first invoice (`subscription_create`) is the checkout
    session's own charge, or the free week's $0, and is not counted twice.
    With the trial on, a 100%-off code discounts the first cycle invoice
    rather than the checkout: that $0 invoice is the free month, a
    `promo_month`, once per account (2026-09-25)."""
    if invoice.get("billing_reason") != "subscription_cycle" or invoice.get("status") != "paid":
        return None
    product = "renewal"
    if not _usd(invoice, "amount_paid"):
        subtotal = int(invoice.get("subtotal") or 0)
        discount = sum(int(d.get("amount") or 0) for d in invoice.get("total_discount_amounts") or [])
        if not (subtotal > 0 and discount == subtotal and int(invoice.get("total") or 0) == 0
                and int(invoice.get("amount_paid") or 0) == 0 and str(invoice.get("currency") or "").lower() == "usd"):
            return None
        product = "promo_month"
    lines = ((invoice.get("lines") or {}).get("data") or [{}])
    end = (lines[0].get("period") or {}).get("end") or invoice.get("period_end")
    expires = ((datetime.fromtimestamp(int(end), tz=timezone.utc).date() + timedelta(days=GRACE_DAYS)) if end
               else month_from())
    email = (invoice.get("customer_email") or "").strip()
    # A renewal carries no reference of its own: its customer is the one
    # the first payment wrote down (2026-09-15).
    return invoice.get("id") or "", email, int(invoice["amount_paid"]), product, expires, None, None, _customer(invoice)


def _refunded(charge: dict) -> str | None:
    """The Stripe customer of a refunded USD charge, else None. A refund carries
    no session and no code, so the customer an earlier payment wrote down is
    the way back to the student (the unmerged referral-void branch's approach)."""
    if not charge.get("refunded") or not _usd(charge, "amount_refunded"):
        return None
    return _customer(charge)


def _id(v) -> str | None:
    """A Stripe id, given as itself or, in an expanded event, as an object carrying it."""
    if isinstance(v, dict):
        v = v.get("id")
    return str(v).strip() if v else None


def _invoice_of(obj: dict, kind: str) -> tuple[str | None, bool]:
    """(invoice, discounted) for a payment event (decision 2026-11-10). A creator's reward belongs to its invoice:
    a checkout names the invoice it opened, a renewal is one. Discounted: any discount applied, even a partial one."""
    if kind == "invoice.paid":
        return _id(obj.get("id")), any(int(d.get("amount") or 0) > 0 for d in obj.get("total_discount_amounts") or [])
    return _id(obj.get("invoice")), int((obj.get("total_details") or {}).get("amount_discount") or 0) > 0


def _link(c, customer: str | None, student: uuid.UUID) -> None:
    """The first match writes the customer down; a later one never rewrites it."""
    if customer:
        c.execute(text("SELECT link_customer(:c, :s)"), {"c": customer, "s": student})


def handle_event(engine: Engine, event: dict, payment_link_id: str,
                 invoice_for: Callable[[str], str | None] | None = None) -> Outcome:
    """`engine` is the billing role's: its doors are the only way to a
    student's state. `invoice_for` names the invoice a PaymentIntent paid
    (stripe_api), for a refund or dispute that must reach a creator's reward;
    without it such a reversal is skipped. It raises StripeError when Stripe
    cannot answer, so the webhook fails and Stripe sends the event again."""
    obj = (event.get("data") or {}).get("object") or {}
    kind = event.get("type")
    if kind == "charge.refunded":
        return _refund(engine, obj, invoice_for)
    if kind == "charge.dispute.created":
        return _dispute(engine, obj, invoice_for)
    found = (_opening(obj, payment_link_id) if kind == "checkout.session.completed"
             else _renewal(obj) if kind == "invoice.paid" else None)
    if found is None:
        return Outcome("ignored")
    sid_str, email, amount, product, expires, code, account, customer = found
    invoice, discounted = _invoice_of(obj, kind)
    with shared_scope(engine) as c:
        # The account that pressed subscribe comes first: a student who pays
        # from a different address than they signed in with is the trial's
        # bug (2026-09-15). Then the Stripe customer an earlier payment wrote
        # down, which is how a renewal finds them; the email is the fallback,
        # and a hold after that.
        student = c.execute(text("SELECT student_by_id(:i)"), {"i": account}).scalar() if account else None
        if student is None and customer:
            student = c.execute(text("SELECT student_by_customer(:c)"), {"c": customer}).scalar()
        if student is None and email:
            student = c.execute(text("SELECT student_by_email(:e)"), {"e": email}).scalar()
        if student is None:
            # A held renewal keeps its paid period; a held opening payment buys
            # a month when claimed. A resend of an event held before the
            # customer was kept (2026-09-15) fills it in; nothing else changes.
            c.execute(text(
                "INSERT INTO held_payments (session_id, email, amount_cents, product, referral_code, expires_on, customer, "
                "invoice, discounted) "
                "VALUES (:s, :e, :a, :p, :c, :x, :cu, :i, :d) ON CONFLICT (session_id) DO UPDATE "
                "SET customer = coalesce(held_payments.customer, excluded.customer)"),
                {"s": sid_str, "e": email or None, "a": amount, "p": product, "c": code,
                 "x": expires if product in ("renewal", "trial") else None, "cu": customer, "i": invoice,
                 "d": discounted})
            return Outcome("held", product=product, expires_on=expires)
        _link(c, customer, student)
        recorded = c.execute(text(
            "SELECT record_payment(:st, :s, :a, :p, :x, :c, :cu, :i, :d)"),
            {"st": student, "s": sid_str, "a": amount, "p": product, "x": expires, "c": code,
             "cu": customer, "i": invoice, "d": discounted}).scalar_one()
        if recorded:
            _paid(c, student)
    return Outcome("activated" if recorded else "duplicate", student, product, expires)


def _refund(engine: Engine, charge: dict, invoice_for: Callable[[str], str | None] | None = None) -> Outcome:
    """A refunded charge: what its student earned their referrer and is still
    owed is voided; what was already paid gets a negative line the next payout
    nets. A customer nobody has is ignored: there is nothing to claim later.
    A creator's cash reward is reversed by its own invoice, on any refund,
    partial too; a free month on a full one (decision 2026-11-10).

    One refund, one reward. The invoice is named first, outside any
    transaction (a Stripe failure fails the webhook before anything moves).
    Then one transaction under the charge's lock: a refund the other way
    already settled goes no further; a named invoice settles by itself
    (a payment still on its way has its reward born void); with none named,
    0054's latest-reward way. Whichever way took a reward back is written
    down, and only then."""
    if not _usd(charge, "amount_refunded"):
        return Outcome("ignored")
    invoice = _named_invoice(engine, charge, invoice_for)
    customer = _refunded(charge)
    ch = charge.get("id") or customer
    student, reversed_ = None, False
    with shared_scope(engine) as c:
        if ch:
            c.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('studybuddy.refund:' || :ch, 0))"), {"ch": ch})
            way = c.execute(text("SELECT refund_settled(:ch)"), {"ch": ch}).scalar()
        else:
            way = None
        if invoice and way != "legacy":
            found = c.execute(text("SELECT reverse_invoice(:i, :f)"),
                              {"i": invoice, "f": bool(charge.get("refunded"))}).scalar_one()
            reversed_ = found >= 0
            if found != 0 and ch:      # reversed now, or waiting for its payment: either way this charge went by invoice
                c.execute(text("SELECT settle_refund(:ch, 'invoice')"), {"ch": ch})
        elif not invoice and customer and way is None:
            student = c.execute(text("SELECT student_by_customer(:c)"), {"c": customer}).scalar()
            if student is not None:
                took = c.execute(text("SELECT refund_referrals(:s, :ch)"), {"s": student, "ch": ch}).scalar()
                if took:
                    c.execute(text("SELECT settle_refund(:ch, 'legacy')"), {"ch": ch})
    return Outcome("refunded", student) if student is not None or reversed_ else Outcome("ignored")


def _named_invoice(engine: Engine, obj: dict, invoice_for: Callable[[str], str | None] | None) -> str | None:
    """The invoice a refund or dispute is for, or None. An invoice the event names is always used, whatever the
    gate; Stripe is asked only while a reward could be keyed by one (any_creator). A Charge names its invoice before
    API version 2025-03-31.basil; otherwise, and for a Dispute, the PaymentIntent does. Raises StripeError when the
    lookup is needed and cannot be made."""
    invoice = _id(obj.get("invoice"))
    if invoice:
        return invoice
    with shared_scope(engine) as c:
        if not c.execute(text("SELECT any_creator()")).scalar():
            return None
    intent = _id(obj.get("payment_intent"))
    if not intent:
        return None
    if invoice_for is None:
        # A reward may hang on this payment and only Stripe can say: fail, so the event comes again.
        from studybuddy_server.stripe_api import StripeError
        raise StripeError("STUDYBUDDY_STRIPE_API_KEY is not set, so StudyBuddy cannot find this refund's invoice")
    return invoice_for(intent)


def _dispute(engine: Engine, dispute: dict, invoice_for: Callable[[str], str | None] | None) -> Outcome:
    """A dispute takes back the reward its invoice earned, whole (0170)."""
    invoice = _named_invoice(engine, dispute, invoice_for)
    if not invoice:
        return Outcome("ignored")
    with shared_scope(engine) as c:
        found = c.execute(text("SELECT reverse_invoice(:i, true)"), {"i": invoice}).scalar_one()
    return Outcome("refunded") if found >= 0 else Outcome("ignored")


def _paid(c, student: uuid.UUID) -> None:
    """The funnel's paid milestone (decision 2026-09-16), on the same
    connection as the payment; the door is open to the billing role."""
    c.execute(text("SELECT record_milestone(:st, 'paid')"), {"st": student})


def comp(engine: Engine, email: str, until: date) -> Outcome:
    """Ari's door: activate an account without a payment. A $0 entry with
    product `comp` through `record_payment`, so state and expiry move the
    one way they can. Raises LookupError for an email nobody has signed
    in with: a comp is not held, it is a typo until proven otherwise.
    The Outcome carries the requested expiry; an existing later one stands."""
    if until <= campus.default_today():
        # A past expiry would be expired, then purged, by the next maintenance run.
        raise ValueError(f"expiry {until} is not in the future")
    email = email.strip()
    with shared_scope(engine) as c:
        student = c.execute(text("SELECT student_by_email(:e)"), {"e": email}).scalar()
    if student is None:
        raise LookupError(f"no account has signed in as {email}")
    return comp_student(engine, student, until)


def comp_student(engine: Engine, student: uuid.UUID, until: date) -> Outcome:
    """The comp, for an account named by its id: the admin's account page
    (decision 2026-09-30). An email is not an account: two sign-ins can
    share one, and `student_by_email` takes the older."""
    if until <= campus.default_today():
        raise ValueError(f"expiry {until} is not in the future")
    with shared_scope(engine) as c:
        # The admin's own override reopens an account the follow gate closed (0086); a renewal does not.
        c.execute(text("SELECT set_config('studybuddy.follow_reopen', 'on', true)"))
        recorded = c.execute(text(
            "SELECT record_payment(:st, :s, 0, 'comp', :x, NULL)"),
            {"st": student, "s": f"comp:{student}:{until.isoformat()}", "x": until}).scalar_one()
        if recorded:
            _paid(c, student)
    return Outcome("activated" if recorded else "duplicate", student, "comp", until)


def open_week(engine: Engine, student_id: uuid.UUID, today: date) -> bool:
    """The free week (decision 2026-09-29), from the agent's first call since 2026-10-02: no card, no Stripe. A
    $0 `trial` through `record_payment`, so it is once per account and the
    day after `today + TRIAL_DAYS` the account expires like any other. Only
    a `waitlist` account, checked under the lock in the door itself (0052):
    a paid or expired account is left as it is."""
    with shared_scope(engine) as c:
        return c.execute(text("SELECT open_week(:st, :x)"),
                         {"st": student_id, "x": today + timedelta(days=TRIAL_DAYS)}).scalar_one()


def claim_held(engine: Engine, student_id: uuid.UUID, email: str) -> int:
    """At sign-in, or by Ari's claim command: a payment held under this
    email becomes this student's, and its Stripe customer is linked so the
    renewals arrive by themselves. An opening payment buys a month from
    today; a renewal keeps the period it paid for, even if that has
    already passed."""
    claimed = 0
    with shared_scope(engine) as c:
        # A row this student already claimed is read again for its customer:
        # one claimed before the customer was kept links it on the next pass.
        rows = c.execute(text(
            "SELECT session_id, amount_cents, product, referral_code, expires_on, customer, invoice, discounted "
            "FROM held_payments "
            "WHERE lower(email) = lower(:e) AND (claimed_at IS NULL OR claimed_by = :st) FOR UPDATE"),
            {"e": email.strip(), "st": student_id}).all()
        for r in rows:
            _link(c, r.customer, student_id)
            # The customer too, so a card the referrer paid with earns them nothing here either (0054).
            if c.execute(text("SELECT record_payment(:st, :s, :a, :p, :x, :c, :cu, :i, :d)"),
                         {"st": student_id, "s": r.session_id, "a": r.amount_cents, "p": r.product,
                          "x": r.expires_on or month_from(), "c": r.referral_code,
                          "cu": r.customer, "i": r.invoice, "d": r.discounted}).scalar_one():
                claimed += 1
                _paid(c, student_id)
            # claimed_at outlives an account deletion, which sets claimed_by back to NULL (Codex, 2026-09-24).
            c.execute(text("UPDATE held_payments SET claimed_by = :st, claimed_at = coalesce(claimed_at, now()) "
                           "WHERE session_id = :s AND (claimed_by IS NULL OR claimed_by = :st)"),
                      {"st": student_id, "s": r.session_id})
    return claimed


def referral_code(engine: Engine, student_id: uuid.UUID) -> str:
    with student_scope(engine, student_id) as c:
        code = c.execute(text("SELECT referral_code FROM students WHERE id = :s"), {"s": student_id}).scalar()
        if code:
            return code
        code = "c" + secrets.token_urlsafe(6).replace("-", "x").replace("_", "y").lower()
        # Two first loads at once (Codex, 2026-10-04): the second waits on the row and keeps the first's code.
        return c.execute(text("UPDATE students SET referral_code = coalesce(referral_code, :c) WHERE id = :s "
                              "RETURNING referral_code"), {"c": code, "s": student_id}).scalar_one()


def referral_link(base_url: str, code: str) -> str:
    """The link a student shares: StudyBuddy's, not Stripe's, so a friend starts the
    no-card trial and the account remembers who sent them (decision 2026-09-29)."""
    return f"{base_url}/r/{code}"


def set_referrer(engine: Engine, student_id: uuid.UUID, code: str) -> bool:
    """Name who sent this student: once, never oneself, never after a paid charge."""
    with student_scope(engine, student_id) as c:
        return bool(c.execute(text("SELECT set_referrer(:c)"), {"c": code}).scalar())


def note_to_referrer(engine: Engine, student_id: uuid.UUID, picked: int) -> bool:
    """The friend's picked note (welcome.NOTES) as news for whoever invited them (2026-11-17, migration 0181), once."""
    with student_scope(engine, student_id) as c:
        return bool(c.execute(text("SELECT note_to_referrer(:n)"), {"n": picked}).scalar())


def canvas_linked(engine: Engine, student_id: uuid.UUID) -> None:
    """The funnel's canvas_linked milestone and the activation it may complete, tried at every link (a token proved
    after an extension link can make a friend count), in one transaction: a failed activation takes the milestone
    back with it. A month it completes is given after, in a transaction of its own."""
    with student_scope(engine, student_id) as c:
        counted = c.execute(text("SELECT record_activation_step('canvas_linked')")).scalar()
    # Their own friends who did their part first count now this student has proved a login (Codex pass 5). Best
    # effort: the link has committed, and the night counts whoever is left (Codex pass 7).
    try:
        waiting = count_waiting_friends(engine, student_id)
    except Exception:                                     # noqa: BLE001 - the link stands; the night retries
        log.warning("waiting friends of %s were left for the night", student_id)
        waiting = 0
    if waiting or counted:
        give_months(engine, student_id)


def count_waiting_friends(engine: Engine, student_id: uuid.UUID | None = None) -> int:
    """Count the referred friends who did their part before their referrer proved a Canvas login: this
    referrer's, or, from the billing role with no student, everyone's. One transaction per friend (Codex pass 6)."""
    scope = (lambda: student_scope(engine, student_id)) if student_id else (lambda: shared_scope(engine))
    with scope() as c:
        friends = list(c.execute(text("SELECT * FROM waiting_friends()")).scalars())
    n = 0
    for friend in friends:
        with scope() as c:
            n += bool(c.execute(text("SELECT count_waiting_friend(:f)"), {"f": friend}).scalar())
    return n


def give_months(engine: Engine, student_id: uuid.UUID | None = None) -> int:
    """Unlock, for good, every referrer three counted friends earned it for (decision 2026-11-16, migration 0177;
    the name is 0173's): what this friend completed, after their own transaction has committed; or, from the
    billing role with no student, every referrer still locked. Best effort for a friend: the night's pass retries.
    With referrals off a friend's step awards nothing (Codex pass 2): the night, which passes no student, is gated by
    its own `referrals`."""
    if student_id is not None and not REFERRALS:
        return 0
    try:
        with (student_scope(engine, student_id) if student_id else shared_scope(engine)) as c:
            return c.execute(text("SELECT give_activation_months()")).scalar_one()
    except Exception:                                     # noqa: BLE001 - the friend's step stands; the night retries
        if student_id is None:
            raise
        log.warning("a referral month for %s's referrer was left for the night", student_id)
        return 0


def record_activation(engine: Engine, student_id: uuid.UUID) -> bool:
    """Count this student toward the three friends that unlock their referrer (decision 2026-11-16), once they have
    linked Canvas and had a first piece of school work accepted. True the one time they are counted."""
    with student_scope(engine, student_id) as c:
        counted = bool(c.execute(text("SELECT record_activation()")).scalar())
    if counted:
        give_months(engine, student_id)
    return counted


REWARDS = ("month",)   # no cash since 2026-11-08: a referral earns a free month


def set_reward(engine: Engine, student_id: uuid.UUID, choice: str) -> None:
    """A free month, the only reward since 2026-11-08 (0166 turns any later cash into a month)."""
    if choice not in REWARDS:
        return
    with student_scope(engine, student_id) as c:
        c.execute(text(
            "INSERT INTO student_facts (student_id, referral_reward) VALUES (:s, :r) "
            "ON CONFLICT (student_id) DO UPDATE SET referral_reward = EXCLUDED.referral_reward, updated_at = now()"
        ), {"s": student_id, "r": choice})


def reward(engine: Engine, student_id: uuid.UUID) -> str:
    with student_scope(engine, student_id) as c:
        return c.execute(text("SELECT referral_reward FROM student_facts WHERE student_id = :s"),
                         {"s": student_id}).scalar() or "month"


def friends(engine: Engine, student_id: uuid.UUID) -> list[dict]:
    """The referrer's friends, masked, each with their paid charges and rewards.
    `key` names a friend to the page without their id: the Inbox's Done keys on it."""
    out: dict = {}
    with student_scope(engine, student_id) as c:
        for r in c.execute(text("SELECT * FROM my_referrals()")).mappings():
            f = out.setdefault(r["friend"], {"key": hashlib.sha256(r["friend"].bytes).hexdigest()[:16],
                                             "email": r["friend_email"], "paid": r["paid"], "rewards": []})
            if r["stage"] is not None:
                f["rewards"].append({"stage": r["stage"], "amount_cents": r["amount_cents"],
                                     "status": r["status"], "kind": r["kind"]})
    return list(out.values())


def checkout_link(payment_link: str, student_id: uuid.UUID, code: str | None) -> str:
    """The student's own subscribe button: the account that pressed it, so
    the webhook does not depend on the card carrying the same address the
    student signed in with. An underscore, not a dot: Stripe silently drops
    a reference with anything but letters, digits, `-` and `_` (2026-09-29)."""
    sep = "&" if "?" in payment_link else "?"
    ref = f"{student_id.hex}_{code}" if code else student_id.hex
    return f"{payment_link}{sep}client_reference_id={ref}"


def ledger(engine: Engine, student_id: uuid.UUID) -> list[dict]:
    with student_scope(engine, student_id) as c:
        return [dict(r) for r in c.execute(text(
            "SELECT amount_cents, status, created_at, paid_at, kind FROM referrals WHERE student_id = :s "
            "ORDER BY created_at"), {"s": student_id}).mappings()]


def set_payout_handle(engine: Engine, student_id: uuid.UUID, handle: str) -> None:
    handle = " ".join(handle.split())[:80] or None
    with student_scope(engine, student_id) as c:
        c.execute(text(
            "INSERT INTO student_facts (student_id, payout_handle) VALUES (:s, :h) "
            "ON CONFLICT (student_id) DO UPDATE SET payout_handle = EXCLUDED.payout_handle, updated_at = now()"
        ), {"s": student_id, "h": handle})


def payout_handle(engine: Engine, student_id: uuid.UUID) -> str | None:
    with student_scope(engine, student_id) as c:
        return c.execute(text("SELECT payout_handle FROM student_facts WHERE student_id = :s"),
                         {"s": student_id}).scalar()


def owed_referrals(engine: Engine) -> list[dict]:
    """Admin only (the route checks): every bounty, owed first."""
    with shared_scope(engine) as c:
        return [dict(r) for r in c.execute(text("SELECT * FROM owed_referrals()")).mappings()]


def mark_paid(engine: Engine, referral_id: uuid.UUID) -> bool:
    with shared_scope(engine) as c:
        return bool(c.execute(text("SELECT mark_referral_paid(:i)"), {"i": referral_id}).scalar())


def student_customers(engine: Engine, student_id: uuid.UUID) -> list[str]:
    """The account's Stripe customers, newest first (a student can have paid from two cards' customers)."""
    with shared_scope(engine) as c:
        return list(c.execute(text("SELECT * FROM student_customers(:s)"), {"s": student_id}).scalars())


def referral_credited(engine: Engine, referral_id: uuid.UUID, txn: str) -> bool:
    """Write down that Stripe credited this reward, before anything else is done for it."""
    with shared_scope(engine) as c:
        return bool(c.execute(text("SELECT referral_credited(:i, :t)"), {"i": referral_id, "t": txn}).scalar())


def approve_month(engine: Engine, referral_id: uuid.UUID) -> date | None:
    """Give an owed free month: a comp a month past the referrer's end date and the reward marked given,
    in one transaction. None when there is no such reward still owed."""
    with shared_scope(engine) as c:
        return c.execute(text("SELECT approve_month(:i)"), {"i": referral_id}).scalar()


def _cell(v: str) -> str:
    """A student-typed value opened in a spreadsheet must not run as a formula."""
    return "'" + v if v and v[0] in "=+-@\t\r" else v


def owed_csv(rows: list[dict]) -> str:
    import csv
    import io
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["referral_id", "referrer_email", "payout_handle", "referred_email", "amount_usd", "stage",
                "reward", "status", "created_at", "paid_at"])
    for r in rows:
        w.writerow([r["referral_id"], r["referrer_email"], _cell(r["payout_handle"] or ""), r["referred_email"],
                    f"{r['amount_cents'] / 100:.2f}", r["stage"],
                    "free month" if r["kind"] == "month" else "cash", r["status"],
                    r["created_at"].date().isoformat(), r["paid_at"].date().isoformat() if r["paid_at"] else ""])
    return out.getvalue()


def set_creator(engine: Engine, student_id: uuid.UUID, on: bool) -> bool:
    """Mark the account a creator, or not (decision 2026-11-10); whether that changed anything."""
    with shared_scope(engine) as c:
        return bool(c.execute(text("SELECT set_creator(:s, :o)"), {"s": student_id, "o": on}).scalar())


def is_creator(engine: Engine, student_id: uuid.UUID) -> bool:
    with shared_scope(engine) as c:
        return bool(c.execute(text("SELECT is_creator(:s)"), {"s": student_id}).scalar())


def held(r: dict, now: datetime | None = None) -> bool:
    """A creator's reward still in its 14 days: the same instant mark_referral_paid refuses before (0170)."""
    return bool(r["payable_at"] and r["payable_at"] > (now or datetime.now(timezone.utc)))


def owed_summary(engine: Engine) -> tuple[int, int, int]:
    """(cash cents owed, free months owed, referrers owed) for the monthly
    reminder. A free month is a month, never its $10 (decision 2026-09-30)."""
    # A creator's reward still in its 14-day hold is not owed yet (decision 2026-11-10).
    rows = [r for r in owed_referrals(engine) if r["status"] == "owed" and not held(r)]
    return (sum(r["amount_cents"] for r in rows if r["kind"] != "month"),
            sum(1 for r in rows if r["kind"] == "month" and r["stage"] >= 0), len({r["referrer_email"] for r in rows}))


def reopen_locked(engine: Engine, today: date) -> int:
    """With referrals off (decision 2026-11-21): every account the friends wall locked, except one the admin ended
    with End access, gets a $0 comp. One student per transaction, so no lock is held while another is waited on."""
    with shared_scope(engine) as c:
        ids = list(c.execute(text("SELECT locked_accounts()")).scalars())
    n = 0
    for sid in ids:
        with shared_scope(engine) as c:
            n += bool(c.execute(text("SELECT reopen_locked(:s, :x)"),
                                {"s": sid, "x": today + timedelta(days=MONTH_DAYS)}).scalar_one())
    return n


def nightly_accounts(engine: Engine, today: date, billing_on: bool, referrals: bool) -> tuple[int, int]:
    """The night's pass over accounts. With billing off (no Payment Link) nothing expires and nothing is purged, as
    since 2026-10-03; with referrals off the locked are reopened whatever billing is (Codex pass 1)."""
    if not billing_on:
        if not referrals:
            reopen_locked(engine, today)
        return 0, 0
    return expire_and_purge(engine, today, referrals=referrals)


def expire_and_purge(engine: Engine, today: date | None = None, referrals: bool = True) -> tuple[int, int]:
    """With `referrals` off (STUDYBUDDY_REFERRALS unset, decision 2026-11-21) StudyBuddy is totally free: no week runs out, and
    every account the friends wall locked is reopened, except one the admin ended with End access. The purge still runs for those."""
    today = today or date.today()
    # Two transactions (Codex, 2026-10-10): the purge takes each student's connections lock, so it must not run while
    # this transaction still holds the rows expiry just updated, or it can deadlock with an account being deleted.
    expired = 0
    if referrals:
        count_waiting_friends(engine)    # friends who did their part before their referrer proved a login (Codex pass 5)
        give_months(engine)        # a month three friends earned, given before the night expires anyone (decision 2026-11-14)
        with shared_scope(engine) as c:
            expired = c.execute(text("SELECT expire_accounts(:d)"), {"d": today}).scalar_one()
    else:
        reopen_locked(engine, today)
    with shared_scope(engine) as c:
        purged = c.execute(text("SELECT purge_accounts(:d)"), {"d": today}).scalar_one()
    return expired, purged
