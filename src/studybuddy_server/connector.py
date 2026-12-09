"""The connector at its own address (Ari, 2026-10-04): what StudyBuddy does inside
Muse, ChatGPT and Claude, the three equal chats (2026-11-22), for a student, a creator or a directory reviewer.

Prompted by The Cirqle's /mcp page (plan 00-inbox/2026-10-04-connector-page-
plan.md). It wears the marketing page's header and footer, with connector.css
for its sections and earn.css for the copy row. It is the same page for
everyone and reads nothing. Not at /mcp: that is the connector itself.
"""
from __future__ import annotations

from html import escape as esc

from studybuddy_server import assets, claims, site

ASKS = (("What do I have this week?", "Every class, room and deadline from Canvas, in order."),
        ("Help me with the problem set.", "A walk-through built on your lectures, readings and rubric. "
                                          "You write the answer."),
        ("Anything from my professors?", "Yesterday’s school mail, one line each, with what it can do about it."),
        ("Quiz me on chapter 4.", "Flashcards from your own notes, graded as you go."),
        ("Is this internship a fit?", "A read of the posting against your resume, and the edits worth making."))
READS = ("Canvas, through a token you make and can revoke", "Your syllabi and the files your professors post")
# what the student's own AI reads through its own apps, not through StudyBuddy (Codex pass 5, 2026-11-22)
AI_READS = ("Your school mail, through your chat's own Gmail connector",
            "Your lecture transcripts, through your chat's own Google Drive")
NEVER = ("Submits anything to Canvas", "Emails anyone without you pressing Send")


DESC = f"Add StudyBuddy to Muse, ChatGPT or Claude. It knows your classes, and {claims.text('ai_prep')}."


def page(base_url: str) -> str:
    ul = lambda items: "<ul class=ticks>" + "".join(f"<li>{esc(i)}</li>" for i in items) + "</ul>"   # noqa: E731
    body = (
        "<main><section class=hero><div class=wrap><span class=tag>The connector</span>"
        "<h1>StudyBuddy, inside Muse, ChatGPT and Claude.</h1>"
        "<p class=lede>Add StudyBuddy to the AI you already use. It knows your classes, your deadlines and your "
        f"readings, and {claims.text('ai_prep')}.</p>"
        "<div><a class='btn btn-light' href='/signup'>Get started for free</a></div>"
        "<div class=apps><span>Muse</span><span>ChatGPT</span><span>Claude</span></div></div></section>"
        "<section><div class=wrap><span class=tag>In your chat</span>"
        "<h2>Ask it like a friend who has read the syllabus.<br><span>It works from your courses.</span></h2>"
        "<div class=chat>" + "".join(f"<div><q>“{esc(q)}”</q><p>{esc(a)}</p></div>" for q, a in ASKS) +
        "</div></div></section>"
        "<section><div class=wrap><span class=tag>What it touches</span>"
        "<h2>Your school, read. Nothing sent without you.</h2>"
        f"<div class=two><div><h3>StudyBuddy reads</h3>{ul(READS)}<h3>Your AI reads</h3>{ul(AI_READS)}</div>"
        f"<div><h3>It never</h3>{ul(NEVER)}</div></div>"
        "<div class=quote><small>Where the line is</small><p>Your course's AI policy is yours to know: StudyBuddy does not "
        "look for it, store it or quote it. A draft is for you to rewrite; what you hand in is yours.</p></div>"
        "</div></section>"
        "<section><div class=wrap><span class=tag>Set up</span><h2>Two minutes, once.</h2><ol class=steps>"
        "<li>Get started for free and sign in with Google.</li><li>In Chrome on a Mac or PC, add StudyBuddy to Chrome to connect Canvas.</li>"
        "<li>In Muse, ChatGPT or Claude, add a custom connector with this address.</li></ol>"
        f"<div class=earn><div class=copy><code>{esc(base_url.rstrip('/'))}/mcp</code>"
        "<button class=copybtn type=button data-copy>Copy</button></div></div></div></section></main>"
    )
    return site.SiteChrome.document(
        "StudyBuddy in Muse, ChatGPT and Claude", body, base_url, "/connector", DESC,
        css_after=(f"<link rel=stylesheet href='{assets.url('earn.css')}'>"
                   f"<link rel=stylesheet href='{assets.url('connector.css')}'>"),
        js_after=f"<script defer src='{assets.url('earn.js')}'></script>",
        body_class="earnpage connector")


# /docs (decision 2026-11-03): every tool the connector lists, in plain words, for a student or a directory
# reviewer. test_docs fails when a tool ships without its line here, so the page cannot drift from tools.describe().
TOOL_DOCS = {
    "whoami": "Who is signed in, the account's state, the student's goal and what is waiting.",
    "list_work": "The work staged for the agent, this week's first.",
    "get_item": "Everything for one piece of work: the brief, the readings as text, any rubric.",
    "submit_notes": "Saves lecture notes, a practice quiz and a diagram for one chapter.",
    "submit_draft": ("Saves a homework draft for the student to review and rewrite: a document, a source file or a "
                     "project of files. Earlier versions are kept."),
    "submit_mock_exam": "Saves a mock exam and its answer key.",
    "submit_timetable": "Saves class meeting times and credit hours the student offers.",
    "submit_prior_gpa": "Saves the cumulative GPA and credits the student offers.",
    "submit_mail_report": "Saves a one-line note per school email, read through the student's own mail connector.",
    "submit_job_leads": "Careers: saves internship leads found for the student.",
    "submit_resume_edits": "Careers: saves suggested resume edits.",
    "submit_job_fit": "Careers: saves a read of one posting against the student's resume.",
    "submit_posting": "Careers: saves the text of a job posting.",
    "get_application": "Careers: one job application the student asked to have filled.",
    "submit_form": "Careers: records an application form's questions, and the student's own answers to them.",
    "report_fill": ("Careers: records which fields of an application were filled and whether it was sent. An "
                    "application is sent only after the student approved those exact answers in StudyBuddy; in ChatGPT "
                    "the student always presses Submit."),
    "report_apps": "Records which of Gmail, Google Calendar and Google Drive the agent can use in this chat.",
    "report_run": "Closes a run with a summary of what was written and what was skipped.",
    "get_events": "Reads what changed for the student since the agent last looked: metadata only, never a body, kept 30 days.",
    "message_studybuddy": "Writes to StudyBuddy's maker: answers a message whoami handed the agent, or writes first.",
    "get_courses": "The student's classes.",
    "get_calendar": "Classes, deadlines and study time on the calendar.",
    "get_grades": "Grades as Canvas reports them.",
    "get_today": "Today: what is due, what to do next, and what the agent did.",
    "notes_brief": "How to write notes from material the student hands the agent.",
    "submit_handed_notes": "Saves notes and a quiz written from what the student handed the agent.",
    "get_cards": "Flashcards due for review.",
    "grade_card": "Records the student's own grade for one flashcard.",
    "studybuddy_read": "Reads one named part of StudyBuddy, such as a search of the student's notes or a setting.",
    "studybuddy_write": ("Does one named action the student asked for, such as grading a flashcard, changing a setting, "
                    "or making or revoking an unlisted link to share a chapter's notes."),
    # StudyBuddy Careers' own tools, on the same connector since decision 2026-11-22.
    "careers_whoami": "Careers: what of the student's set-up is done, their weekly targets, the rules, and what to do next.",
    "careers_setup": "Careers: keeps the student's resume, search, weekly targets and standard form answers.",
    "careers_read": "Careers: reads the student's week of jobs, leads, contacts, results, resume or the playbook.",
    "careers_mark": "Careers: records what happened with one job, such as applied, interview, rejected or offer.",
    "careers_interview_email": "Careers: records an interview scheduling or thank-you email drafted or sent.",
    "careers_asked": "Careers: records that the student was asked who they know at one company.",
    "careers_searched": "Careers: records that a company's public pages were searched and nobody was found.",
    "submit_funded": "Careers: keeps companies that just raised a seed round and fit the student's search.",
    "careers_form_answer": "Careers: keeps the student's own choices for one application form's questions.",
    "careers_knockout_override": "Careers: on the student's say-so, overrides a form question that ruled out one job.",
    "careers_form_code": ("Careers: opens a short claim so the agent can read a form's emailed code from the "
                          "student's own Gmail; the code never reaches StudyBuddy."),
    "careers_followed_up": "Careers: records a follow-up note on a quiet application, drafted or sent.",
    "careers_expedited": "Careers: records that the student asked a live application to move faster.",
    "careers_skip": "Careers: sets aside a job item the agent cannot do, with why.",
    "careers_sort": "Careers: keeps the agent's sorting of new job leads.",
    "submit_connections": "Careers: keeps the student's LinkedIn connections from their own data export.",
    "submit_people": "Careers: keeps people worth writing to at one company, found on public pages.",
    "submit_company_research": "Careers: keeps a short sourced note on a company, for 30 days.",
    "submit_voice": "Careers: keeps a short description of how the student writes, from their own sent mail.",
    "careers_remember": "Careers: saves something lasting about the student to their memory.",
    "submit_outreach": "Careers: records one step of writing to a person: drafted, sent, replied or stopped.",
    "careers_forget_people": "Careers: on the student's ask, deletes the people named and what was written to them.",
    "careers_forget_connections": "Careers: on the student's ask, deletes every connection StudyBuddy holds for them.",
    "careers_check_file": "Careers: counts the lines of a file it is given and keeps none of it.",
    "careers_accounts": "Careers: records which of the student's own accounts the agent can use in this chat.",
}
DOCS_DESC = ("How to connect StudyBuddy to Muse, ChatGPT or Claude, what to ask it, and what each of its tools reads or "
             "changes in a student's account.")


def docs(base_url: str, describe: list[dict]) -> str:
    """The guide at /docs: set up, examples, every tool and whether it reads or changes, limits, support."""
    rows = "".join(f"<tr><td><code>{esc(t['name'])}</code></td><td>{esc(TOOL_DOCS[t['name']])}</td>"
                   f"<td>{'Reads' if t['annotations']['readOnlyHint'] else 'Changes'}</td></tr>" for t in describe)
    li = lambda items: "".join(f"<li>{esc(i)}</li>" for i in items)   # noqa: E731
    body = (
        "<main class=legal><h1>StudyBuddy connector guide</h1>"
        "<p>StudyBuddy connects a student's Canvas account to their own Muse, ChatGPT or Claude. It knows their classes, deadlines and "
        "readings, stages the week's work, and the student's AI writes notes, practice quizzes and drafts back into StudyBuddy for "
        "the student to review. StudyBuddy is free, and so is Muse.</p>"
        "<h2>Set up</h2><ol>"
        "<li>Sign in at <a href='/signup'>app.studybuddy.example</a> with Google.</li>"
        "<li>Connect Canvas on StudyBuddy's setup page with the StudyBuddy for Canvas extension, in Chrome on a computer. The "
        "student can remove it from Chrome at any time.</li>"
        f"<li>In Muse, ChatGPT or Claude, add a custom connector with the address <code>{esc(base_url.rstrip('/'))}/mcp</code>, "
        "then sign in to StudyBuddy when asked and press Connect. In Muse, pasting "
        f"<a href='/muse.md'>{esc(base_url.rstrip('/'))}/muse.md</a> walks the student "
        "through every step.</li></ol>"
        "<h2>What to ask</h2><ul>" + "".join(f"<li>“{esc(q)}” {esc(a)}</li>" for q, a in ASKS) + "</ul>"
        "<h2>Tools</h2><p>Reads means the tool changes nothing. Changes means it saves or changes something, in the "
        "student's StudyBuddy account unless its line says otherwise. Nothing is ever submitted to Canvas. Notes, mock "
        "exams and document drafts are also copied to the student's own Google Drive when they have connected it. Code "
        "stays in StudyBuddy: a source file or a project of files is downloaded from there, a project as a zip.</p>"
        f"<div class=tools><table><thead><tr><th>Tool</th><th>What it does</th><th>Effect</th></tr></thead>"
        f"<tbody>{rows}</tbody></table></div>"
        f"<h2>What StudyBuddy never does</h2><ul>{li(NEVER)}"
        "<li>Reads a course's AI policy: knowing it is the student's job, and every draft is for them to rewrite</li>"
        "</ul>"
        "<h2>Privacy, support and removal</h2>"
        "<p>What StudyBuddy keeps and for how long is in the <a href='/privacy'>privacy policy</a>; the rules of use are "
        "in the <a href='/terms'>terms</a>. StudyBuddy is for students aged 13 and older. To disconnect an agent, remove "
        "StudyBuddy from the agent's connectors or press Disconnect in StudyBuddy's Settings; deleting the account there "
        "revokes every grant and deletes the student's data. Questions to "
        "<a href='mailto:support@app.studybuddy.example'>support@app.studybuddy.example</a>.</p></main>"
    )
    return site.SiteChrome.document("StudyBuddy connector guide", body, base_url, "/docs", DOCS_DESC)
