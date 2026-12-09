"""Session replay (decision 2026-09-17): off until STUDYBUDDY_POSTHOG_KEY is set;
on, only the dashboard carries it, the script is StudyBuddy's own file, the
Settings tab is never recorded, and the student is an opaque id."""
import dataclasses
import uuid

import pytest
from fastapi.testclient import TestClient

from studybuddy_server import assets, auth
from studybuddy_server.app import Deps, create_app
from tests.server.test_dashboard import _seed, _settings  # noqa: F401

KEY = "phc_test"


def _client(app_engine, url, **over):
    deps = Deps(settings=dataclasses.replace(_settings(url), **over), engine=app_engine,
                verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, "d@y.edu", "Dee"),
                prove=lambda o, t: "4242")
    return TestClient(create_app(deps), follow_redirects=False)


@pytest.fixture
def client(app_engine, migrated_db):
    return _client(app_engine, migrated_db["app"], posthog_key=KEY)


def test_off_by_default_the_page_and_the_policy_are_as_before(app_engine, owner_engine, migrated_db):
    quiet = _client(app_engine, migrated_db["app"])
    _seed(owner_engine, app_engine, quiet)
    r = quiet.get("/")
    assert "replay.js" not in r.text and "posthog" not in r.text
    assert "posthog" not in r.headers["content-security-policy"]
    assert "connect-src" not in r.headers["content-security-policy"]


def test_on_the_dashboard_carries_coasts_own_copy_and_an_opaque_id(client, owner_engine, app_engine):
    sid = _seed(owner_engine, app_engine, client)
    page = client.get("/").text
    assert f"<script defer src='{assets.url('posthog.js')}'></script>" in page
    assert (f"<script defer src='{assets.url('replay.js')}' data-key='{KEY}' data-host='https://us.i.posthog.com' "
            f"data-id='{sid}'></script>") in page
    assert "d@y.edu" not in page.split("replay.js")[1].split("</script>")[0], "never the email"
    assert page.index("posthog.js") < page.index("replay.js"), "the library is there when the setup runs"
    assert client.get(assets.url("replay.js")).status_code == 200
    assert client.get(assets.url("posthog.js")).headers["content-type"].startswith("text/javascript")


def test_on_the_policy_lets_the_page_post_out_and_load_nothing_in(client, owner_engine, app_engine):
    _seed(owner_engine, app_engine, client)
    csp = client.get("/").headers["content-security-policy"]
    assert "connect-src 'self' https://*.posthog.com" in csp and "worker-src 'self' blob:" in csp
    assert "script-src" not in csp and csp.startswith("default-src 'self';"), "scripts still come from StudyBuddy alone"


def test_settings_is_never_recorded_and_only_the_nav_is_legible(client, owner_engine, app_engine):
    _seed(owner_engine, app_engine, client)
    page = client.get("/").text
    groups = __import__("re").findall(r"<section data-page=settings([^>]*)>", page)
    assert len(groups) >= 5 and all("ph-no-capture" in g for g in groups), "every Settings group, 2026-09-29"
    setup = client.get(assets.url("replay.js")).text
    assert 'maskTextSelector: "*"' in setup and "maskAllInputs: true" in setup
    assert 'el.closest(".pgbtn") ? text' in setup, "legible: the nav's own buttons, nothing a student wrote"


def test_the_pages_outside_the_dashboard_carry_no_replay(client, owner_engine, app_engine):
    assert "replay.js" not in client.get("/").text, "the marketing page, signed out"
    _seed(owner_engine, app_engine, client)
    about = client.get("/about")
    assert about.status_code == 301 and "replay.js" not in about.text
    for path in ("/privacy", "/onboarding"):
        assert "replay.js" not in client.get(path).text, path
