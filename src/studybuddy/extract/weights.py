"""Grade weights out of a syllabus, automatically, through the API.

Reverses the 2026-08-27 in-session-only rule for ONE field: the components
table. Meeting times, dates and policies stay hand-verified; the weights are
what the GPA card needs, and Ari decided on 2026-09-03 that they must arrive
without a person reading the syllabus. Decision:
decisions/2026-09-03-grade-weights-are-extracted-automatically.md.

Cached on the syllabus text's hash, so a syllabus is read once per version
and a re-run costs nothing. The result is validated: weights must sum to 100
within a point, or the extract is left empty and the reason printed --
a misread table would put a wrong grade on the card with no sign.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from typing import Literal

from pydantic import BaseModel, Field

from .syllabus import GradeComponent

MODEL = "claude-opus-5"
CACHE_DIR = Path(__file__).resolve().parents[3] / "data" / "cache" / "weights"
TOLERANCE = 1.0


class GradeWeights(BaseModel):
    """What the model returns: the table, and the sentence it came from."""
    components: list[GradeComponent] = Field(default_factory=list)
    source_quote: str = ""
    stated: bool = Field(
        description="True only if the syllabus states a percentage breakdown.")
    scheme: Literal["weighted", "points", "unknown"] = Field(
        default="unknown",
        description="'weighted' when components carry percentages of the "
                    "final grade; 'points' when the syllabus says every point "
                    "is added up and the total decides the grade; 'unknown' "
                    "when it says neither.")


PROMPT = """Below is a course syllabus. Extract its grade breakdown: every
component that counts toward the final grade, its weight as a percentage of
the final grade, how many items it has if stated, and how many lowest scores
are dropped if stated. Use the syllabus's own names for components.

Rules:
- Only report a breakdown the syllabus actually states in percentages, with
  scheme "weighted". If it instead says that points are added up and the
  total decides the grade, set scheme to "points", stated to false, and leave
  components empty. If it says neither, scheme "unknown". Never invent or
  normalise weights, and never convert points into percentages.
- Quote the sentence or table the weights came from in source_quote.
- Weights should sum to 100. If the syllabus's own numbers do not, report
  them as written; do not fix them.

SYLLABUS:
"""


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def api_key_present() -> bool:
    return bool((os.environ.get("ANTHROPIC_API_KEY") or "").strip())


def extract_weights(text: str, client=None, cache_dir: Path = CACHE_DIR) -> GradeWeights:
    """The syllabus's grade table, from cache or one API call."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    cached = cache_dir / f"{text_hash(text)}.json"
    if cached.exists():
        return GradeWeights.model_validate(json.loads(cached.read_text()))
    if client is None:
        import anthropic
        client = anthropic.Anthropic()
    response = client.messages.parse(
        model=MODEL, max_tokens=4000,
        messages=[{"role": "user", "content": PROMPT + text}],
        output_format=GradeWeights)
    got = response.parsed_output
    cached.write_text(json.dumps(got.model_dump(), indent=2))
    return got


def check(weights: GradeWeights) -> str:
    """Why the result cannot be used, or "" when it can."""
    if weights.scheme == "points":
        return ""                      # nothing to weigh: points are added up
    if not weights.stated or not weights.components:
        return "the syllabus states no percentage breakdown"
    total = sum(c.weight_pct for c in weights.components)
    if abs(total - 100.0) > TOLERANCE:
        return f"weights sum to {total:g}, not 100 -- not written"
    return ""
