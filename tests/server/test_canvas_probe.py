"""Self-serve "my school isn't listed" (decision 2026-10-23): a student whose Canvas is not in the
`universities` table gives its address, StudyBuddy proves it server-side (SSRF-safe, no real network here), and — if
genuine — creates the school and binds them. No student is ever stuck, and the origin allow-list stays intact:
only an origin that now exists in `universities` is ever accepted."""
import uuid

import pytest
from sqlalchemy import text

from studybuddy_server import auth, canvas_probe, extension
from studybuddy_server.db import shared_scope, student_scope
from tests.server.test_dashboard import _csrf, _sign_in, client  # noqa: F401  (client is a fixture)

CANVAS_401 = {"www-authenticate": 'Basic realm="canvas-lms"'}
CANVAS_META = {"x-canvas-meta": "o=courses;n=api_show;b=1234"}


# ---------------------------------------------------------------- normalize_origin

@pytest.mark.parametrize("raw, want", [
    ("canvas.vu.nl", "https://canvas.vu.nl"),
    ("https://school.instructure.com/courses/123", "https://school.instructure.com"),
    ("HTTP://Canvas.Harvard.EDU/", "https://canvas.harvard.edu"),
    ("umich.instructure.com", "https://umich.instructure.com"),
    ("canvas.vu.nl:443", "https://canvas.vu.nl"),
    ("https://a.b.c/x?y=1#z", "https://a.b.c"),
])
def test_normalize_accepts_a_bare_host_or_a_full_url(raw, want):
    assert canvas_probe.normalize_origin(raw) == want


@pytest.mark.parametrize("raw", [
    "javascript:alert(1)", "ftp://x.com", "mailto:a@b.com", "", "   ", "a b.com",
    "https://u:p@evil.com", "canvas.vu.nl:8080", "127.0.0.1", "http://10.0.0.1", "[::1]",
    "localhost", "canvas", "https://canvas.vu.nl\\@evil.com", "x" * 300,
])
def test_normalize_refuses_malformed_input(raw):
    with pytest.raises(canvas_probe.InvalidOrigin):
        canvas_probe.normalize_origin(raw)


# ---------------------------------------------------------------- SSRF vetting

@pytest.mark.parametrize("addr, public", [
    ("8.8.8.8", True), ("2001:4860:4860::8888", True),
    ("127.0.0.1", False), ("10.0.0.1", False), ("192.168.1.1", False), ("169.254.169.254", False),
    ("100.64.0.1", False), ("::1", False), ("fc00::1", False), ("::ffff:10.0.0.1", False),
    ("224.0.0.1", False), ("0.0.0.0", False),
])
def test_public_rejects_every_non_public_address(addr, public):
    assert canvas_probe._public(addr) is public


def test_vet_refuses_a_host_that_resolves_to_a_private_address(monkeypatch):
    monkeypatch.setattr(canvas_probe, "_resolve", lambda host: ["10.0.0.5"])
    with pytest.raises(canvas_probe.Blocked):
        canvas_probe._vet("canvas.internal.example")


def test_vet_refuses_a_host_that_will_not_resolve(monkeypatch):
    import socket
    def boom(host, *a, **k):
        raise socket.gaierror("no such host")
    monkeypatch.setattr(canvas_probe.socket, "getaddrinfo", boom)
    with pytest.raises(canvas_probe.Blocked):
        canvas_probe._vet("nope.example")


def test_vet_refuses_if_any_one_resolved_address_is_private(monkeypatch):
    monkeypatch.setattr(canvas_probe, "_resolve", lambda host: ["8.8.8.8", "127.0.0.1"])
    with pytest.raises(canvas_probe.Blocked):
        canvas_probe._vet("canvas.mixed.example")


# ---------------------------------------------------------------- verify_canvas

def test_verify_accepts_a_canvas_realm_or_canvas_meta():
    assert canvas_probe.verify_canvas("https://canvas.vu.nl",
                                      resolve=lambda h: "8.8.8.8", fetch=lambda ip, h: (401, CANVAS_401)) \
        == "https://canvas.vu.nl"
    assert canvas_probe.verify_canvas("https://x.edu",
                                      resolve=lambda h: "8.8.8.8", fetch=lambda ip, h: (401, CANVAS_META)) \
        == "https://x.edu"


@pytest.mark.parametrize("status, headers", [
    (404, {}),                                    # an unknown *.instructure.com, or google
    (200, {"content-type": "text/html"}),         # a web server that is not Canvas
    (401, {"www-authenticate": 'Basic realm="other"'}),   # a 401 that is not Canvas's
])
def test_verify_refuses_anything_that_is_not_canvas(status, headers):
    with pytest.raises(canvas_probe.NotCanvas):
        canvas_probe.verify_canvas("https://x.edu", resolve=lambda h: "8.8.8.8",
                                   fetch=lambda ip, h: (status, headers))


def test_verify_follows_a_redirect_and_records_the_final_origin():
    seen = []
    def fetch(ip, h):
        seen.append(h)
        if h == "www.final.edu":
            return 301, {"location": "https://canvas.final.edu/login"}
        return 401, CANVAS_401
    assert canvas_probe.verify_canvas("https://www.final.edu", resolve=lambda h: "8.8.8.8", fetch=fetch) \
        == "https://canvas.final.edu"
    assert seen == ["www.final.edu", "canvas.final.edu"], "every hop is re-vetted and re-fetched"


def test_verify_re_vets_a_redirect_target_and_blocks_a_private_one():
    def resolve(host):
        if host == "canvas.vu.nl":
            return "8.8.8.8"
        raise canvas_probe.Blocked("private")        # the redirect target resolves private
    with pytest.raises(canvas_probe.Blocked):
        canvas_probe.verify_canvas("https://canvas.vu.nl", resolve=resolve,
                                   fetch=lambda ip, h: (302, {"location": "https://169.254.169.254.nip.io/"}))


def test_verify_refuses_a_redirect_that_leaves_https():
    with pytest.raises(canvas_probe.NotCanvas):
        canvas_probe.verify_canvas("https://canvas.vu.nl", resolve=lambda h: "8.8.8.8",
                                   fetch=lambda ip, h: (302, {"location": "http://canvas.vu.nl/login"}))


def test_verify_stops_after_two_redirects():
    with pytest.raises(canvas_probe.NotCanvas, match="too many redirects"):
        canvas_probe.verify_canvas("https://a.edu", resolve=lambda h: "8.8.8.8",
                                   fetch=lambda ip, h: (302, {"location": "https://b.edu/"}))


@pytest.mark.parametrize("location", ["https://127.0.0.1/", "https://[broken", "https://x:notaport/"])
def test_verify_refuses_a_bad_redirect_target_without_crashing(location):
    # A redirect to an IP literal, unparseable syntax or a bad port is not Canvas; it must surface as NotCanvas,
    # never an escaping InvalidOrigin or ValueError (which would be a 500).
    with pytest.raises(canvas_probe.NotCanvas):
        canvas_probe.verify_canvas("https://canvas.vu.nl", resolve=lambda h: "8.8.8.8",
                                   fetch=lambda ip, h: (302, {"location": location}))


# ---------------------------------------------------------------- the endpoint

def _sid(client, app_engine):  # noqa: F811
    return auth.resolve(app_engine, client.cookies.get(auth.COOKIE))


def _add(client, url, name=""):  # noqa: F811
    data = {"canvas_url": url, "csrf": _csrf(client)}
    if name:                              # a name is only ever sent to prove the endpoint ignores it
        data["name"] = name
    return client.post("/canvas/ext/school/add", data=data)


def _uni(app_engine, origin):
    with shared_scope(app_engine) as c:
        return c.execute(text("SELECT id, slug, name, timezone, email_domains, added_by_student FROM universities "
                              "WHERE lower(canvas_origin) = lower(:o)"), {"o": origin}).first()


def _school_of(app_engine, sid):
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT university_id FROM students WHERE id = :s"), {"s": sid}).scalar()


def test_a_new_school_is_probed_created_and_bound(client, app_engine, monkeypatch):  # noqa: F811
    _sign_in(client)
    sid = _sid(client, app_engine)
    # A school not in the seed (migration 0138 seeds VU and the US set), so this still exercises creation.
    monkeypatch.setattr(canvas_probe, "verify_canvas", lambda origin: "https://canvas.newschool-demo.example")
    # A name is posted on purpose: the endpoint must ignore it and name the school by its Canvas host.
    r = _add(client, "canvas.newschool-demo.example", name="Harvard University")
    assert r.status_code == 303 and r.headers["location"] == "/canvas/ext/connect"
    uni = _uni(app_engine, "https://canvas.newschool-demo.example")
    assert uni is not None and uni.slug == "canvas-newschool-demo-example"
    assert uni.name == "canvas.newschool-demo.example", "a self-serve school is named by its Canvas host"
    assert uni.name != "Harvard University", "a posted name is ignored (anti-impersonation)"
    assert uni.added_by_student is True, "a self-serve school is flagged added by a student"
    assert uni.timezone == "UTC" and list(uni.email_domains) == []
    assert _school_of(app_engine, sid) == uni.id


def test_a_seeded_school_is_not_flagged_added_by_student(client, app_engine, monkeypatch):  # noqa: F811
    # Reusing a seeded origin (Yeshiva, 0002/0138) must leave added_by_student false: only the self-serve
    # INSERT sets it true.
    _sign_in(client)
    monkeypatch.setattr(canvas_probe, "verify_canvas", lambda origin: "https://yu.instructure.com")
    assert _add(client, "yu.instructure.com").status_code == 303
    yu = _uni(app_engine, "https://yu.instructure.com")
    assert yu.added_by_student is False, "a seeded/existing school is never flagged added by a student"


def test_a_self_serve_school_shows_its_added_by_student_label_in_search(client, app_engine, monkeypatch):  # noqa: F811
    _sign_in(client)
    monkeypatch.setattr(canvas_probe, "verify_canvas", lambda origin: "https://canvas.labelme-demo.example")
    assert _add(client, "canvas.labelme-demo.example").status_code == 303
    # The host is the name, so searching for it finds the row; the chooser flags it.
    hit = client.get("/canvas/ext/school", params={"school": "canvas.labelme-demo.example"})
    assert hit.status_code == 200
    assert "canvas.labelme-demo.example" in hit.text and "added by a student" in hit.text


def test_a_seeded_school_shows_no_added_by_student_label(client):  # noqa: F811
    _sign_in(client)
    hit = client.get("/canvas/ext/school", params={"school": "Harvard"})
    assert hit.status_code == 200 and "Harvard University" in hit.text
    assert "added by a student" not in hit.text, "a seeded school carries no student label"


def test_search_matches_a_school_by_its_canvas_host(client):  # noqa: F811
    # The chooser search matches canvas_origin too, so a student can find a school by the address they type.
    _sign_in(client)
    hit = client.get("/canvas/ext/school", params={"school": "canvas.harvard.edu"})
    assert hit.status_code == 200 and "Harvard University" in hit.text


def test_an_existing_origin_is_reused_not_duplicated(client, app_engine, monkeypatch):  # noqa: F811
    _sign_in(client)
    sid = _sid(client, app_engine)
    monkeypatch.setattr(canvas_probe, "verify_canvas", lambda origin: "https://yu.instructure.com")
    r = _add(client, "yu.instructure.com")
    assert r.status_code == 303
    with shared_scope(app_engine) as c:
        n = c.execute(text("SELECT count(*) FROM universities WHERE canvas_origin = 'https://yu.instructure.com'")
                      ).scalar()
    assert n == 1, "the seeded Yeshiva row is reused, never a second one"
    yu = _uni(app_engine, "https://yu.instructure.com")
    assert _school_of(app_engine, sid) == yu.id


def test_a_bound_student_is_never_moved(client, app_engine, monkeypatch):  # noqa: F811
    _sign_in(client)
    sid = _sid(client, app_engine)
    extension._link(app_engine, sid, "https://yu.instructure.com", 5150)   # bound to Yeshiva, canvas user pinned
    yu = _uni(app_engine, "https://yu.instructure.com")
    monkeypatch.setattr(canvas_probe, "verify_canvas", lambda origin: "https://canvas.vu.nl")
    r = _add(client, "canvas.vu.nl")
    assert r.status_code == 303
    assert _school_of(app_engine, sid) == yu.id, "a bound student keeps their school"


def test_a_malformed_address_re_renders_the_chooser(client, monkeypatch):  # noqa: F811
    _sign_in(client)
    # Never reach the network: normalize_origin refuses before verify is called.
    monkeypatch.setattr(canvas_probe, "verify_canvas",
                        lambda o: pytest.fail("verify must not run on a malformed address"))
    r = _add(client, "javascript:alert(1)")
    assert r.status_code == 200 and "look like a Canvas address" in r.text


def test_a_non_canvas_address_re_renders_the_chooser(client, monkeypatch):  # noqa: F811
    _sign_in(client)
    def nope(origin):
        raise canvas_probe.NotCanvas("not canvas")
    monkeypatch.setattr(canvas_probe, "verify_canvas", nope)
    r = _add(client, "google.com")
    assert r.status_code == 200 and "look like a Canvas address" in r.text


def test_a_private_address_is_refused_as_not_canvas(client, monkeypatch):  # noqa: F811
    _sign_in(client)
    def blocked(origin):
        raise canvas_probe.Blocked("private")
    monkeypatch.setattr(canvas_probe, "verify_canvas", blocked)
    r = _add(client, "canvas.internal.example")
    assert r.status_code == 200 and "look like a Canvas address" in r.text


def test_the_endpoint_is_rate_limited_per_student(client, monkeypatch):  # noqa: F811
    _sign_in(client)
    monkeypatch.setattr(canvas_probe, "verify_canvas", lambda origin: "https://canvas.vu.nl")
    from studybuddy_server.app import SCHOOL_PROBE_ATTEMPTS
    for _ in range(SCHOOL_PROBE_ATTEMPTS):
        assert _add(client, "canvas.vu.nl").status_code == 303
    blocked = _add(client, "canvas.vu.nl")
    assert blocked.status_code == 200 and "Too many tries" in blocked.text


def test_the_chooser_always_offers_the_custom_form(client):  # noqa: F811
    _sign_in(client)
    page = client.get("/canvas/ext/connect")       # no school yet, so the chooser is shown
    assert page.status_code == 200
    assert "My school isn't listed" in page.text and "/canvas/ext/school/add" in page.text


def test_two_hosts_that_derive_the_same_slug_get_distinct_slugs(client, app_engine, monkeypatch):  # noqa: F811
    _sign_in(client)
    # canvas.a-b.edu and canvas.a.b.edu both derive the base slug "canvas-a-b-edu"; the second is suffixed, never
    # a unique-violation 500.
    monkeypatch.setattr(canvas_probe, "verify_canvas", lambda origin: origin)
    assert _add(client, "canvas.a-b.edu").status_code == 303
    assert _add(client, "canvas.a.b.edu").status_code == 303
    first = _uni(app_engine, "https://canvas.a-b.edu")
    second = _uni(app_engine, "https://canvas.a.b.edu")
    assert first.slug == "canvas-a-b-edu" and second.slug == "canvas-a-b-edu-2"
