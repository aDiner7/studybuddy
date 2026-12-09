import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pagebuild import build_page  # noqa: E402


@pytest.fixture(scope="session")
def built_page(tmp_path_factory) -> str:
    """The page as the generator builds it with no overrides, built once for
    the tests that only READ it. Its own file, never the tracked one."""
    return build_page(tmp_path_factory.mktemp("page") / "dashboard.html")


@pytest.fixture(scope="session")
def mailed_page(tmp_path_factory) -> str:
    """The page with a school-mail digest of its own.

    The real cache is gitignored. One message is about a class and one is
    not, both recent, both with an id, so the panel has a button and a
    heading to assert against.
    """
    tmp = tmp_path_factory.mktemp("mail")
    received = (datetime.now(timezone.utc) - timedelta(days=1)).strftime(
        "%a, %d %b %Y %H:%M:%S +0000")
    digest = tmp / "school-mail.json"
    digest.write_text(json.dumps({
        "fetched": "2026-10-23 09:00",
        "items": [
            {"message_id": "abc123", "sender": "Prof <a@yu.edu>",
             "subject": "Exam room", "received": received, "category": "EXAM"},
            {"message_id": "def456", "sender": "Careers <c@yu.edu>",
             "subject": "Newsletter", "received": received, "category": None},
        ],
    }))
    return build_page(tmp / "dashboard.html", {"STUDYBUDDY_MAIL_DIGEST": str(digest)})
