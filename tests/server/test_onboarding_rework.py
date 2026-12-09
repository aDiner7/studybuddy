"""The onboarding rework (Ari, 2026-11-26): chat-first is the way in, /signup starts in a chat (Muse first), the
setup page is Canvas then the chat, a student who pressed Add StudyBuddy to Chrome is connected without a second click,
the page after Canvas sends them back to their chat, and muse.md shares setup.md's rules."""
from pathlib import Path

from sqlalchemy import text

from studybuddy_server import auth, onboarding, site
from tests.server.test_app import _csrf, _sign_in, client  # noqa: F401  (client is a fixture)
from tests.server.test_connector import _connect
from tests.server.test_onboarding_in_muse import MUSE_REDIRECT

STORE = "https://chromewebstore.google.com/detail/studybuddy/x"


def _v(**kw) -> onboarding.Setup:
    base = dict(email="a@y.edu", state="active", base_url="https://studybuddy.test", hidden="<csrf>", canvas_user_id=None,
                canvas_origin="https://yu.instructure.com")
    return onboarding.Setup(**{**base, **kw})


def test_signup_leads_with_add_studybuddy_to_chrome(monkeypatch):
    """Extension first (decision 2026-11-27) supersedes /signup starting in a chat (2026-11-26)."""
    monkeypatch.setattr(onboarding, "EXTENSION_URL", STORE)
    page = onboarding.signup("https://studybuddy.test")
    assert page.count("class='btn primary'") == 1 and "href='/canvas/ext/start'>Add StudyBuddy to Chrome" in page
    assert "Start in Muse" not in page and "muse.ai" not in page
    assert "/auth/google" in page, "a returning student can still sign in"
    # The link preview says the extension, not the paste step extension first removed (2026-12-01).
    assert "paste" not in onboarding.SIGNUP_DESC and "Chrome extension on a computer" in onboarding.SIGNUP_DESC


def test_the_site_wizard_has_no_questions_step():
    v = _v(canvas_user_id=1, goal=None)
    assert onboarding.Guided.order(v) == ["canvas", "agent"]
    assert onboarding.current_step(v) == "agent", "no goal gate before the agent"
    assert onboarding.Guided.order(_v(agent_path=True)) == ["canvas", "claude"]


def test_chrome_gets_the_extension_and_no_browser_gets_a_token(monkeypatch):
    """Decision 2026-11-27: StudyBuddy for Canvas is the only way in. Chrome on a computer adds it; any other browser is
    sent to Chrome on a computer; nothing anywhere offers a token."""
    monkeypatch.setattr(onboarding, "EXTENSION_URL", STORE)
    _, _, body = onboarding.canvas_block(_v(chrome=True))
    assert "action='/canvas/ext/add'" in body and "target=_blank" in body and "Add StudyBuddy to Chrome" in body
    _, _, other = onboarding.canvas_block(_v())
    assert "Chrome on your computer" in other and "Add StudyBuddy to Chrome" not in other
    for url in (STORE, ""):
        monkeypatch.setattr(onboarding, "EXTENSION_URL", url)
        for page in (onboarding.canvas_block(_v(chrome=True))[2], onboarding.canvas_block(_v())[2]):
            assert "token" not in page.lower() and "/onboarding/canvas" not in page


def _yu(owner_engine, sid):
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET university_id = (SELECT id FROM universities WHERE slug = 'yu') "
                       "WHERE id = :s"), {"s": sid})


def test_add_studybuddy_to_chrome_remembers_the_press_and_connect_then_goes_by_itself(client, app_engine, owner_engine,  # noqa: F811
                                                                                monkeypatch):
    monkeypatch.setattr(onboarding, "EXTENSION_URL", STORE)
    _sign_in(client)
    _yu(owner_engine, auth.resolve(app_engine, client.cookies.get(auth.COOKIE)))
    assert client.post("/canvas/ext/add", data={"csrf": "wrong"}).status_code == 403
    opened = client.get("/canvas/ext/add")
    assert opened.status_code == 303 and opened.headers["location"] == STORE, "a visit still reaches the store"
    assert "studybuddy_ext_intent" not in client.cookies, "but only a post with the CSRF token marks the press"
    plain = client.get("/canvas/ext/connect").text
    assert "Connect Chrome to StudyBuddy?" in plain and "data-auto" not in plain, "no press, no auto-connect"
    r = client.post("/canvas/ext/add", data={"csrf": _csrf(client)})
    # A page that navigates, not a 303: the CSP's form-action would stop a redirect to the store (Codex gate pass 2).
    assert r.status_code == 200 and f"data-next='{STORE}'" in r.text
    assert client.cookies.get("studybuddy_ext_intent")
    page = client.get("/canvas/ext/connect").text
    assert "Connect Chrome to StudyBuddy?" in page and "data-auto" in page and "extension-connect.js" in page
    done = client.post("/canvas/ext/connect", data={"csrf": _csrf(client)})
    assert "studybuddy-extension-token" in done.text
    assert not client.cookies.get("studybuddy_ext_intent"), "one auto-connect per press"
    assert "data-auto" not in client.get("/canvas/ext/connect").text


def test_without_a_listing_there_is_nothing_to_add(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(onboarding, "EXTENSION_URL", "")
    _sign_in(client)
    assert client.post("/canvas/ext/add", data={"csrf": _csrf(client)}).status_code == 404


def test_after_canvas_the_student_goes_back_to_their_chat(client, app_engine, owner_engine):  # noqa: F811
    _sign_in(client)
    _yu(owner_engine, auth.resolve(app_engine, client.cookies.get(auth.COOKIE)))
    before = client.post("/canvas/ext/connect", data={"csrf": _csrf(client)}).text
    assert "Back to" not in before and "action='/chat/open'" in before and "data-go" not in before, \
        "no chat connected yet: the three chats, and the page stays (decision 2026-11-27)"
    _connect(client, "Muse", MUSE_REDIRECT)
    after = client.post("/canvas/ext/connect", data={"csrf": _csrf(client)}).text
    assert "Back to Muse" in after and "muse.ai/?prompt=Set%20me%20up%20with%20StudyBuddy." in after


def test_the_set_page_opens_the_chat_with_the_message_typed():
    for key, name, url in (("muse", "Muse", "https://muse.ai/?prompt=Set%20me%20up%20with%20StudyBuddy."),
                           ("claude", "Claude", "https://claude.ai/new?q=Set%20me%20up%20with%20StudyBuddy."),
                           ("chatgpt", "ChatGPT", "https://chatgpt.com/?q=Set%20me%20up%20with%20StudyBuddy.")):
        assert onboarding.back_to_chat(key) == (name, url)
        page = onboarding.chat_done(_v(canvas_user_id=1, agent_path=True, agent=key, agent_chosen=True))
        assert f"Back to {name}" in page and url in page
    assert onboarding.back_to_chat("") is None


def test_muse_md_takes_its_rules_from_setup_md():
    setup, muse = site.setup("https://studybuddy.test"), site.muse("https://studybuddy.test")
    shared = setup.split("<!-- shared -->", 1)[1].strip()
    assert shared and shared in muse, "one source: the rules and links after the marker"
    for body in (setup, muse):
        assert "{base}" not in body and "{shared}" not in body
        assert "/signup" not in body, "chat-first is the only way in the guides"
        assert "Back to" in body and "didn't work?" not in body and "New Access Token" not in body
        # Items 4 and 5 are Ari's to decide: no guide says nightly is on or setup is saved by itself.
        assert "already on" not in body and "defaults saved" not in body


def test_the_guides_keep_the_token_rule():
    static = Path(onboarding.__file__).parent / "static"
    for f in ("setup.md", "muse.md"):
        assert "Never ask for a Canvas token" in (static / f).read_text(), f


def test_a_press_is_one_students_and_another_account_never_connects_by_itself(client, app_engine, owner_engine,  # noqa: F811
                                                                             monkeypatch):
    """Codex gate pass 1, P1: the press is bound to the student (and their school's Canvas) who made it: a press
    signed for another account in this browser is no press here."""
    import hashlib
    import hmac
    import time
    import uuid
    monkeypatch.setattr(onboarding, "EXTENSION_URL", STORE)
    _sign_in(client)
    _yu(owner_engine, auth.resolve(app_engine, client.cookies.get(auth.COOKIE)))
    issued = int(time.time())
    other = f"ext-intent|{uuid.uuid4()}|https://yu.instructure.com|{issued}"
    theirs = f"{issued}.{hmac.new(b'csrf-secret', other.encode(), hashlib.sha256).hexdigest()}"
    client.cookies.set("studybuddy_ext_intent", theirs, path="/canvas/ext")
    assert "data-auto" not in client.get("/canvas/ext/connect").text
    forged = client.post("/canvas/ext/connect", data={"csrf": _csrf(client), "auto": theirs})
    assert "studybuddy-extension-token" not in forged.text and "Connect Chrome to StudyBuddy?" in forged.text
    for c in [c for c in client.cookies.jar if c.name == "studybuddy_ext_intent"]:
        client.cookies.jar.clear(c.domain, c.path, c.name)
    client.post("/canvas/ext/add", data={"csrf": _csrf(client)})           # this student's own press
    assert "data-auto" in client.get("/canvas/ext/connect").text


def test_an_auto_connect_counts_once_and_only_while_the_press_is_fresh(client, app_engine, owner_engine,  # noqa: F811
                                                                      monkeypatch):
    """Codex gate pass 1, P2: a second Connect page, or one rendered before the press ran out, does not go by
    itself after the press is used: its post is refused back to the question, and nothing is issued."""
    monkeypatch.setattr(onboarding, "EXTENSION_URL", STORE)
    _sign_in(client)
    _yu(owner_engine, auth.resolve(app_engine, client.cookies.get(auth.COOKIE)))
    client.post("/canvas/ext/add", data={"csrf": _csrf(client)})
    page = client.get("/canvas/ext/connect").text
    assert "data-until=" in page, "the page knows when the press runs out"
    auto = page.split("name=auto value='")[1].split("'")[0]
    first = client.post("/canvas/ext/connect", data={"csrf": _csrf(client), "auto": auto})
    assert "studybuddy-extension-token" in first.text
    again = client.post("/canvas/ext/connect", data={"csrf": _csrf(client), "auto": auto})
    assert "studybuddy-extension-token" not in again.text and "Connect Chrome to StudyBuddy?" in again.text
    assert "studybuddy-extension-token" in client.post("/canvas/ext/connect", data={"csrf": _csrf(client)}).text, \
        "a press of Connect itself still connects"


def test_a_malformed_press_is_no_press_and_never_an_error(client, app_engine, owner_engine, monkeypatch):  # noqa: F811
    """Codex gate pass 2, P3: a cookie or form value that is not a press is ignored, never a 500."""
    monkeypatch.setattr(onboarding, "EXTENSION_URL", STORE)
    _sign_in(client)
    _yu(owner_engine, auth.resolve(app_engine, client.cookies.get(auth.COOKIE)))
    # The test client sends ASCII cookies only; a form carries the rest, and both go through the same shape check.
    for bad in ("\u00b2.abc", "1700000000.\u00e9\u00e9", "x" * 500, "1700000000", "17000000\u00b200.ab"):
        client.cookies.set("studybuddy_ext_intent", bad if bad.isascii() else "1700000000.zz", path="/canvas/ext")
        page = client.get("/canvas/ext/connect")
        assert page.status_code == 200 and "data-auto" not in page.text, repr(bad)
        post = client.post("/canvas/ext/connect", data={"csrf": _csrf(client), "auto": bad})
        assert post.status_code == 200 and "studybuddy-extension-token" not in post.text, repr(bad)
        for c in [c for c in client.cookies.jar if c.name == "studybuddy_ext_intent"]:
            client.cookies.jar.clear(c.domain, c.path, c.name)


def test_a_press_made_before_the_school_is_known_still_connects_by_itself_after_the_choice(client, app_engine,  # noqa: F811
                                                                                         owner_engine, monkeypatch):
    """Codex gate pass 3, P2: a student with no school presses Add, the install opens the chooser, they pick their
    school: Connect then goes by itself, as for a known school. A press for a known school stays bound to it."""
    monkeypatch.setattr(onboarding, "EXTENSION_URL", STORE)
    _sign_in(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    client.post("/canvas/ext/add", data={"csrf": _csrf(client)})           # no school yet
    assert "Choose your school" in client.get("/canvas/ext/connect").text
    _yu(owner_engine, sid)                                                  # the chooser's pick
    assert "data-auto" in client.get("/canvas/ext/connect").text
    client.post("/canvas/ext/add", data={"csrf": _csrf(client)})           # pressed again, now for YU
    with owner_engine.begin() as c:                                        # a press for a known school...
        c.execute(text("UPDATE students SET university_id = (SELECT id FROM universities WHERE canvas_origin <> '' "
                       "AND slug <> 'yu' ORDER BY slug LIMIT 1) WHERE id = :s"), {"s": sid})
    assert "data-auto" not in client.get("/canvas/ext/connect").text, "...is not one for another school"


def test_the_chat_sends_a_student_to_the_extension_and_never_a_token(monkeypatch):
    """Decision 2026-11-27: whoami's Canvas steps are the extension's alone, listed or not: the setup page in Chrome
    on a computer, Add StudyBuddy to Chrome, Back to the chat after."""
    from studybuddy_server import tools
    for url in (STORE, ""):
        monkeypatch.setattr(onboarding, "EXTENSION_URL", url)
        g = tools.canvas_guide("https://studybuddy.test", "https://yu.instructure.com")
        button = "Add StudyBuddy to Chrome" if url else "Connect Canvas"           # the page's own (Codex pass 6)
        assert g.index("https://studybuddy.test/onboarding") < g.index(button)
        assert "Back to" in g and "Chrome on a Mac or PC" in g and "Never ask for a Canvas token" in g
        assert "New Access Token" not in g and "paste it" not in g


IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
          "Version/18.0 Mobile/15E148 Safari/604.1")
ANDROID_CHROME = ("Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/131.0.0.0 Mobile Safari/537.36")
DESKTOP_CHROME = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/131.0.0.0 Safari/537.36")


def test_a_phone_cannot_sign_up_and_is_sent_to_a_computer(client, monkeypatch):  # noqa: F811
    """Decision 2026-11-27: StudyBuddy for Canvas needs Chrome on a computer, so /signup on a phone starts nothing."""
    monkeypatch.setattr(onboarding, "EXTENSION_URL", STORE)
    for ua in (IPHONE, ANDROID_CHROME):
        page = client.get("/signup", headers={"user-agent": ua}).text
        main = page[page.index("<main"):page.index("</main>")]          # the site's header keeps Sign in for others
        assert "Start StudyBuddy on your computer" in main and "Chrome on a Mac or PC" in main, ua
        assert "Start in Muse" not in main and "/auth/google" not in main, ua
    desktop = client.get("/signup", headers={"user-agent": DESKTOP_CHROME}).text
    assert "Add StudyBuddy to Chrome" in desktop and "Start StudyBuddy on your computer" not in desktop
    assert onboarding.is_phone(IPHONE) and onboarding.is_phone(ANDROID_CHROME) and not onboarding.is_phone(DESKTOP_CHROME)
    assert onboarding.is_chrome(DESKTOP_CHROME) and not onboarding.is_chrome(ANDROID_CHROME)


def test_setup_on_a_phone_stops_until_canvas_is_linked(client):  # noqa: F811
    """A student signed up from their chat on a phone (the chat's Connect page is the sign-up) is told to finish on
    a computer; once Canvas is linked, a phone sees setup as usual."""
    from tests.server.test_onboarding import _link
    _sign_in(client)
    page = client.get("/onboarding", headers={"user-agent": IPHONE}).text
    assert "Start StudyBuddy on your computer" in page and "Connect Canvas" not in page
    assert "Start StudyBuddy on your computer" not in client.get("/onboarding", headers={"user-agent": DESKTOP_CHROME}).text
    _link(client)
    assert "Start StudyBuddy on your computer" not in client.get("/onboarding", headers={"user-agent": IPHONE}).text


def test_replay_setup_has_the_same_steps_as_setup():
    """Codex pass 6, P2 (an earlier pass's finding): Replay setup from Settings kept the questions and calendar steps
    that setup dropped on 2026-11-26. It takes the guided page's order."""
    for agent_path in (False, True):
        v = _v(canvas_user_id=1, agent_path=agent_path)
        v.replay = True
        page = onboarding.render(v)
        assert "I usually study" not in page and "Subscribe your calendar" not in page, agent_path


def test_the_chat_names_the_buttons_the_page_shows(monkeypatch):
    """Codex pass 6, P2: with no listing set the page has no Add StudyBuddy to Chrome; whoami says what it does show."""
    from studybuddy_server import tools
    monkeypatch.setattr(onboarding, "EXTENSION_URL", "")
    plain = tools.canvas_guide("https://studybuddy.test", "https://yu.instructure.com")
    assert "Add StudyBuddy to Chrome" not in plain and "Connect Canvas" in plain and "Chrome Web Store" in plain
    monkeypatch.setattr(onboarding, "EXTENSION_URL", STORE)
    assert "Add StudyBuddy to Chrome" in tools.canvas_guide("https://studybuddy.test", "https://yu.instructure.com")
