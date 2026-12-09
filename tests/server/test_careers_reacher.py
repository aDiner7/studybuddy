"""StudyBuddy checks a guessed address with its own Reacher (decision 2026-10-19; plan T2): a guess the company's mail server
confirms is `verified`, one it rejects keeps no address, and anything else stays `guessed`. Off until set, once an
address, capped per domain and per day, a catch-all domain asked once, never a given, published or Apollo address."""
import logging

import dns.exception
import dns.resolver
import httpx
import pytest
from sqlalchemy import text

from studybuddy_server import careers_people as cp
from studybuddy_server.db import shared_scope, student_scope
from tests.server.test_careers_mcp import _call, _people_student, _person
from tests.server.test_connector import client  # noqa: F401  (client is a fixture)

EXAMPLES = [{"name": "Kim Park", "email": "kim.park@clay.com"}]


@pytest.fixture(autouse=True)
def _no_counts(app_engine):
    """reacher_domains is shared by every student, so one test's counts never reach the next."""
    with shared_scope(app_engine) as c:
        c.execute(text("DELETE FROM reacher_domains"))
        c.execute(text("DELETE FROM reacher_students"))


class FakeReacher:
    """Reacher's answers by address, and every address asked."""

    def __init__(self, answers: dict[str, dict] | None = None, fail: bool = False) -> None:
        self.answers, self.fail, self.asked = answers or {}, fail, []

    def __call__(self, email: str) -> dict:
        self.asked.append(email)
        if self.fail:
            raise httpx.ConnectError("down")
        return self.answers.get(email, {"is_reachable": "unknown", "smtp": {"is_catch_all": False}})


def _on(monkeypatch, fake: FakeReacher) -> FakeReacher:
    monkeypatch.setenv("STUDYBUDDY_REACHER_URL", "http://studybuddy-reacher.internal:8080")
    monkeypatch.setenv("STUDYBUDDY_REACHER_SECRET", "s3cret")
    monkeypatch.setattr(cp, "_reacher", fake)
    monkeypatch.setattr(cp, "_mail_hosts_public", lambda domain: True)       # no live DNS in these tests
    return fake


def _said(reach: str, catch_all: bool = False) -> dict:
    return {"is_reachable": reach, "smtp": {"is_catch_all": catch_all}}


def _submit(client, token, *people):
    got, err = _call(client, token, "submit_people", {"company": "Clay", "people": list(people),
                                                      "pattern_examples": EXAMPLES})
    assert not err, got
    return got


def _rows(app_engine, sid) -> dict:
    with student_scope(app_engine, sid) as c:
        return {r.name: r for r in c.execute(text(
            "SELECT name, email, email_basis, check_result, checked_at FROM people WHERE student_id = :s"), {"s": sid})}


def test_nothing_is_checked_until_reacher_is_set(client, app_engine, monkeypatch):
    """G1: with STUDYBUDDY_REACHER_URL unset, today's behaviour exactly."""
    token, sid = _people_student(client, app_engine)
    fake = FakeReacher()
    monkeypatch.delenv("STUDYBUDDY_REACHER_URL", raising=False)
    monkeypatch.setattr(cp, "_reacher", fake)
    _submit(client, token, _person("Ben Ito"))
    assert fake.asked == [] and _rows(app_engine, sid)["Ben Ito"].email_basis == "guessed"


def test_a_confirmed_guess_is_verified_a_rejected_one_keeps_no_address(client, app_engine, monkeypatch):
    token, sid = _people_student(client, app_engine)
    fake = _on(monkeypatch, FakeReacher({"ben.ito@clay.com": _said("safe"), "dee.ro@clay.com": _said("invalid"),
                                         "eve.su@clay.com": _said("risky")}))
    got = _submit(client, token, _person("Ben Ito"), _person("Dee Ro"), _person("Eve Su"))
    assert got["guessed"] == 3 and sorted(fake.asked) == ["ben.ito@clay.com", "dee.ro@clay.com", "eve.su@clay.com"]
    rows = _rows(app_engine, sid)
    assert (rows["Ben Ito"].email, rows["Ben Ito"].email_basis) == ("ben.ito@clay.com", "verified")
    assert (rows["Dee Ro"].email, rows["Dee Ro"].email_basis, rows["Dee Ro"].check_result) == (None, None, "invalid")
    assert (rows["Eve Su"].email_basis, rows["Eve Su"].check_result) == ("guessed", "risky")
    assert all(r.checked_at is not None for r in rows.values())
    # G3: once an address. The same people again ask nothing, and a later guess never undoes the check.
    _submit(client, token, _person("Ben Ito"), _person("Dee Ro"), _person("Eve Su"))
    assert len(fake.asked) == 3
    rows = _rows(app_engine, sid)
    assert rows["Ben Ito"].email_basis == "verified" and rows["Dee Ro"].email is None


def test_only_a_guess_is_ever_checked(client, app_engine, monkeypatch):
    """G6: never a given, published or Apollo address."""
    token, _ = _people_student(client, app_engine)
    fake = _on(monkeypatch, FakeReacher())
    _submit(client, token, _person("Ana Lee", email="ana@clay.com", basis="published"),
            _person("Cy Wu", email="cy@clay.com", basis="apollo"), _person("Di Ko", email="di@clay.com", basis="given"))
    assert fake.asked == []


def test_a_catch_all_domain_is_asked_once(client, app_engine, monkeypatch):
    """G5: a server that accepts every address says nothing; it is not asked again for 90 days."""
    token, sid = _people_student(client, app_engine)
    fake = _on(monkeypatch, FakeReacher({"ben.ito@clay.com": _said("risky", catch_all=True)}))
    _submit(client, token, _person("Ben Ito"))
    _submit(client, token, _person("Dee Ro"))
    assert fake.asked == ["ben.ito@clay.com"]
    rows = _rows(app_engine, sid)
    assert rows["Dee Ro"].email_basis == "guessed" and rows["Dee Ro"].check_result == "catch_all"


def test_the_caps_hold_per_domain_and_per_day(client, app_engine, monkeypatch):
    """G4: 20 a domain a day, 200 across StudyBuddy a day; past either the guess waits, unchecked."""
    token, sid = _people_student(client, app_engine)
    fake = _on(monkeypatch, FakeReacher())
    with shared_scope(app_engine) as c:
        c.execute(text("INSERT INTO reacher_domains (domain, day, n) VALUES ('clay.com', current_date, :n)"),
                  {"n": cp.REACHER_PER_DOMAIN})
    _submit(client, token, _person("Ben Ito"))
    assert fake.asked == [] and _rows(app_engine, sid)["Ben Ito"].checked_at is None
    with shared_scope(app_engine) as c:
        c.execute(text("UPDATE reacher_domains SET n = 0 WHERE domain = 'clay.com'"))
        c.execute(text("INSERT INTO reacher_domains (domain, day, n) VALUES ('other.com', current_date, :n)"),
                  {"n": cp.REACHER_PER_DAY})
    _submit(client, token, _person("Ben Ito"))
    assert fake.asked == []
    with shared_scope(app_engine) as c:
        c.execute(text("DELETE FROM reacher_domains WHERE domain = 'other.com'"))
    _submit(client, token, _person("Ben Ito"))
    assert fake.asked == ["ben.ito@clay.com"]                                     # a waiting guess is checked later


def test_reacher_down_leaves_the_guess_as_it_was(client, app_engine, monkeypatch):
    token, sid = _people_student(client, app_engine)
    _on(monkeypatch, FakeReacher(fail=True))
    got = _submit(client, token, _person("Ben Ito"))
    assert got["guessed"] == 1
    row = _rows(app_engine, sid)["Ben Ito"]
    assert row.email_basis == "guessed" and row.checked_at is None              # asked again next time


def test_each_check_is_one_log_line_without_the_name(client, app_engine, monkeypatch, caplog):
    """G8."""
    token, _ = _people_student(client, app_engine)
    _on(monkeypatch, FakeReacher({"ben.ito@clay.com": _said("safe")}))
    with caplog.at_level(logging.INFO, logger="studybuddy_server.careers_people"):
        _submit(client, token, _person("Ben Ito"))
    lines = [r.getMessage() for r in caplog.records if "reacher" in r.getMessage()]
    assert len(lines) == 1 and "clay.com" in lines[0] and "safe" in lines[0]
    assert "ben" not in lines[0].lower() and "ito" not in lines[0].lower()


def test_reacher_is_asked_on_v1_with_the_secret(monkeypatch):
    """The throttle in deploy/reacher/fly.toml holds on /v1 only, and the secret keeps anyone else out."""
    seen = {}

    def post(url, json, headers, timeout):
        seen.update(url=url, json=json, headers=headers, timeout=timeout)
        return httpx.Response(200, json=_said("safe"), request=httpx.Request("POST", url))

    monkeypatch.setenv("STUDYBUDDY_REACHER_URL", "http://studybuddy-reacher.internal:8080/")
    monkeypatch.setenv("STUDYBUDDY_REACHER_SECRET", "s3cret")
    monkeypatch.setattr(httpx, "post", post)
    assert cp._reacher("ben.ito@clay.com")["is_reachable"] == "safe"
    assert seen["url"] == "http://studybuddy-reacher.internal:8080/v1/check_email"
    assert seen["headers"]["x-reacher-secret"] == "s3cret" and seen["json"] == {"to_email": "ben.ito@clay.com"}


def test_a_verified_address_ranks_after_apollo_and_before_a_guess():
    assert cp.BASIS_RANK["apollo"] < cp.BASIS_RANK["verified"] < cp.BASIS_RANK["guessed"]


def test_the_playbook_says_what_verified_means():
    from studybuddy_server import careers_mcp
    assert "A `verified` one is a guess the company's mail server said" in careers_mcp.PLAYBOOK.read_text()


def test_one_call_checks_at_most_three_and_a_student_thirty_a_day(client, app_engine, monkeypatch):
    """Security review (2026-10-19): a call is bounded, and one student cannot spend StudyBuddy's day."""
    token, sid = _people_student(client, app_engine)
    fake = _on(monkeypatch, FakeReacher())
    names = ["Ben Ito", "Dee Ro", "Eve Su", "Fay Li", "Gus Oh"]
    _submit(client, token, *[_person(n) for n in names])
    assert len(fake.asked) == cp.REACHER_PER_CALL
    _submit(client, token, *[_person(n) for n in names])
    assert len(fake.asked) == 5                                                   # the rest, at the next submit
    monkeypatch.setattr(cp, "REACHER_PER_STUDENT", 5)
    _submit(client, token, _person("Hal Yu"))
    assert len(fake.asked) == 5 and _rows(app_engine, sid)["Hal Yu"].checked_at is None


def test_a_slow_call_stops_at_its_deadline(client, app_engine, monkeypatch):
    token, _ = _people_student(client, app_engine)
    fake = _on(monkeypatch, FakeReacher())
    monkeypatch.setattr(cp, "REACHER_CALL_SECONDS", 0)
    _submit(client, token, _person("Ben Ito"))
    assert fake.asked == []


def test_an_ask_that_failed_still_counts_toward_the_students_day(client, app_engine, monkeypatch):
    """Security review (2026-10-19): asks that errored left no mark on a person, so the student's cap never saw them."""
    token, sid = _people_student(client, app_engine)
    monkeypatch.setattr(cp, "REACHER_PER_STUDENT", 2)
    fake = _on(monkeypatch, FakeReacher(fail=True))
    _submit(client, token, _person("Ben Ito"), _person("Dee Ro"))
    assert len(fake.asked) == 2
    fake.fail = False
    _submit(client, token, _person("Eve Su"))
    assert len(fake.asked) == 2                                                   # the day's two were spent
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT n FROM reacher_students WHERE student_id = :s"), {"s": sid}).scalar_one() == 2


class FakeDNS:
    """dns.resolver.resolve over a table: (name, kind) -> answers, or an exception to raise."""

    class _Mx:
        def __init__(self, host: str) -> None:
            self.exchange = host

    class _Ip:
        def __init__(self, ip: str) -> None:
            self.ip = ip

        def to_text(self) -> str:
            return self.ip

    def __init__(self, table: dict) -> None:
        self.table, self.asked = table, []

    def __call__(self, name, kind, lifetime=None):
        self.asked.append((name, kind))
        got = self.table.get((name, kind), dns.resolver.NoAnswer())
        if isinstance(got, Exception):
            raise got
        return [self._Mx(x) if kind == "MX" else self._Ip(x) for x in got]


def _dns(monkeypatch, table: dict) -> FakeDNS:
    fake = FakeDNS(table)
    monkeypatch.setattr(dns.resolver, "resolve", fake)
    return fake


def test_mail_hosts_on_public_addresses_pass(monkeypatch):
    _dns(monkeypatch, {("clay.com", "MX"): ["mx1.clay.com.", "mx2.clay.com."],
                       ("mx1.clay.com", "A"): ["142.250.27.26"], ("mx1.clay.com", "AAAA"): ["2a00:1450:400c:c0b::1a"],
                       ("mx2.clay.com", "A"): ["40.93.207.1"]})
    assert cp._mail_hosts_public("clay.com") is True


def test_a_mail_host_on_a_non_public_address_is_refused(monkeypatch):
    """Security review (2026-10-19): an address a student's agent proposes must never send Reacher into StudyBuddy's
    private network. Any one non-public answer, IPv4 or IPv6, refuses the domain."""
    for bad in ("10.0.0.5", "127.0.0.1", "169.254.169.254", "0.0.0.0", "fdaa:c3:8770:a7b::2", "fe80::1", "::1"):
        kind = "AAAA" if ":" in bad else "A"
        _dns(monkeypatch, {("evil.com", "MX"): ["mx1.ok.com.", "mx2.evil.com."],
                           ("mx1.ok.com", "A"): ["142.250.27.26"], ("mx2.evil.com", kind): [bad]})
        assert cp._mail_hosts_public("evil.com") is False, bad


def test_no_mail_host_is_refused_and_a_dns_failure_waits(monkeypatch):
    _dns(monkeypatch, {("nomx.com", "MX"): dns.resolver.NoAnswer()})
    assert cp._mail_hosts_public("nomx.com") is False
    _dns(monkeypatch, {("gone.com", "MX"): dns.resolver.NXDOMAIN()})
    assert cp._mail_hosts_public("gone.com") is False
    _dns(monkeypatch, {("null.com", "MX"): ["."]})                               # RFC 7505: accepts no mail
    assert cp._mail_hosts_public("null.com") is False
    _dns(monkeypatch, {("empty.com", "MX"): ["mx.empty.com."]})                 # a host with no address
    assert cp._mail_hosts_public("empty.com") is False
    _dns(monkeypatch, {("slow.com", "MX"): dns.exception.Timeout()})
    assert cp._mail_hosts_public("slow.com") is None                            # not refused: asked again later
    _dns(monkeypatch, {("half.com", "MX"): ["mx.half.com."], ("mx.half.com", "A"): dns.exception.Timeout()})
    assert cp._mail_hosts_public("half.com") is None


def test_a_refused_domain_is_never_asked_and_spends_nothing(client, app_engine, monkeypatch):
    token, sid = _people_student(client, app_engine)
    fake = _on(monkeypatch, FakeReacher())
    monkeypatch.setattr(cp, "_mail_hosts_public", lambda domain: False)
    _submit(client, token, _person("Ben Ito"))
    assert fake.asked == []
    row = _rows(app_engine, sid)["Ben Ito"]
    assert row.email_basis == "guessed" and row.check_result == "mail_not_public" and row.checked_at is not None
    with shared_scope(app_engine) as c:
        assert c.execute(text("SELECT count(*) FROM reacher_domains")).scalar_one() == 0
        assert c.execute(text("SELECT count(*) FROM reacher_students")).scalar_one() == 0
    monkeypatch.setattr(cp, "_mail_hosts_public", lambda domain: None)           # DNS down: nothing recorded
    _submit(client, token, _person("Dee Ro"))
    assert fake.asked == [] and _rows(app_engine, sid)["Dee Ro"].checked_at is None


def test_ipv4_wrapped_in_ipv6_is_refused(monkeypatch):
    """Security review (2026-10-19): a private IPv4 address must not pass for public inside an IPv6 one."""
    for bad in ("::7f00:1", "::a00:1", "::ffff:10.0.0.1", "64:ff9b::a00:1", "64:ff9b:1::a00:1", "2002:a00:1::1", "2001:0:4136:e378::1"):
        _dns(monkeypatch, {("wrap.com", "MX"): ["mx.wrap.com."], ("mx.wrap.com", "AAAA"): [bad]})
        assert cp._mail_hosts_public("wrap.com") is False, bad


def test_too_many_mail_hosts_are_refused_and_the_lookup_has_one_deadline(monkeypatch):
    many = [f"mx{i}.many.com." for i in range(cp.MX_HOSTS + 1)]
    _dns(monkeypatch, {("many.com", "MX"): many, **{(h.rstrip("."), "A"): ["142.250.27.26"] for h in many}})
    assert cp._mail_hosts_public("many.com") is False
    # Every lookup is given only what is left of DNS_SECONDS, and none starts once it is spent.
    fake = _dns(monkeypatch, {("ok.com", "MX"): ["mx.ok.com."], ("mx.ok.com", "A"): ["142.250.27.26"]})
    lifetimes = []
    real = fake.__call__
    monkeypatch.setattr(dns.resolver, "resolve", lambda n, k, lifetime=None: (lifetimes.append(lifetime), real(n, k))[1])
    assert cp._mail_hosts_public("ok.com") is True
    assert all(0 < t <= cp.DNS_SECONDS for t in lifetimes) and lifetimes == sorted(lifetimes, reverse=True)
    monkeypatch.setattr(cp, "DNS_SECONDS", 0)
    assert cp._mail_hosts_public("ok.com") is None                               # spent: try again later


def test_no_rejected_guess_ever_comes_back_whatever_the_pattern(client, app_engine, monkeypatch):
    """Codex on PR 296: only the last rejected address was kept, so reject A, change the pattern, reject B, restore
    A brought A back to be asked again."""
    token, sid = _people_student(client, app_engine)
    fake = _on(monkeypatch, FakeReacher({"ben.ito@clay.com": _said("invalid"), "bito@clay.com": _said("invalid")}))
    for examples in (EXAMPLES, [{"name": "Kim Park", "email": "kpark@clay.com"}], EXAMPLES):
        got, err = _call(client, token, "submit_people", {"company": "Clay", "people": [_person("Ben Ito")],
                                                          "pattern_examples": examples})
        assert not err, got
    assert fake.asked == ["ben.ito@clay.com", "bito@clay.com"]                 # A, then B; A never again
    row = _rows(app_engine, sid)["Ben Ito"]
    assert row.email is None and row.email_basis is None


def test_a_new_message_goes_to_an_apollo_address_before_a_verified_one(client, app_engine):
    """Codex on PR 296: verified tied with Apollo in the real ordering, so archetype and recency could put it first."""
    token, sid = _people_student(client, app_engine)
    with student_scope(app_engine, sid) as c:
        for key, name, title, email, basis, ago in (("p:a", "Ann Apo", "Engineer", "ann@clay.com", "apollo", 9),
                                                    ("p:v", "Vic Ver", "Engineering Manager", "vic@clay.com", "verified", 0)):
            c.execute(text("INSERT INTO people (student_id, person_key, name, title, company, company_key, archetype, "
                           "source_url, email, email_basis, why, found_at) VALUES (:s, :k, :n, :t, 'Clay', 'clay', "
                           ":a, 'https://clay.com/team', :e, :b, '', now() - make_interval(days => :d))"),
                      {"s": sid, "k": key, "n": name, "t": title, "a": cp.careers_contacts.classify(title), "e": email,
                       "b": basis, "d": ago})
        for kw in ({"limit": 5}, {"limit": 0, "per_company": 5}):
            got = cp.new_messages(c, sid, ["clay"], **kw)
            assert [m["ref"] for m in got][:2] == ["p:a", "p:v"], kw
            assert all(m["channel"] == "email" for m in got)                   # rank 2 still means LinkedIn only


def test_the_students_check_count_is_private_and_exported(owner_engine):
    """Codex on PR 296: reacher_students had no row security, so the export (which reads through it) left it out."""
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT relrowsecurity FROM pg_class WHERE relname = 'reacher_students'")).scalar_one()
    from studybuddy_server import account
    assert "reacher_students" in account.EXPORTED
