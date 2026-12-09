"""Opening a message from the board."""
import pytest

from studybuddy.mail import gmail_link

SCHOOL_ADDRESS = "someone@mail.yu.edu"


@pytest.fixture(autouse=True)
def _school_account(monkeypatch):
    monkeypatch.setenv("SCHOOL_EMAIL", SCHOOL_ADDRESS)


def test_the_link_uses_authuser_not_a_path_segment():
    """An address in the `u/` slot is rejected by Gmail with "Temporary Error
    (404)" -- confirmed against the real mailbox. `?authuser=` is the form
    that opens the message, after which Gmail redirects to the right index
    itself."""
    link = gmail_link("1a0581c29e7de9af")
    assert link.startswith(f"https://mail.google.com/mail/?authuser={SCHOOL_ADDRESS}")
    assert f"/mail/u/{SCHOOL_ADDRESS}/" not in link
    assert link.endswith("#all/1a0581c29e7de9af")


def test_the_link_does_not_assume_the_school_account_is_the_first_one():
    """It is not: Gmail redirected the working link to u/1."""
    assert "/mail/u/0/" not in gmail_link("abc")


def test_without_a_school_address_the_link_still_opens_the_message(monkeypatch):
    """A student who has not set SCHOOL_EMAIL gets a plain link rather than
    `authuser=` with nothing after it, which Gmail treats as an error."""
    monkeypatch.delenv("SCHOOL_EMAIL")
    assert gmail_link("abc") == "https://mail.google.com/mail/#all/abc"


def test_a_message_with_no_id_gets_no_link():
    """Every item cached before message_id was written out has none, and a
    dead button is worse than no button."""
    assert gmail_link("") == ""
    assert gmail_link(None) == ""


def test_the_id_is_written_into_the_digest(tmp_path):
    """It was already on MailItem and simply never written out, which is why
    the panel could name a message but not open it."""
    import json
    from datetime import datetime, timedelta, timezone
    from studybuddy.mail import MailItem, write_digest

    # Yesterday, not a fixed day: write_digest prunes by age (aged out 2026-09-15).
    received = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%a, %d %b %Y 14:00:00 +0000")
    path = tmp_path / "digest.json"
    write_digest([MailItem(message_id="abc123", sender="a@b.c", subject="S",
                           received=received,
                           category="SCHEDULE")], "2026-08-31 14:00", path)
    item = json.loads(path.read_text())["items"][0]
    assert item["message_id"] == "abc123"


def test_the_button_renders_for_every_message_that_has_an_id(mailed_page):
    import re
    html = mailed_page
    seg = html[html.index("SCHOOL MAIL") if "SCHOOL MAIL" in html
               else html.index("School mail"):html.index("<h2>Grades and attendance</h2>")]
    rows = len(re.findall(r"<div class=mrow>", seg))
    buttons = len(re.findall(r"class=mopen", seg))
    assert buttons == rows, f"{rows} messages but {buttons} buttons"


def test_the_button_opens_in_a_new_tab_without_leaking_the_referrer(mailed_page):
    html = mailed_page
    assert "class=mopen href=" in html
    assert "target=_blank rel=noopener" in html
