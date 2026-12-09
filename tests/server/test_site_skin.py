"""The sign-up flow wears the landing page (Ari, 2026-10-08; white since 2026-11-09, as the landing page):
the landing page's ink, Bricolage and Geist, black pill buttons, on the site only. Inside Claude, setup
keeps the app's look; the site's pages are always white, whatever the student's own theme."""
import re
from pathlib import Path

from studybuddy_server import inclaude
from tests.server.test_connector import REDIRECT, _pkce
from tests.server.test_dashboard import _csrf, _sign_in, client  # noqa: F401

STATIC = Path(__file__).resolve().parents[2] / "src" / "studybuddy_server" / "static"
SKIN = "data-skin=site"


def _skinned(page: str) -> bool:
    return SKIN in page and "/static/skin.css?v=" in page


def test_the_colours_and_fonts_are_the_landing_pages_own():
    """landing.css's white tokens and its two fonts, at the same versions: a landing change that skips the flow fails here."""
    landing, skin = (STATIC / "landing.css").read_text(), (STATIC / "skin.css").read_text()
    white = landing[landing.index("--bg:#fff"):]
    for token in ("--text:#0B1220", "--dim:rgba(11,18,32,.72)", "--faint:rgba(11,18,32,.64)"):
        assert token in white and token.replace("--text", "--ink") in skin
    for font in re.findall(r'src:url\("(landing-(?:bricolage|geist)\.woff2\?v=[0-9a-f]+)"\)', landing):
        assert font in skin
    assert "<style" not in skin and "html[data-skin=site]" in skin and "sky" not in skin.split("*/", 1)[1]


def test_sign_up_and_setup_wear_the_landing_page_in_a_browser(client):
    """Sign-up wears the white landing page (2026-11-09) like the other public pages; setup, signed in,
    keeps the dark skin until the signed-in pages are redone."""
    signup = client.get("/signup").text
    assert not _skinned(signup) and "data-theme=light" in signup and "/static/site.css?v=" in signup
    _sign_in(client)
    page = client.get("/onboarding").text
    assert _skinned(page) and "data-theme=light" in page, "always white, whatever the saved theme"
    assert " style=" not in page and "<style" not in page, "the policy allows nothing inline"


def test_inside_claude_setup_keeps_the_apps_look(client):
    _sign_in(client)
    page = client.get("/onboarding", headers={inclaude.HEADER: inclaude.proof("csrf-secret")}).text
    assert "Set up StudyBuddy" in page and SKIN not in page and "skin.css" not in page


def test_the_consent_and_signed_in_pages_wear_it_too(client):
    _sign_in(client)
    reg = client.post("/oauth/register", json={"client_name": "Claude", "redirect_uris": [REDIRECT]})
    _, challenge = _pkce()
    q = {"client_id": reg.json()["client_id"], "redirect_uri": REDIRECT, "response_type": "code", "state": "s",
         "code_challenge": challenge, "code_challenge_method": "S256", "resource": "http://testserver/mcp"}
    consent = client.get("/oauth/authorize", params=q).text
    assert "Connect Claude to StudyBuddy?" in consent and _skinned(consent)
    handoff = client.post("/oauth/authorize", data={**q, "decision": "approve", "csrf": _csrf(client)}).text
    assert _skinned(handoff), "the page that hands back to Claude"


def test_the_signed_in_page_ends_with_the_account_as_rows():
    """The account, not the work (decision 2026-11-09): Sign out and Delete as rows at the end, Delete in red."""
    from datetime import datetime, timezone
    from studybuddy_server import connect
    from tests.server.test_account_page import _bare
    now = datetime.now(timezone.utc)
    page = connect.account_page(connect.Account(email="s@y.edu", name="", member_no=None, since=None, agent="",
                                                last_call=None, canvas_at=None, now=now),
                                _bare(), "<input type=hidden name=csrf value=x>")
    rows = page.split("class=acct", 1)[1]
    assert rows.count("class=arow") == 1 and "Download everything" not in rows
    assert "<form method=post action='/auth/signout'>" in rows and "class='btn danger'>Delete my account</summary>" in rows


def _rules(css: str):
    """(selector, body, inside a reduced-motion guard) for each rule, comments dropped."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out, depth, guarded, buf = [], 0, [], ""
    for ch in css:
        if ch == "{":
            if "@media" in buf:
                guarded.append("prefers-reduced-motion:no-preference" in buf.replace(" ", ""))
                buf, depth = "", depth + 1
                continue
            sel, buf = buf.strip(), ""
            out.append([sel, None, any(guarded)])
        elif ch == "}":
            if out and out[-1][1] is None:
                out[-1][1] = buf.strip()
            elif guarded:
                guarded.pop()
            buf = ""
        else:
            buf += ch
    return [tuple(r) for r in out]


def test_the_setup_button_reads_as_a_button():
    """Every pill in the flow looked alike, so students missed Open your Canvas settings (Ari, 2026-10-12):
    the black button carries a ring, a link that leaves StudyBuddy says so with an arrow, motion is transform
    only and off under reduced motion, every rule is the skin's own, and the first ready button stays filled."""
    rules = _rules((STATIC / "skin.css").read_text())
    for sel, _, _ in rules:
        if sel.startswith("@font-face"):
            continue
        assert all(s.strip().startswith(("html[data-skin=site]", ":root[data-skin=site]")) for s in sel.split(",")), sel
    assert any(".setup .primary" in sel and "box-shadow:0 0 0 4px" in body for sel, body, _ in rules), "the ring"
    assert any("a.btn[target=_blank]::after" in sel and 'content:"\\2197"' in body for sel, body, _ in rules), "the arrow"
    for sel, body, guarded in rules:
        for m in re.findall(r"transition:([^;]*)", body):
            assert all(part.split()[0] in ("transform", "opacity") for part in m.split(",")), m
        if re.search(r"(^|;)transform:", body):
            assert guarded, f"{sel} moves without the reduced-motion guard"
    first = [body for sel, body, _ in rules if ".ready li.first a.btn" in sel]
    assert first and "background:var(--ink)" in first[0] and "color:var(--ground)" in first[0], "the first button stays filled"
