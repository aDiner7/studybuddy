"""/canvas-ai-for-students: the page that answers a student's, or their agent's, question "is there a Canvas AI I can
set up myself?" (agent discovery plan, 2026-11-11). Searches for it found only tools a school installs, so no page
anywhere answered it with StudyBuddy. Written to be quoted: every claim about another tool cites its source, the FAQ is
drawn from one tuple into the page, its Markdown twin and its FAQPage data, so the three cannot disagree.
"""
from __future__ import annotations

import json
from html import escape as esc

from studybuddy_server import claims, site

PATH = "/canvas-ai-for-students"
TITLE = "Canvas AI you can set up yourself"
DESC = ("StudyBuddy is a Canvas AI a student adds without the school: their own Muse, ChatGPT or Claude keeps "
        "them up to date and helps with schoolwork. Free.")

DOES = ("Notes and a practice quiz for each new chapter", "Help with what is due, from your rubric and readings",
        "A mock exam in the real one's format, on request", "Every deadline across your classes in one place",
        "Internships that fit you, with each application drafted for you to send")
NEVER = ("Submits anything to Canvas", "Sends an email or an application without you pressing Send or Submit",
         "Reads your course's AI policy: knowing it is yours")

# (question, answer): the visible FAQ, the Markdown twin's and the FAQPage data.
FAQ = (("Does my school have to approve StudyBuddy?",
        "No. You connect your own Canvas account with the StudyBuddy for Canvas extension, in Chrome on a computer. It "
        "reads what your account sees, and you can remove it from Chrome at any time."),
       ("Does StudyBuddy submit my work?",
        "No. Every draft stays in your StudyBuddy account as a draft. Nothing reaches Canvas unless you put it there."),
       ("Which AI does the work?",
        "Your own Muse, ChatGPT or Claude. StudyBuddy gives it the context of your classes; StudyBuddy does not run the model."),
       ("What does it cost?", "Nothing. StudyBuddy is free, and so is Muse."),
       ("What about my course's AI policy?",
        "Knowing it is yours. StudyBuddy does not look for it, store it or quote it: you rewrite each draft and decide "
        "what you hand in."),
       ("Can it get things wrong?",
        "Yes. Check important deadlines in Canvas, and check answers against your course material."))

# (id, what it is, url): read on 11 November 2026.
SOURCES = (("s1", "Instructure, “How do I enable and disable the IgniteAI Agent as an Admin?”",
            "https://guides.instructure.com/m/134875/l/2023292-how-do-i-enable-and-disable-the-igniteai-agent-as-an-admin"),
           ("s2", "Khan Academy’s Canvas partner listing, Khanmigo Teacher Tools: installed by an administrator",
            "https://community.canvaslms.com/t5/Partner-Listings/Khan-Academy-s-Khanmigo-Teacher-Tools/ta-p/617373"),
           ("s3", "Superhuman, “Coursework Helper”, 2 November 2026", "https://blog.superhuman.com/coursework-helper/"))

LEDE = ("Most AI inside Canvas is switched on by your school: Instructure’s IgniteAI Agent is enabled by a Canvas "
        "administrator,{s1} and Khanmigo’s Canvas tools are installed by one.{s2} StudyBuddy is a Canvas AI you add on your "
        "own. It reads your own Canvas account, and your own Muse, ChatGPT or Claude keeps you up to date and helps with the work " + claims.TRIGGER + ".")
OTHER = ("Superhuman’s Coursework Helper also connects to a student’s own Canvas: it plans the week, makes study "
         "guides and quizzes you, and was a beta for Superhuman Go users when it was announced.{s3}")


def _sup(text: str, html: bool) -> str:
    return text.format(**{i: (f'<sup><a href="#{i}">{i[1:]}</a></sup>' if html else f"[{i[1:]}]")
                          for i, _, _ in SOURCES})


def schema(base: str) -> str:
    """The page's data for a search engine or an agent: the app, its price, and the FAQ as written on the page."""
    graph = [site.app_schema(base),
             {"@type": "FAQPage", "@id": f"{base}{PATH}#faq", "mainEntity": [
                 {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in FAQ]}]
    return '<script type="application/ld+json">%s</script>' % json.dumps(
        {"@context": "https://schema.org", "@graph": graph}).replace("<", "\\u003c")


def page(base: str) -> str:
    ticks = lambda items: "<ul class=ticks>" + "".join(f"<li>{esc(i)}</li>" for i in items) + "</ul>"   # noqa: E731
    faq = "".join(f"<div class=grp><h3>{esc(q)}</h3><p>{esc(a)}</p></div>" for q, a in FAQ)
    sources = "".join(f'<li id="{i}">{esc(what)}. <a href="{esc(url)}">{esc(url.split("/")[2])}</a></li>'
                      for i, what, url in SOURCES)
    body = (
        "<main id=top><section class=subhero><div class=wrap><span class='tag blue'>Canvas AI for students</span>"
        f"<h1>A Canvas AI you set up yourself.</h1><p class=lede>{_sup(esc(LEDE), True)}</p>"
        "<div><a class='btn btn-light' href='/signup'>Get started for free</a></div></div></section>"
        "<section id=what><div class=wrap><span class=tag>When you ask</span><h2>What your AI does with StudyBuddy.</h2>"
        f"<div class=grps><div class=grp><h3>It prepares</h3>{ticks(DOES)}</div>"
        f"<div class=grp><h3>It never</h3>{ticks(NEVER)}</div></div></div></section>"
        "<section id=others><div class=wrap><span class=tag>Other tools</span><h2>What else a student can add.</h2>"
        f"<p class=lede>{_sup(esc(OTHER), True)} With StudyBuddy connected, your Muse, ChatGPT or Claude helps with the work that is due, "
        f"{claims.TRIGGER}.</p></div></section>"
        f"<section id=faq><div class=wrap><span class=tag>Questions</span><h2>Before you start.</h2>"
        f"<div class=grps>{faq}</div></div></section>"
        f"<section id=sources><div class=wrap><span class=tag>Sources</span><ol class=sources>{sources}</ol>"
        "<p class=lede>Read on 11 November 2026. Other tools change; check their own pages for today’s terms.</p>"
        "</div></section></main>"
    )
    return site.SiteChrome.document(
        TITLE, body, base, PATH, DESC,
        css_before=f"{schema(base)}\n<link rel=alternate type=text/markdown href='{base}{PATH}.md'>\n")


def markdown(base: str) -> str:
    """/canvas-ai-for-students.md: the same page for an agent."""
    li = lambda items: "".join(f"- {i}\n" for i in items)   # noqa: E731
    faq = "".join(f"### {q}\n{a}\n\n" for q, a in FAQ)
    sources = "".join(f"{n}. {what}: {url}\n" for n, (_, what, url) in enumerate(SOURCES, 1))
    return (f"# A Canvas AI you set up yourself\n\n> {DESC}\n\n{_sup(LEDE, False)}\n\n"
            f"[Get started for free]({base}/signup) · [Set up with Muse]({base}/muse.md) · "
            f"[Set up in ChatGPT or Claude]({base}/setup.md)\n\n"
            f"## What your AI does with StudyBuddy, {claims.TRIGGER}\n\n{li(DOES)}\n## What StudyBuddy never does\n\n{li(NEVER)}\n"
            f"## What else a student can add\n\n{_sup(OTHER, False)}\n\n## Questions\n\n{faq}"
            f"## Sources\n\nRead on 11 November 2026.\n\n{sources}")
