"""Extension first (decision 2026-11-27): the landing page and /signup lead with Add StudyBuddy to Chrome, the page the
extension opens is the sign-up, a press made signed out connects Canvas by itself only for an account made after it,
and the page after Canvas offers the three chats with the next step in one line."""
import time
from urllib.parse import parse_qs, urlsplit

from sqlalchemy import text

from studybuddy_server import auth, onboarding
from tests.server.test_app import _csrf, _sign_in, client  # noqa: F401  (client is a fixture)
from tests.server.test_onboarding_rework import STORE, _yu

MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
PHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/131.0 Mobile/15E148"
SAFARI = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15"


def _start(client, ua=MAC):
    return client.get("/canvas/ext/start", headers={"user-agent": ua})


def _sid(client, app_engine):
    return auth.resolve(app_engine, client.cookies.get(auth.COOKIE))


def test_the_landing_page_leads_with_add_studybuddy_to_chrome(client):  # noqa: F811
    page = client.get("/").text
    assert 'href="/canvas/ext/start">Add StudyBuddy to Chrome' in page and 'href="/signup"' not in page


def test_signup_on_chrome_leads_with_add_studybuddy_to_chrome_and_keeps_sign_in(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(onboarding, "EXTENSION_URL", STORE)
    page = client.get("/signup", headers={"user-agent": MAC}).text
    assert "href='/canvas/ext/start'" in page and "Add StudyBuddy to Chrome" in page
    assert "Start in Muse" not in page, "the chat comes after Canvas now"
    assert "Already have StudyBuddy?" in page and "/auth/google" in page
    other = client.get("/signup", headers={"user-agent": SAFARI}).text
    assert "Add StudyBuddy to Chrome" not in other and "Chrome on your Mac or PC" in other


def test_the_landing_press_opens_the_store_signed_out_and_remembers_it(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(onboarding, "EXTENSION_URL", STORE)
    r = _start(client)
    assert r.status_code == 303 and r.headers["location"] == STORE
    assert client.cookies.get("studybuddy_ext_intent")


def test_a_phone_or_another_browser_is_sent_to_a_computer(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(onboarding, "EXTENSION_URL", STORE)
    for ua in (PHONE, SAFARI):
        r = _start(client, ua)
        assert r.status_code == 303 and r.headers["location"] == "/signup"
        assert not client.cookies.get("studybuddy_ext_intent")
    monkeypatch.setattr(onboarding, "EXTENSION_URL", "")
    assert _start(client).headers["location"] == "/signup", "no listing yet: nothing to add"


def test_the_page_the_extension_opens_is_the_sign_up_with_no_account_chooser(client):  # noqa: F811
    r = client.get("/canvas/ext/connect")
    assert r.status_code == 303 and r.headers["location"] == "/auth/google?new=1"
    google = urlsplit(client.get("/auth/google?new=1").headers["location"])
    assert "prompt" not in parse_qs(google.query), "one Google account: no chooser at sign-up"
    assert "drive.file" in parse_qs(google.query)["scope"][0], "Docs stays at sign-in"
    again = urlsplit(client.get("/auth/google").headers["location"])
    assert parse_qs(again.query)["prompt"] == ["select_account"], "Sign in keeps the chooser"


def test_a_landing_press_connects_a_new_account_by_itself(client, app_engine, owner_engine, monkeypatch):  # noqa: F811
    monkeypatch.setattr(onboarding, "EXTENSION_URL", STORE)
    _start(client)
    issued = int(client.cookies.get("studybuddy_ext_intent").split(".")[0])
    _sign_in(client)                                  # the sign-up, after the store and the install: seconds later
    sid = _sid(client, app_engine)
    _yu(owner_engine, sid)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET created_at = to_timestamp(:t) WHERE id = :s"), {"t": issued + 20, "s": sid})
    page = client.get("/canvas/ext/connect").text
    assert "data-auto" in page
    auto = page.split("name=auto value='")[1].split("'")[0]
    done = client.post("/canvas/ext/connect", data={"csrf": _csrf(client), "auto": auto})
    assert "studybuddy-extension-token" in done.text
    assert "data-auto" not in client.get("/canvas/ext/connect").text, "one auto-connect per press"


def test_a_landing_press_never_connects_an_older_account(client, app_engine, owner_engine, monkeypatch):  # noqa: F811
    monkeypatch.setattr(onboarding, "EXTENSION_URL", STORE)
    _sign_in(client)
    sid = _sid(client, app_engine)
    _yu(owner_engine, sid)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET created_at = now() - interval '2 hours' WHERE id = :s"), {"s": sid})
    cookie = client.cookies.get(auth.COOKIE)
    client.cookies.clear()
    _start(client)                                    # a press made signed out, as a planted one would be
    client.cookies.set(auth.COOKIE, cookie)
    page = client.get("/canvas/ext/connect").text
    assert "Connect Chrome to StudyBuddy?" in page and "data-auto" not in page


def test_a_run_out_or_forged_landing_press_is_no_press(client, app_engine, owner_engine, monkeypatch):  # noqa: F811
    monkeypatch.setattr(onboarding, "EXTENSION_URL", STORE)
    _start(client)
    good = client.cookies.get("studybuddy_ext_intent")
    issued, mac = good.split(".")
    _sign_in(client)
    _yu(owner_engine, _sid(client, app_engine))
    for bad in (f"{int(issued) - 31 * 60}.{mac}", f"{issued}.{'0' * 64}"):
        for c in [c for c in client.cookies.jar if c.name == "studybuddy_ext_intent"]:
            client.cookies.jar.clear(c.domain, c.path, c.name)
        client.cookies.set("studybuddy_ext_intent", bad, path="/canvas/ext")
        assert "data-auto" not in client.get("/canvas/ext/connect").text


def test_with_no_chat_the_page_after_canvas_offers_the_three_chats(client, app_engine, owner_engine):  # noqa: F811
    _sign_in(client)
    _yu(owner_engine, _sid(client, app_engine))
    page = client.post("/canvas/ext/connect", data={"csrf": _csrf(client)}).text
    muse, claude, gpt = (page.index(f"name=chat value={c}>") for c in ("muse", "claude", "chatgpt"))
    assert muse < claude < gpt and page.count("action='/chat/open'") == 3
    assert "Open Muse" in page and "Use Claude" in page and "Use ChatGPT" in page
    assert "Next: Muse opens with your setup message. Press send and StudyBuddy sets up your classes." in page
    assert "Add custom MCP server" in page, "ChatGPT's form, field by field, under Use ChatGPT"
    assert "data-go" not in page, "the page stays: the extension never opens the chat by itself"


def test_an_account_made_in_the_presss_own_second_is_not_after_it(client, app_engine, owner_engine, monkeypatch):  # noqa: F811
    """Codex gate pass 1, P1: the press is signed to the second, so an account made inside that second may predate
    it. Only an account made a whole second after the press counts as new."""
    monkeypatch.setattr(onboarding, "EXTENSION_URL", STORE)
    _start(client)
    issued = int(client.cookies.get("studybuddy_ext_intent").split(".")[0])
    _sign_in(client)
    sid = _sid(client, app_engine)
    _yu(owner_engine, sid)
    for offset, auto in ((0.0, False), (0.9, False), (1.0, True), (5.0, True)):
        with owner_engine.begin() as c:
            c.execute(text("UPDATE students SET created_at = to_timestamp(:t) WHERE id = :s"),
                      {"t": issued + offset, "s": sid})
        assert ("data-auto" in client.get("/canvas/ext/connect").text) is auto, offset


def test_with_no_listing_signup_offers_google_not_a_dead_button(client, monkeypatch):  # noqa: F811
    """Codex gate pass 1, P2: before the store listing is set, Add StudyBuddy to Chrome would only come back here."""
    monkeypatch.setattr(onboarding, "EXTENSION_URL", "")
    page = client.get("/signup", headers={"user-agent": MAC}).text
    assert "/canvas/ext/start" not in page and "href='/auth/google'" in page and "Continue with Google" in page


def test_signup_lets_a_student_who_already_added_studybuddy_go_on(client, monkeypatch):  # noqa: F811
    """Codex gate pass 2, P2: installed, then the sign-up tab closed: the store would not open it again."""
    monkeypatch.setattr(onboarding, "EXTENSION_URL", STORE)
    page = client.get("/signup", headers={"user-agent": MAC}).text
    assert "Already added? <a href='/canvas/ext/connect'>Connect</a>" in page


def test_the_shared_guide_names_the_canvas_step_for_muse_too(client):  # noqa: F811
    """Whole-train review P3-1: setup.md's end is muse.md's end, where step 1 is adding StudyBuddy to Muse."""
    for path in ("/setup.md", "/muse.md"):
        md = client.get(path).text
        shared = md[md.index("## Each run"):]
        assert "back to step" not in shared and "**Add StudyBuddy to Chrome**" in shared, path


def test_open_muse_still_copies_the_message():
    """Whole-train review P3-2: ?prompt= is undocumented, so the press copies the message too."""
    page = onboarding.chat_choice("https://studybuddy.test", "<csrf>")
    muse = page[:page.index("Open Muse")]
    assert f"data-copies='{onboarding.esc(onboarding.muse_prompt('https://studybuddy.test'))}'" in muse[muse.rindex("<form"):]
