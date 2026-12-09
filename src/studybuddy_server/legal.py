"""The privacy policy and the sign-up terms (hosted decision of 2026-09-07
and the retention decision of the same day), served on the app because
Google's verification needs a public policy URL on the app's own host.

Draft of 2026-09-07 for Ari's approval. Every promise here is one the
code keeps today; nothing is promised that is not built.
"""
from __future__ import annotations

from html import escape

from studybuddy_server import site

EFFECTIVE = "2026-11-21"      # the terms: StudyBuddy is free, with no week and no friends (decision 2026-11-21)
# The privacy policy was revised on 2026-10-22 to cover the StudyBuddy for Canvas browser
# extension, and on 2026-10-24 to name the student's own Cosign and Happenstance; the terms were not, so they kept their own
# effective date. Both were revised on 2026-11-03 for the age rule (13 and older), and the terms to drop the course AI
# rule that drafts stopped showing on 2026-10-13. Both were revised on 2026-11-16: StudyBuddy is free with three friends, and
# the policy says which identities a referral keeps after an account is deleted. The privacy policy was revised on
# 2026-11-27: StudyBuddy for Canvas is how Canvas connects, and a token is kept only for a student who connected with one before.
PRIVACY_EFFECTIVE = "2026-11-27"
CONTACT_PLACEHOLDER = "[SUPPORT EMAIL]"


def _wrap(title: str, body: str, desc: str, base_url: str, path: str) -> str:
    return site.SiteChrome.document(title, f"<main class=legal>{body}</main>", base_url, path, desc)


def privacy_html(contact: str = CONTACT_PLACEHOLDER, base_url: str = "") -> str:
    c = escape(contact)
    return _wrap("StudyBuddy privacy policy", f"""
<h1>StudyBuddy privacy policy</h1>
<p>Effective {PRIVACY_EFFECTIVE}. StudyBuddy is a service that reads a student's Canvas account and keeps their
schoolwork organised: deadlines, a calendar, lecture notes, homework drafts and mock exams. This page
says what StudyBuddy stores, what it shares, and how long it keeps it. It is written to be read.</p>

<h2>What StudyBuddy stores about you</h2>
<ul>
<li><b>Your sign-in.</b> Your Google account's email and name, from Google sign-in with the basic profile
scope. StudyBuddy never sees your Google password.</li>
<li><b>Your Canvas token, if you connected with one.</b> StudyBuddy now connects Canvas only through the StudyBuddy for
Canvas extension. A student who connected before 27 November 2026 with a personal access token they created in
Canvas keeps it until they add the extension, when StudyBuddy deletes its copy and asks Canvas to cancel it, or
delete their account. It carries your full
Canvas permissions, so StudyBuddy stores it encrypted with a key that is not in the database, uses it only to read
your courses, and renews it before it expires. You can remove it at any time.</li>
<li><b>Your coursework.</b> What StudyBuddy reads from Canvas about your courses and assignments, the notes,
quizzes, mock exams and homework drafts written for you, your grades and scores as Canvas reports them,
your study preferences, and the transcripts of lectures you record. StudyBuddy never keeps audio. With the
optional helper the audio itself never leaves your computer: it transcribes on your machine and sends only
the text.</li>
<li><b>What you tell StudyBuddy, and what breaks.</b> Anything you type into the "Something off?" form on the
dashboard, kept as you wrote it and copied to StudyBuddy's issue tracker (see below). What you ask your agent in the Ask
window on your StudyBuddy page in Claude, and its answers, kept 30 days so it remembers the conversation; you can
forget them all at once in Settings. What your agents remember about you: one sentence each, at most 50,
that an agent saved from what you told it or noticed in your work, or that you wrote yourself, kept until you delete
it and read by your agents before they work for you; you see, change and delete them on StudyBuddy's /memory page. When a script on a StudyBuddy page fails in your browser, the page reports the
browser's error message with the file, line and tab it happened on, and the name of your browser; it sends
nothing from the page itself. When your agent reports a problem with StudyBuddy, or something it could not do, StudyBuddy
keeps its report; the report's one-line summary, in your agent's words, is copied to StudyBuddy's issue tracker, and its
longer details stay in StudyBuddy.</li>
<li><b>Your payments.</b> Stripe processes payment; StudyBuddy keeps the amount, the date and the term it bought,
never a card number.</li>
<li><b>Your job search, if you turn Careers on.</b> Careers is not yet offered on every account, and where it
is offered it is off until you turn it on. StudyBuddy then keeps the search you describe (your field, the roles,
places and companies you want, when you graduate, and whether you need visa sponsorship, if you choose to say);
the jobs your agent reads in the job emails LinkedIn, Handshake, Indeed, Glassdoor, ZipRecruiter and Simplify send you,
as one line each (title, company, place and
link, never the email); any posting you paste, and the posting of a job StudyBuddy finds on the company's own public
job board; your own yes or no on each job, your mark that you applied, and what your agent says it filled in an
application form (the names of the fields, and whether what it says the form shows matches your saved answers; to
check that, it sends what the form shows, which StudyBuddy compares and never keeps, logs or stores; in the names it is
told never to send what was typed, and StudyBuddy refuses a report
in which it finds the phone number, a profile link or the email address it holds for you); your resume, with the lines of it
you ticked as true; the answers you save for application forms (a phone number, your city and state, links to
your profiles, whether you may work in the US and whether you need sponsorship, and a salary line), if you save
any; the connections you choose to give your agent from the data export LinkedIn lets you download (each
person's name, company, position, the date you connected, and the email or profile link where the export has
one), kept for your own search only, shown to no other StudyBuddy user, handed only to the agent you connect (so they
reach that agent's provider, as everything StudyBuddy gives your agent does), never looked up or added to, and
deleted when you ask your agent to forget them or delete your account; the people your agent finds for you on
public pages, or through your own Cosign or your own Happenstance account if you connect it, at the companies you
want (each one's name, title, company, the page they were found on, and a work
email where you have it, the page prints it or StudyBuddy guesses it from the company's published addresses, and their
LinkedIn profile link when your own Apollo, your own Happenstance or a public page gives one, for you to open; no
agent opens it; when
your agent last re-checked them on that page; and up to five dated things they did in the last year, each with its
public page, which a message to them mentions),
kept for your own search only, never looked up anywhere else, and deleted when you ask your agent to forget them or
delete your account; a record of who you
wrote to and when, for the follow-ups, with the text of a LinkedIn message your agent wrote until you mark it sent;
the companies your agent searched and found nobody at, and when, so it asks again a month later; the note your agent writes on each company it researches before writing
for it (what the company does and the public pages it read), kept for your own search and refreshed after 30
days; a short description of how you write (sentence length, openers, sign-offs, words you use), which your
agent learns from emails you wrote and you can edit, never the emails themselves; and what your agent writes for
you from these.
Turning Careers off stops the reading, and Remove deletes the resume. StudyBuddy never applies to a job for you and
never signs in to LinkedIn.</li>
</ul>

<h2>What is pooled with other students in your course</h2>
<p>What describes a <i>course</i> rather than a <i>student</i> is kept per course and shared with every StudyBuddy
student in that section: the syllabus and the policy read from it (dates, grade weights, drop rules,
attendance rules), meeting times, the instructor, the list of posted material and its text, and
the chapter structure. A second student in the same section inherits these on day one. Consent for this
pooling is part of signing up. Your own coursework, the token, your grades, your drafts and notes, your
preferences and your calendar are private to you and are never pooled.</p>

<h2>Google</h2>
<p>Signing in with Google asks for your name, your email address and Google Drive's <code>drive.file</code>,
which lets StudyBuddy create and update documents StudyBuddy itself made and nothing else in your Drive. You can decline
Drive on Google's screen and still sign in. StudyBuddy reads back the documents it made so your edits become the
current version.</p>
<p>One more is optional, asked for only if you choose it: Google Calendar's <code>calendar.events</code>,
which lets StudyBuddy add and update the class blocks, deadlines and study blocks it creates and remove only those,
and with which StudyBuddy also reads the events already in your primary calendar (their titles, times, locations and
meeting links) to show your day beside your classes, kept only in the server's memory, never written to its
database or disk, and fetched again after ten minutes. StudyBuddy does not ask for Gmail or
Contacts, and it never changes a file it did not create.</p>
<p>To keep your Docs and calendar up to date while you are away, StudyBuddy keeps the refresh token Google issues,
encrypted. Disconnect Google in Settings and StudyBuddy asks Google to revoke it and deletes its own copy either way;
you can also remove StudyBuddy at myaccount.google.com, under Security, Third-party access.</p>
<p>StudyBuddy's use of information received from Google APIs adheres to the
<a href="https://developers.google.com/terms/api-services-user-data-policy">Google API Services User Data
Policy</a>, including the Limited Use requirements. Data from Google is used only to provide the features
described here, is never sold, never used for advertising, and never transferred to others except as needed
to provide those features or as required by law. You can disconnect Google from Settings at any time, as
described above.</p>

<h2 id="chrome-extension">StudyBuddy for Canvas browser extension</h2>
<p>StudyBuddy for Canvas is the Chrome extension StudyBuddy reads your Canvas with; it runs in Chrome on a computer. Once a day it reads your Canvas through the sign-in already in your browser and sends the
result to your StudyBuddy account. It makes only read requests and changes nothing in Canvas; it reads only what you
can already see.</p>
<p><b>What it reads.</b> Only from your school's Canvas address (<code>*.instructure.com</code>, and the Canvas
file hosts on <code>*.inscloudgate.net</code>): your Canvas user ID; your active courses with their term, your
teachers, the syllabus and your course scores; and, for this term's courses, the course files, modules,
the assignments and your own submissions to them (your score and grade, the submission status, and any text,
links or files you submitted), assignment groups, course settings and grading scheme, the announcements from
the last 14 days, and the course files StudyBuddy asks for.</p>
<p><b>What it never touches.</b> Your Canvas password, your browser cookies themselves, other websites, and your
browsing history. It runs a small script only on StudyBuddy's own pages (<code>app.studybuddy.example</code>), to receive your
connection and to tell StudyBuddy it is installed.</p>
<p><b>What it stores in your browser.</b> With <code>chrome.storage</code>: a connection key StudyBuddy issues when
you click Connect, your school's Canvas address, and the time and result of the last send. Removing the extension
deletes them; you can also revoke the connection in StudyBuddy.</p>
<p><b>Where it goes.</b> Only to StudyBuddy's servers (<code>app.studybuddy.example</code>), over HTTPS, into your account.
Unlike Canvas data read with a token, everything the extension sends is kept private to you and is <b>not</b>
pooled with other students in your course — because it comes from your browser rather than from Canvas directly,
StudyBuddy keeps the files, their text, your grades and your course's reading on your account alone. StudyBuddy does not
sell this data, does not use it for advertising or credit decisions, does not share it except as needed to operate
the service for you, and uses it only to provide StudyBuddy's features to you.</p>
<p><b>Removing it.</b> Uninstall the extension to stop all reading. Deleting your StudyBuddy account deletes what it
sent.</p>
<p>StudyBuddy's use of information received from Chrome extension APIs adheres to the Chrome Web Store User Data Policy,
including the Limited Use requirements.</p>

<h2>Your Claude</h2>
<p>The writing that needs a model is done by your own Claude account, which you connect to StudyBuddy as a remote
connector. StudyBuddy sends your Claude the staged material and stores what it writes back. StudyBuddy does not send
your data to any AI service on your behalf, with three exceptions: the syllabus of a course is read by
StudyBuddy's own model account to extract the policy above, and that extract is the pooled course data (the
lines around each grade weight may be read
again, as a check, by TypeSafe's Jev model; they are course material and carry nothing of yours); and, if you turn Careers on, your job leads are sorted, from each job's title, company and place and the
search you describe (the opening lines of a job's posting go too, once you paste it or StudyBuddy finds it), by TypeSafe's Jev model, or by StudyBuddy's own
model account with Anthropic when Jev is not in use. An account StudyBuddy has put on its agent-path test is the
exception to these: its syllabi are read and its job leads sorted by its own agent, and no model of StudyBuddy's is
sent them. Your resume is sent to no model of StudyBuddy's, and never to
TypeSafe: your own agent is given it whole, and answers a short checklist about it, says how each job's full
posting fits it (with whether you need sponsorship as one of three phrases, if you say), and writes the tailored
resume and the answers to a posting. If you ask it to, your agent can fill an employer's application form in your
own browser, from the resume tailored to that job and the answers you saved. It is told to stop before Submit, and
StudyBuddy cannot make it: read the form before you send it. StudyBuddy itself never fills or sends a form. To find a job's full
posting, StudyBuddy asks the public job boards of Greenhouse, Lever and Ashby by the company's name; nothing about
you is sent.</p>

<h2>Recordings of how the dashboard is used</h2>
<p>To find where the page fails a student, StudyBuddy records sessions on the dashboard with PostHog, a product
analytics service, which stores them on its servers in the United States. A recording is the page's layout
and your clicks, scrolls and taps, tied to your StudyBuddy account number and never to your name or email. Before
anything leaves your browser, every piece of text on the page is replaced with asterisks, except the names of
the tabs, and everything you type is masked, so a recording does not contain your grades, notes, drafts, mail
or course titles. It does contain the page's structure, which includes the course codes in its links (for
example PHY-1021). The Settings tab and the setup pages are never recorded. StudyBuddy uses PostHog for these
recordings only: no advertising, no tracking across other sites, and no cookie. PostHog keeps a recording for
the period its plan sets, and you can ask for yours to be deleted at the address below.</p>

<h2>Who can see your data</h2>
<p>You. StudyBuddy's operator can see whether your nightly run succeeded and counts of what was staged, reads what
you send through the "Something off?" form and the one-line summary of each report your agent files (a copy of
each goes to Plane, the issue tracker StudyBuddy's operator uses, with the start of your StudyBuddy account number, whether
your agent runs in ChatGPT, and the StudyBuddy tool it names; StudyBuddy adds neither your name nor your email, though the words
themselves are copied as written, so leave out what you would not want there) and the script
errors your page reports, can watch the masked
recordings above, and reads your coursework only with your consent recorded on your account. StudyBuddy's operator can
also see your plan and payments, whether Canvas, Google and your agent are connected and when they last ran, when
you last signed in, and who referred you. Access between students is enforced in the
database itself and tested on every deployment.</p>

<h2>How long StudyBuddy keeps it</h2>
<p>While your account is active. When your term ends, your account is read-only for thirty days so you can
download everything; then your private data is deleted: the token destroyed, Google asked to revoke access, your
coursework, grades and preferences removed. You can ask for this at any time from Settings and you get an
export first. Pooled course data is kept, because it describes the course, not you. If you counted toward someone's
free StudyBuddy as a friend, or friends counted toward yours, each school email and Canvas user number your account used
is kept after deletion, alongside the account that referred you or that you referred, only so that each person
counts once.</p>

<h2>Security</h2>
<p>Tokens and grants are encrypted at rest with a key held outside the database. Backups are encrypted.
Every syllabus, assignment and page StudyBuddy reads is treated as untrusted text. StudyBuddy is small and run by one
person; if something goes wrong that affects your data you will be told.</p>

<h2>Children</h2>
<p>StudyBuddy is for students aged 13 and older. It is not meant for children under 13 and does not knowingly collect
their personal information. If StudyBuddy learns that an account belongs to a child under 13, it deletes that account
and its data. Tell {c} if you think that has happened.</p>

<h2>Contact</h2>
<p>{c}</p>
""", "What StudyBuddy stores from your Canvas and Google accounts, what it shares, how long it keeps it, and how to delete it.",
        base_url, "/privacy")


def terms_html(contact: str = CONTACT_PLACEHOLDER, base_url: str = "") -> str:
    c = escape(contact)
    return _wrap("StudyBuddy terms", f"""
<h1>StudyBuddy terms</h1>
<p>Effective {EFFECTIVE}. Short, because the product is.</p>
<h2>What it costs</h2>
<p>StudyBuddy is free, with no end date and nothing to do to keep it. StudyBuddy may charge in future: if it does, these terms change first and you are told before anything is
charged. A subscription you already hold renews each month until you cancel from Settings. The dashboard and your
downloads stay for thirty days after access ends, then your private data is deleted as the
<a href="/privacy">privacy policy</a> says. You can delete
your account from Settings at any time.</p>
<p>The writing happens in your own AI account: Muse, which is free, or Claude or ChatGPT, on that provider's plan
and at its price, not StudyBuddy's.</p>
<h2>What StudyBuddy does and does not do</h2>
<p>StudyBuddy drafts work for you to review. It never submits anything to Canvas or to an instructor. Your course's
rule on AI use is yours to know and follow: StudyBuddy does not read it, and every draft is for you to rewrite before
anything is handed in. StudyBuddy reports grades as Canvas reports them and does not predict them.</p>
<h2>Who can use it</h2>
<p>You must be at least 13 to use StudyBuddy.</p>
<h2>Your accounts</h2>
<p>The Canvas token and the agent account, Claude or ChatGPT, are yours. StudyBuddy uses the token only to read your
courses. You are responsible for keeping to your university's and your agent provider's terms for those
accounts.</p>
<p>If you turn on LinkedIn people search, your agent looks people up on LinkedIn in your own signed-in browser, for
you. Your LinkedIn account and keeping to LinkedIn's terms are yours: LinkedIn may restrict an account it finds
automated, and StudyBuddy is not responsible if LinkedIn restricts yours. StudyBuddy never holds your LinkedIn password.</p>
<h2>Pooled course data</h2>
<p>By signing up you agree that what describes a course, listed in the privacy policy, is shared with other
StudyBuddy students in that section. Your own coursework is not.</p>
<h2>Refunds and contact</h2>
<p>No refunds. A subscription you already hold is charged each month until you cancel; cancelling stops the next
charge. Questions to {c}.</p>
""", "StudyBuddy's terms: StudyBuddy is free. It drafts work for you to review and never submits it.",
        base_url, "/terms")
