"""The setup guides an agent reads (/muse.md, /setup.md) and the AIApply comparison say what the landing page says
(decision 2026-11-23): the scheduled run is optional and set up by the student, the AI helps when asked, StudyBuddy works
in Claude, ChatGPT or Muse, and the AI, not StudyBuddy, does the applying."""
from studybuddy_server import assets, site

_STATIC = assets.STATIC


def test_the_setup_guides_promise_no_night_and_offer_the_run_as_optional():
    # As served: muse.md ends with setup.md's shared part (decision 2026-11-26).
    muse, setup = site.muse("https://studybuddy.test"), site.setup("https://studybuddy.test")
    for page in (muse, setup):
        assert "every night" not in page.lower() and "overnight" not in page.lower()
    assert "so Muse can keep them up to date and help with their work when they ask." in muse
    assert "## Each run" in muse and "or on the scheduled run if they chose to set one up" in muse
    assert "## 4. An optional scheduled run" in setup and "It is optional; most students just ask." in setup


def test_the_aiapply_comparison_names_the_three_chats_and_credits_the_ai():
    page = (_STATIC / "vs-aiapply.html").read_text()
    assert "in your own Muse" not in page and "runs in your own Muse" not in page.lower()
    assert page.count("Claude, ChatGPT or Muse") >= 3
    assert "StudyBuddy does the opposite. With StudyBuddy, your own AI finds the jobs that fit" in page
    assert "StudyBuddy does the opposite. It finds" not in page
