"""A grammar and spelling pass over the drafted work, before it is uploaded.

Harper (harper-cli, `brew install harper`) runs offline and only flags
mistakes -- it writes nothing. That makes it the one automated check that
applies even in a course whose policy forbids AI-written drafts, and the
last look at Ari's own edits before the Doc is minted.

Findings are advisory. The upload script prints them and uploads anyway: a
draft with a typo is still his to fix, and blocking on a checker's opinion
would cost more hours than the typo.
"""
from __future__ import annotations

import json
import shutil
import subprocess

from .homework import DRAFT_HEADING, draft_body

# American, because the university is. British spellings in a draft are
# reported as what they are: something an American grader may mark.
_ARGV = ["harper-cli", "lint", "--format", "json", "--quiet", "--no-color",
         "--dialect", "us"]
# Kinds that are mistakes. Everything else Harper emits is an opinion
# (Style, Readability, Redundancy, WordChoice, Enhancement) or a markdown
# artefact (Formatting: table spacing, dashes, en-dash ranges), and on the
# first six real drafts those outnumbered the mistakes ten to one.
_MISTAKES = {"Spelling", "Grammar", "Typo", "Agreement", "Capitalization",
             "Punctuation", "Malapropism", "Eggcorn", "BoundaryError"}


def proofread(brief: str) -> list[str]:
    """One line per finding, numbered by the line in the BRIEF file.

    Only the Draft section is checked. The prompt above it is the instructor's
    text and the policy is a quoted syllabus; neither is Ari's to correct.
    """
    body = draft_body(brief)
    if not body.strip():
        return []
    if not shutil.which(_ARGV[0]):
        return [f"not proofread, no {_ARGV[0]} on PATH"]
    # draft_body starts at the heading, so its line 1 is the heading's line.
    offset = brief[:brief.index(DRAFT_HEADING)].count("\n")
    run = subprocess.run(_ARGV, input=body, capture_output=True, text=True,
                         timeout=60)
    # Exit 1 means lints were found, not failure; a stderr note about a
    # missing user dictionary is normal. Anything without JSON is a failure.
    try:
        files = json.loads(run.stdout)
    except json.JSONDecodeError:
        return [f"not proofread, {_ARGV[0]} failed: {run.stderr.strip()[:120]}"]
    out = []
    for lint in files[0].get("lints", []) if files else []:
        word = lint["matched_text"]
        if lint["kind"] not in _MISTAKES:
            continue
        # An unknown capitalised word is a name (Csikszentmihalyi, Freedonia)
        # or an acronym (PPF), not a misspelling. Sentence-initial typos are
        # lost with them; that is the cheaper error.
        if lint["kind"] == "Spelling" and word[:1].isupper():
            continue
        fix = ""
        if lint.get("suggestions"):
            fix = " -> " + lint["suggestions"][0].removeprefix("Replace with: ")
        out.append(f"line {lint['line'] + offset}: {lint['message']} "
                   f"[{word}]{fix}")
    return out
