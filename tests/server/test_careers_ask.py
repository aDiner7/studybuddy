"""Ask on Careers (Ari, 2026-10-03: Finn could not be asked from Careers, by its
button or Cmd+K): the page's frame carries the Ask button and box as every
dashboard page does, named for the agent, at no query more."""
from studybuddy_server import naming
from tests.server.test_careers import _admin
from tests.server.test_careers_pack import _ready


def test_careers_has_ask_and_its_box_is_the_form_the_page_scripts_open(owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    page = boss.get("/careers").text
    # Not connected yet: the button, and a box that says how to connect.
    assert f"class='pgbtn askbtn' aria-controls=askbox" in page and "<div class=askbox id=askbox hidden>" in page
    assert "<form class=chat" not in page and f"Ask {naming.DEFAULT}" in page
    _ready(boss, app_engine)                              # an agent connected
    page = boss.get("/careers").text
    assert "<form class=chat data-agent=claude>" in page, "Cmd+K opens #askbox form.chat"
