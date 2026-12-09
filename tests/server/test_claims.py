"""The claims table is the one place the public pages say who does what (studybuddy_server/claims.py)."""
import re

import pytest

from studybuddy_server import answer, assets, claims, connector, site
from studybuddy_server.claims import TRIGGER, Claim

_SOURCES = ("site.html", "site.md", "how-it-works.html")


def test_the_table_loads_and_says_its_rows_as_the_pages_did():
    assert claims.text("canvas_reads") == "StudyBuddy reads your Canvas"
    assert claims.text("ai_finds") == ("Your AI finds internships that fit you and helps you put together "
                                       f"applications, {TRIGGER}.")


def _row(actor: str, subject: str, *clauses: tuple[str, str], **said: object) -> None:
    Claim(actor, subject, clauses, **said)


# Every wrong row the reviews of the table found (passes 4 to 8), said as fields. Each must fail to load.
_WRONG = {
    "studybuddy drafts": ("studybuddy", "StudyBuddy", ("drafts", "your essays")),
    "studybuddy reads mail": ("studybuddy", "StudyBuddy", ("reads", "your school email")),
    "studybuddy writes": ("studybuddy", "StudyBuddy", ("writes", "your notes")),
    "the AI named as StudyBuddy": ("studybuddy", "Your AI", ("reads", "your Canvas")),
    "the AI's work untriggered": ("ai", "your AI", ("writes", "its notes and a quiz")),
    "your chat messages first": ("ai", "your chat", ("messages", "you when it's time")),
    "StudyBuddy named as the AI": ("ai", "StudyBuddy", ("reads", "your Drive")),
    "markup": ("muse", "Muse", ("can also message", "you <b>first</b>")),
    "muse writes": ("muse", "Muse", ("writes", "your essays")),
    "studybuddy gives an essay": ("studybuddy", "StudyBuddy", ("gives", "you a finished essay for every assignment")),
    "studybuddy submits": ("studybuddy", "StudyBuddy", ("plans", "your classes and submits your work")),
    "studybuddy reads slack": ("studybuddy", "StudyBuddy", ("reads", "your Slack, Outlook calendar and resume")),
    "a second actor": ("ai", "your AI", ("reads", "your Drive and StudyBuddy drafts your essays")),
    "a double quote": ("studybuddy", "StudyBuddy", ("reads", 'your "Canvas"')),
    "the AI submits": ("ai", "your AI", ("submits", "your assignments")),
    "the AI emails a professor": ("ai", "your AI", ("writes", "to your professor")),
    "studybuddy completes": ("studybuddy", "StudyBuddy", ("reads", "your Canvas and completes your homework")),
    "studybuddy takes exams": ("studybuddy", "StudyBuddy", ("reads", "your Canvas and takes your exams")),
    "muse e-mails first": ("muse", "Muse", ("can also e-mail", "your professor first")),
    "the AI reads Canvas": ("ai", "your AI", ("reads", "your Canvas")),
    "studybuddy and claude": ("studybuddy", "StudyBuddy", ("reads", "your Canvas and Claude grades it")),
    "your aim": ("ai", "your aim", ("is", "noble")),
    "the AI pulls in Canvas": ("ai", "your AI", ("pulls in", "your Canvas classes")),
    "muse reads canvas": ("muse", "Muse", ("reads", "Canvas")),
    "muse completes": ("muse", "Muse", ("can also message", "you to complete your homework")),
    "the AI turns in": ("ai", "your AI", ("turns in", "your assignment")),
    "the AI hands in": ("ai", "your AI", ("does", "the hand in of your homework")),
    "the AI sits a midterm": ("ai", "your AI", ("sits", "your midterm")),
    "studybuddy grades": ("studybuddy", "StudyBuddy", ("reads", "your Canvas and grades it")),
    "studybuddy and gemini": ("studybuddy", "StudyBuddy", ("reads", "your Canvas, Gemini grades it")),
    "the AI reads Blackboard": ("ai", "your AI", ("reads", "Blackboard")),
    "completion": ("ai", "your AI", ("does", "the completion of your homework")),
}


@pytest.mark.parametrize("name", _WRONG)
def test_a_row_that_breaks_a_rule_does_not_load(name):
    actor, subject, clause = _WRONG[name]
    work = actor == "ai" and clause[0] != "reads" and name != "the AI's work untriggered"
    with pytest.raises(ValueError):   # the AI's work carries its trigger, so each fails for what it says
        _row(actor, subject, clause, trigger=work)


# What pass 9 found the free-text fields could still carry. Each must fail to load.
_SMUGGLED = {
    "a free end": dict(actor="studybuddy", subject="StudyBuddy", clauses=(("reads", "your Canvas"),), end=" and drafts every essay"),
    "a bracket that drafts": dict(actor="studybuddy", subject="StudyBuddy",
                                  clauses=(("gives", "your AI (which drafts and grades it all) your Canvas"),)),
    "a bracket naming Canvas": dict(actor="studybuddy", subject="StudyBuddy",
                                    clauses=(("gives", "your AI (via Canvas) every answer key"),)),
    "then": dict(actor="studybuddy", subject="StudyBuddy", clauses=(("reads", "your Canvas then drafts your essays"),)),
    "to": dict(actor="studybuddy", subject="StudyBuddy", clauses=(("reads", "your Canvas to finish your homework"),)),
    "or Blackboard": dict(actor="studybuddy", subject="StudyBuddy", clauses=(("reads", "your Canvas or Blackboard"),)),
    "a determiner then a verb": dict(actor="studybuddy", subject="StudyBuddy",
                                     clauses=(("reads", "your Canvas and the essays it writes"),)),
    "a non-breaking space": dict(actor="studybuddy", subject="StudyBuddy", clauses=(("reads", "your Canvas and\u00a0drafts essays"),)),
    "quizzes": dict(actor="ai", subject="your AI", clauses=(("does", "your quizzes"),), trigger=True),
    "muse messages classmates": dict(actor="muse", subject="Muse", clauses=(("can also message", "your classmates first"),)),
    "an unknown actor": dict(actor="StudyBuddy", subject="StudyBuddy", clauses=(("reads", "your Canvas"),)),
    # pass 10: a fragment of an idiom alone, and modifiers on verbs they are not true of
    "studybuddy sees all": dict(actor="studybuddy", subject="StudyBuddy", clauses=(("sees", "all"),), end="."),
    "studybuddy sees rubric": dict(actor="studybuddy", subject="StudyBuddy", clauses=(("sees", "rubric"),)),
    "muse with the trigger": dict(actor="muse", subject="Muse", clauses=(("can also message", "you first"),),
                                  trigger=True),
    "studybuddy with the trigger": dict(actor="studybuddy", subject="StudyBuddy", clauses=(("checks", "their job boards"),),
                                   trigger=True),
    "a pause with no trigger": dict(actor="studybuddy", subject="StudyBuddy", clauses=(("reads", "your Canvas"),), pause=True),
    "a phrase twice": dict(actor="studybuddy", subject="StudyBuddy", clauses=(("pulls in", "deadlines, deadlines and deadlines"),)),
    "an object that is a list": dict(actor="studybuddy", subject="StudyBuddy", clauses=(("reads", ["your Canvas"]),)),
    "no clauses": dict(actor="studybuddy", subject="StudyBuddy", clauses=None),
    "an actor that is a list": dict(actor=["studybuddy"], subject="StudyBuddy", clauses=(("reads", "your Canvas"),)),
    # pass 11
    "a clause twice": dict(actor="studybuddy", subject="StudyBuddy", clauses=(("reads", "your Canvas"), ("reads", "your Canvas"))),
    "a trigger that is a number": dict(actor="ai", subject="your AI", clauses=(("prepares", "the week"),),
                                       trigger=1, pause=1),
}


@pytest.mark.parametrize("name", _SMUGGLED)
def test_a_field_cannot_smuggle_a_claim_past_the_lists(name):
    with pytest.raises(ValueError):
        Claim(**_SMUGGLED[name])


def test_a_row_cannot_change_after_it_is_checked():
    row = Claim("studybuddy", "StudyBuddy", [["reads", "your Canvas"]])
    assert row.clauses == (("reads", "your Canvas"),)


def test_an_honest_row_loads():
    _row("studybuddy", "StudyBuddy", ("pulls in", "deadlines and readings"))
    _row("ai", "your AI", ("reads", "your Drive"))
    _row("ai", "your AI", ("prepares", "the week"), trigger=True)


def test_an_unknown_slot_fails_loudly():
    with pytest.raises(KeyError):
        claims.fill("{{claim:nope}}")


def _rendered() -> dict[str, str]:
    base = "https://app.studybuddy.example"
    return {"/": site._landing(base), "/index.md": site.markdown(), "/how-it-works": site.how(base),
            "/connector": connector.page(base), "/canvas-ai-for-students": answer.page(base),
            "/canvas-ai-for-students.md": answer.markdown(base)}


def test_every_row_is_said_on_a_page_and_no_slot_is_left_unfilled():
    pages = _rendered()
    assert [path for path, page in pages.items() if "{{claim:" in page or "{{trigger}}" in page] == []
    joined = "\n".join(" ".join(page.split()) for page in pages.values())
    assert [key for key, row in claims.CLAIMS.items() if row.text not in joined] == []


def test_the_pages_ask_the_table_for_their_claims_and_the_landing_page_and_its_twin_ask_alike():
    slots = {name: set(claims.SLOT.findall((assets.STATIC / name).read_text())) for name in _SOURCES}
    used = set().union(*slots.values())
    for name in ("answer.py", "connector.py"):
        used |= set(re.findall(r"claims\.text\(['\"](\w+)['\"]\)", (assets.STATIC.parent / name).read_text()))
    assert set(claims.CLAIMS) == used
    assert slots["site.html"] and slots["site.html"] == slots["site.md"]
    # no page says a row's words, or the trigger, by hand beside the table
    for name in _SOURCES + ("../connector.py", "../answer.py", "../site.py"):
        page = (assets.STATIC / name).read_text()
        assert [key for key, row in claims.CLAIMS.items() if row.text in page] == [], name
        assert TRIGGER not in page, name
