"""A friend's referral link opens a welcome page (Ari, 2026-11-17): who invited them, by first name only, what StudyBuddy
is in a few lines, the free rule, and one button into sign-up, with the referral remembered as before."""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from studybuddy_server import auth, billing
from studybuddy_server.app import Deps, create_app
from tests.server.test_billing import LINK, _settings, _student


@pytest.fixture
def visitor(app_engine, billing_engine, migrated_db):
    deps = Deps(settings=_settings(migrated_db["app"]), engine=app_engine, billing=billing_engine, **LINK,
                verify=lambda c, uri: auth.GoogleIdentity(uuid.uuid4().hex, f"v{uuid.uuid4().hex[:6]}@y.edu", "V"))
    return TestClient(create_app(deps), follow_redirects=False)


def _referrer(owner_engine, app_engine, name):
    sid = _student(owner_engine, f"r{uuid.uuid4().hex[:6]}@y.edu")
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET name = :n WHERE id = :s"), {"n": name, "s": sid})
    return sid, billing.referral_code(app_engine, sid)


def test_the_link_welcomes_the_friend_by_the_referrers_first_name(owner_engine, app_engine, visitor):
    _, code = _referrer(owner_engine, app_engine, "Maya Goldberg")
    r = visitor.get(f"/r/{code}")
    assert r.status_code == 200 and visitor.cookies.get("studybuddy_ref") == code
    page = r.text
    assert "Maya invited you to <span class=\"ser\">StudyBuddy</span>." in page and "Goldberg" not in page
    assert f"action='/r/{code}/accept'" in page and 'type=submit>Accept the invite' in page, \
        "one button: it remembers the note, then the sign-up door"
    # StudyBuddy is totally free (decision 2026-11-21): no week and no friends condition, in any of the three chats
    assert "StudyBuddy is free. It works in Claude, ChatGPT or Muse, and Muse is free to sign up for." in page
    assert "7 days" not in page and "3 friends" not in page
    # the same StudyBuddy the landing page sells (decision 2026-11-23): your AI, in any of the three chats, when you ask
    assert "StudyBuddy connects your Canvas to the AI you already use: Claude, ChatGPT or Muse." in page
    assert "What your AI does with StudyBuddy, when you ask" in page and "Helps when you're stuck" in page
    assert "first drafts" not in page and "What Muse does" not in page and "gives Muse" not in page
    assert '<meta name="robots" content="noindex">' in page, "a person's link is not for search engines"
    assert "landing.css" in page and 'class="gh st-hero"' in page, "the landing page's own look"


def test_the_name_is_escaped(owner_engine, app_engine, visitor):
    _, code = _referrer(owner_engine, app_engine, "<img src=x onerror=alert(1)> Doe")
    page = visitor.get(f"/r/{code}").text
    assert "<img src=x" not in page and "&lt;img" in page


def test_a_referrer_with_no_name_or_an_unknown_code_is_a_friend(owner_engine, app_engine, visitor):
    _, code = _referrer(owner_engine, app_engine, "")
    assert "A friend invited you to <span class=\"ser\">StudyBuddy</span>." in visitor.get(f"/r/{code}").text
    r = visitor.get("/r/cnosuchcode1")
    assert r.status_code == 200 and "A friend invited you to <span class=\"ser\">StudyBuddy</span>." in r.text


def test_a_malformed_code_is_not_remembered(visitor):
    r = visitor.get("/r/NOT-A-CODE")
    assert r.status_code == 200 and visitor.cookies.get("studybuddy_ref") is None
    assert "A friend invited you to <span class=\"ser\">StudyBuddy</span>." in r.text


def test_a_signed_in_visitor_goes_to_their_own_setup(owner_engine, app_engine, visitor):
    _, code = _referrer(owner_engine, app_engine, "Maya Goldberg")
    visitor.get("/auth/google")
    visitor.get(f"/auth/google/callback?code=ok&state={visitor.cookies.get('studybuddy_oauth_state')}")
    r = visitor.get(f"/r/{code}")
    assert r.status_code == 303 and r.headers["location"] == "/onboarding"


def test_a_deleted_referrers_name_is_not_shown(owner_engine, app_engine, visitor):
    sid, code = _referrer(owner_engine, app_engine, "Maya Goldberg")
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'deleted' WHERE id = :s"), {"s": sid})
    assert "Maya" not in visitor.get(f"/r/{code}").text



def test_the_page_wears_the_landing_page_whole(visitor):
    """The welcome page is the landing page's own parts, each closed where the landing page closes it."""
    import re
    page = visitor.get("/r/cnosuchcode1").text
    assert page.count("<header") == page.count("</header>") == 1
    assert page.index("</header>") < page.index('class="gh st-hero"') < page.index('class="sec price-sec"')
    assert page.count("<section") == page.count("</section>") == 2
    assert not re.search(r"<style|\sstyle=", page), "landing.css only"


@pytest.mark.parametrize("name", ["Maya Goldberg", "Maya\tGoldberg", "  Maya Goldberg", "　Maya　Goldberg"])
def test_only_the_first_word_shows_whatever_the_space(owner_engine, app_engine, visitor, name):
    """Codex pass 1: a non-breaking or other Unicode space let the surname through."""
    _, code = _referrer(owner_engine, app_engine, name)
    page = visitor.get(f"/r/{code}").text
    assert "Maya invited you to" in page and "Goldberg" not in page


@pytest.mark.parametrize("name", ["{{WHO}}", "{{HEADER}} x", "{{NEXT}}"])
def test_a_name_shaped_like_a_placeholder_is_just_a_name(owner_engine, app_engine, visitor, name):
    """Codex pass 1: the name was filled in before the template's own placeholders, and was read as one."""
    _, code = _referrer(owner_engine, app_engine, name)
    r = visitor.get(f"/r/{code}")
    assert r.status_code == 200 and f"{name.split()[0]} invited you to" in r.text
    assert r.text.count('<header class="nav"') == 1


@pytest.mark.parametrize("name", ["Maya Goldberg", "Maya\tGoldberg", " Maya Goldberg", "　Maya　Goldberg"])
def test_the_database_returns_the_first_word_alone(owner_engine, app_engine, name):
    """The lookup itself, not only the page's second split, gives out nothing past the first word."""
    _, code = _referrer(owner_engine, app_engine, name)
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT referrer_first_name(:c)"), {"c": code}).scalar() == "Maya"


def test_no_whitespace_character_of_any_kind_carries_the_surname(owner_engine, app_engine):
    """Codex pass 2: the lookup's space class leaned on \\s, which the database's locale decides. Every character
    Python calls whitespace, and the zero-width ones, is tried against the lookup itself."""
    spaces = [chr(i) for i in range(0x110000) if chr(i).isspace()] + ["​", "﻿"]
    assert len(spaces) > 25
    sid, code = _referrer(owner_engine, app_engine, "Maya")
    leaked = []
    with owner_engine.begin() as c:
        for sp in spaces:
            c.execute(text("UPDATE students SET name = :n WHERE id = :s"), {"n": f"{sp}Maya{sp}Goldberg", "s": sid})
            if c.execute(text("SELECT referrer_first_name(:c)"), {"c": code}).scalar() != "Maya":
                leaked.append(hex(ord(sp)))
    assert leaked == []
