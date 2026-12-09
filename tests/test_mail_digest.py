"""The mail cache the dashboard renders from."""
import json
from datetime import datetime, timedelta, timezone

from studybuddy.mail import (MailItem, clean_subject, read_digest,
                               sender_name, write_digest)

# Yesterday, not a fixed day: write_digest prunes by age, and a fixed date
# turned this file red the morning it aged out (2026-09-15).
RECEIVED = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%a, %d %b %Y 09:00:00")


def _item(subject="Room change", category="SCHEDULE"):
    return MailItem(message_id="m1", sender="Wilf Registrar <wr@yu.edu>",
                    subject=subject, received=RECEIVED,
                    category=category)


def test_a_digest_round_trips(tmp_path):
    path = tmp_path / "school-mail.json"
    write_digest([_item()], "2026-08-31 09:05", path)
    got = read_digest(path)
    assert got["fetched"] == "2026-08-31 09:05"
    assert got["items"][0]["subject"] == "Room change"
    assert got["items"][0]["category"] == "SCHEDULE"


def test_a_missing_cache_is_an_empty_digest_not_an_error(tmp_path):
    """Losing the mail panel is a smaller failure than losing the board."""
    assert read_digest(tmp_path / "absent.json") == {"fetched": "", "items": []}


def test_a_corrupt_cache_does_not_stop_the_build(tmp_path):
    path = tmp_path / "school-mail.json"
    path.write_text("{not json")
    assert read_digest(path)["items"] == []


def test_a_non_dict_entry_is_dropped_rather_than_crashing_the_render(tmp_path):
    path = tmp_path / "school-mail.json"
    path.write_text(json.dumps({"fetched": "x", "items": ["oops", {"subject": "ok"}]}))
    items = read_digest(path)["items"]
    assert [i["subject"] for i in items] == ["ok"]


def test_the_sender_display_name_is_used_when_there_is_one():
    assert sender_name("Wilf Registrar <wr@yu.edu>") == "Wilf Registrar"


def test_a_quoted_name_containing_a_comma_loses_its_quotes():
    assert sender_name('"Ferraro, Yosef" <k@yu.edu>') == "Ferraro, Yosef"


def test_an_address_only_sender_falls_back_to_the_local_part():
    assert sender_name("<noreply@yu.edu>") == "noreply"


def test_the_list_tag_is_stripped_from_the_subject():
    """Nearly every YU broadcast carries one, so it costs width and says
    nothing the reader wants."""
    assert clean_subject("[Adminwilf] Fall 2026 Schedules") == "Fall 2026 Schedules"
    assert clean_subject("Upcoming SGC Events") == "Upcoming SGC Events"


def test_a_resent_broadcast_appears_once():
    """The registrar resends one message for days. Two identical rows in a
    summary read as a rendering fault, not as a resend."""
    from studybuddy.mail import dedupe
    items = [
        {"sender": "Wilf Registrar <wr@yu.edu>",
         "subject": "[Adminwilf] Fall 2026 Schedules", "received": "31 Aug"},
        {"sender": "Wilf Registrar <wr@yu.edu>",
         "subject": "Fall 2026 Schedules", "received": "28 Aug"},
        {"sender": "Someone Else <s@yu.edu>",
         "subject": "Fall 2026 Schedules", "received": "27 Aug"},
    ]
    got = dedupe(items)
    assert [i["received"] for i in got] == ["31 Aug", "27 Aug"]


def test_dedupe_keeps_the_newest_copy():
    """The digest is newest first, so the survivor must be the first seen."""
    from studybuddy.mail import dedupe
    items = [{"sender": "A <a@x>", "subject": "Same", "received": "31 Aug"},
             {"sender": "A <a@x>", "subject": "Same", "received": "01 Aug"}]
    assert dedupe(items)[0]["received"] == "31 Aug"
