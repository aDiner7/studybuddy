"""The privacy policy and terms: served, filled from settings, and saying
only what the code does."""
from studybuddy_server import legal
from tests.server.test_dashboard import client  # noqa: F401


def test_the_policy_names_the_scopes_the_pooling_and_the_retention():
    page = " ".join(legal.privacy_html("help@studybuddy.example").split())    # the source wraps lines
    for phrase in ("drive.file", "calendar.events", "Limited Use", "thirty days", "audio itself never leaves your computer",
                   "Something off?", "PostHog", "replaced with asterisks", "course codes in its links",
                   "pooled", "encrypted", "help@studybuddy.example", "does not ask for Gmail"):
        assert phrase in page, phrase
    assert "[SUPPORT EMAIL]" not in page
    assert "[SUPPORT EMAIL]" in legal.privacy_html()


def test_the_policy_covers_the_chrome_extension_for_the_web_store(client):
    """Task 2026-10-22: the Chrome Web Store user-data policy needs /privacy to describe the
    StudyBuddy for Canvas extension — what it reads, what it stores, where it goes, how to remove it,
    and the Limited Use statement."""
    page = " ".join(legal.privacy_html("help@studybuddy.example").split())
    assert 'id="chrome-extension"' in page and "StudyBuddy for Canvas browser extension" in page
    # The reads named match what extensions/canvas/background.js actually fetches, and only those.
    for said in ("through the sign-in already in your browser", "Canvas user ID",
                 "active courses with their term", "your course scores",
                 "your own submissions to them", "text, links or files you submitted",
                 "assignment groups",
                 "course settings and grading scheme", "announcements from the last 14 days",
                 "makes only read requests and changes nothing in Canvas",
                 "*.instructure.com", "*.inscloudgate.net"):
        assert said in page, said
    # Local storage, the single destination, and the no-sell / no-ads / no-share promises.
    assert "chrome.storage" in page
    assert "Only to StudyBuddy's servers" in page and "over HTTPS, into your account" in page
    # Decision 2026-10-12: what the extension sends is the student's own and is NOT pooled, because it
    # comes from the browser and could be altered. The policy must not claim token-style pooling.
    assert "not" in page and "pooled with other students in your course" in page
    assert "handled exactly like Canvas data read with a token" not in page
    assert ("StudyBuddy does not sell this data, does not use it for advertising or credit decisions, "
            "does not share it except as needed to operate the service for you") in page
    # Removal: uninstall stops reading, deleting the account deletes what was sent.
    assert "Uninstall the extension to stop all reading" in page
    assert "Deleting your StudyBuddy account deletes what it sent" in page
    # The verbatim Chrome Web Store Limited Use statement.
    assert ("StudyBuddy's use of information received from Chrome extension APIs adheres to the Chrome Web Store "
            "User Data Policy, including the Limited Use requirements.") in page
    # Revised for the extension on 2026-10-22, for Cosign on 2026-10-24 and for the age rule on 2026-11-03; the page
    # carries the latest date: 2026-11-27, StudyBuddy for Canvas the one way in.
    assert "Effective 2026-11-27" in page and "is the Chrome extension StudyBuddy reads your Canvas with" in page
    assert client.get("/privacy").status_code == 200 and "StudyBuddy for Canvas browser extension" in client.get("/privacy").text


def test_the_terms_say_studybuddy_never_submits_and_leave_the_ai_rule_to_the_student():
    # StudyBuddy stopped reading the course AI rule on 2026-10-13 (decision 2026-11-03 fixed the terms to match).
    page = " ".join(legal.terms_html("help@studybuddy.example").split())
    assert "never submits anything to Canvas" in page and "[REFUND WINDOW]" not in page
    assert "rule on AI use is yours to know and follow: StudyBuddy does not read it" in page
    # Free: 7 days, then three friends (decision 2026-11-16); a subscription already held is still charged.
    assert "StudyBuddy is free." in page and "No refunds" in page and "charged each month until you cancel" in page


def test_both_pages_are_public(client):
    assert client.get("/privacy").status_code == 200 and "StudyBuddy privacy policy" in client.get("/privacy").text
    assert client.get("/terms").status_code == 200
    assert "/privacy" in client.get("/").text


def test_search_console_can_verify_the_domain_for_google_branding(client):
    r = client.get("/google2bf7ff9c2ee1760f.html")
    assert r.status_code == 200 and r.text == "google-site-verification: google2bf7ff9c2ee1760f.html"


def test_the_privacy_page_says_what_the_admin_pages_show():
    """Decision 2026-09-30: the admin dashboard shows the plan, the
    connections and the last sign-in, so the page says the operator sees them."""
    page = " ".join(legal.privacy_html("help@studybuddy.example").split())
    assert ("StudyBuddy's operator can also see your plan and payments, whether Canvas, Google and your agent are connected "
            "and when they last ran, when you last signed in, and who referred you.") in page
    assert "reads your coursework only with your consent recorded on your account" in page


def test_the_terms_say_studybuddy_is_free_with_no_week_and_no_friends():
    """Decision 2026-11-21: StudyBuddy is totally free while referrals are off."""
    page = " ".join(legal.terms_html("help@studybuddy.example").split())
    assert "StudyBuddy is free, with no end date and nothing to do to keep it." in page
    assert "<h2>Referrals</h2>" not in page and "friend" not in page.lower() and "7 days" not in page
    assert "$10" not in page and "Cash" not in page and "Effective 2026-11-21" in page


def test_the_privacy_page_says_what_careers_keeps_and_sends():
    """Plan 2026-10-01, T10: before any student but Ari can turn Careers on, the policy says what it keeps,
    what goes to StudyBuddy's own model account and what is left in, and what StudyBuddy never does."""
    page = " ".join(legal.privacy_html("help@studybuddy.example").split())
    kept = page.split("<h2>What StudyBuddy stores about you</h2>")[1].split("<h2>")[0]
    for said in ("Your job search, if you turn Careers on", "not yet offered on every account", "off until you turn it on",
                 "one line each (title, company, place and link, never the email)", "the lines of it you ticked as true",
                 "whether you need visa sponsorship, if you choose to say", "Remove deletes the resume",
                 "never applies to a job for you and never signs in to LinkedIn"):
        assert said in kept, said
    claude = page.split("<h2>Your Claude</h2>")[1].split("<h2>")[0]
    assert "with three exceptions" in claude and "two exceptions" not in page
    # Decision 2026-10-01, the student's agent answers the resume checklist and the fit: no model of StudyBuddy's
    # is sent a resume, so nothing is said of what is taken out of one.
    assert "phone number and links taken out" not in page and "checks your resume against a short list" not in page
    for said in ("StudyBuddy's own model account with Anthropic", "title, company and place",
                 "by TypeSafe's Jev model", "Your resume is sent to no model of StudyBuddy's, and never to TypeSafe",
                 "your own agent is given it whole", "answers a short checklist about it",
                 "says how each job's full posting fits it", "one of three phrases",
                 "writes the tailored resume and the answers to a posting",
                 "Greenhouse, Lever and Ashby", "by the company's name; nothing about you is sent"):
        assert said in claude, said
    # Nothing is promised about what Anthropic does with it: that is Anthropic's to say, and is not checked here.
    assert "Anthropic does not train" not in page and "Anthropic never" not in page
    assert "TypeSafe does not train" not in page
    # Decision 2026-10-01, Haiku extracts the syllabus, Jev checks it: what of a syllabus TypeSafe is shown, and
    # that it is not the student's. Since 2026-10-13 no AI-policy sentence is read at all.
    assert "rule on AI" not in claude and "AI-use rules" not in page
    for said in ("the lines around each grade weight may be read again",
                 "by TypeSafe's Jev model; they are course material and carry nothing of yours",
                 "the syllabus of a course is read by StudyBuddy's own model account"):
        assert said in claude, said
