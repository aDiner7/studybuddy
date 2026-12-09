"""Per-course NotebookLM notebooks: deciding what still needs ingesting.

Split of responsibility, forced by a real constraint: NotebookLM is reached
through an MCP connector, and MCP is available to a Claude Code session but NOT
to a Python process run by launchd. So this module computes DETERMINISTICALLY
what should be in each notebook and what is not there yet, and the scheduled
Claude task performs the uploads. The hard part is the diff, and the diff is
testable offline.

Sources are identified by a content hash, not a filename. A deck that is
re-extracted with the same text must not be ingested twice -- free notebooks cap
at 50 sources, and a duplicate corpus also degrades the answers.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "data" / "notebooks.json"
MANIFEST = ROOT / "data" / "cache" / "notebook-manifest.json"
QUEUE = ROOT / "data" / "cache" / "notebook-queue.json"

# NotebookLM free tier. Exceeding it fails the upload, so it is a hard stop here
# rather than a surprise mid-run.
MAX_SOURCES = 50


@dataclass(frozen=True)
class Source:
    course: str
    title: str
    text: str
    digest: str

    def queued(self) -> dict:
        """What the Claude task needs to call add_source. Text included: the
        task should not have to go back to disk to find it."""
        return asdict(self)


def digest_of(text: str) -> str:
    """Content identity. Whitespace-normalised so a re-extract that only
    reflows lines is recognised as the same source."""
    normalised = " ".join(text.split())
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()[:16]


NOTEBOOK_HOST = "https://notebooklm.google.com/notebook/"
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
                   re.IGNORECASE)


def normalise_url(url: str) -> str:
    """Canonical notebook URL, or "" if there is no notebook id in it.

    Ari pasted `notebook.google.com` twice -- the real host is
    `notebooklm.google.com`, and the home page carries no id at all. Rather than
    let a wrong host reach the connector as a mystery failure, keep only the
    notebook id and rebuild the URL the connector documents.
    """
    found = _UUID.search(url or "")
    return f"{NOTEBOOK_HOST}{found.group(0).lower()}" if found else ""


def load_registry(path: Path = REGISTRY) -> dict[str, str]:
    """Course code -> NotebookLM notebook URL, INCLUDING unconfigured ones.

    Entries with an empty URL are kept deliberately. Filtering them out here
    made every course silently disappear and the caller could never report
    "not wired up yet" -- it read as "nothing to do", which is a different and
    much worse message.

    Ari has to create and share each notebook by hand: the connector cannot
    create one, and its own docs say not to register a notebook unprompted.
    """
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    notebooks = data.get("notebooks") or {}
    return {k: normalise_url(v) for k, v in notebooks.items()
            if isinstance(v, str)}


def load_expected_titles(path: Path = REGISTRY) -> dict[str, str]:
    """Course code -> the Canvas course NAME its notebook must carry.

    Exists because a link was once filed under the wrong course: the notebook
    was "The Physical Universe" (PHY-1021) and it went in under COM-1320.
    Nothing caught it, because nothing compared. Sources pushed into the wrong
    notebook cannot be pulled back, so the check belongs BEFORE the upload.
    """
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    titles = data.get("expected_title") or {}
    return {k: v for k, v in titles.items() if isinstance(v, str) and v}


def title_matches(actual: str, expected: str) -> bool:
    """Whether a notebook's real title identifies the expected course.

    Lenient on case, spacing and surrounding words -- Ari names notebooks by
    hand -- but it must actually contain the course name. An empty or missing
    title is NOT a match: unknown is not permission.
    """
    if not actual or not expected:
        return False
    squash = lambda text: " ".join(text.lower().split())
    return squash(expected) in squash(actual)


def load_manifest(path: Path = MANIFEST) -> dict[str, list[str]]:
    """Course code -> digests already ingested."""
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def save_manifest(manifest: dict[str, list[str]], path: Path = MANIFEST) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True))


def collect_sources(
    course: str,
    syllabus_paths: list[Path],
    material_paths: list[Path],
    note_paths: list[Path],
) -> list[Source]:
    """Everything that belongs in one course's notebook, deduplicated by content.

    Order matters: the syllabus first, because it is what makes the rest
    interpretable -- it names the grading scheme the lectures never restate.
    """
    sources: list[Source] = []
    seen: set[str] = set()
    for kind, paths in (("syllabus", syllabus_paths),
                        ("lecture", material_paths),
                        ("notes", note_paths)):
        for path in sorted(paths):
            try:
                text = path.read_text()
            except OSError:
                continue
            if not text.strip():
                continue
            fingerprint = digest_of(text)
            if fingerprint in seen:
                continue
            seen.add(fingerprint)
            sources.append(Source(course=course,
                                  title=f"{course} {kind}: {path.stem}",
                                  text=text, digest=fingerprint))
    return sources


def pending(sources: list[Source], already: list[str], limit: int = MAX_SOURCES
            ) -> tuple[list[Source], list[Source]]:
    """(to upload, refused for exceeding the cap).

    The overflow is RETURNED rather than silently dropped. A notebook quietly
    missing half a course is worse than being told it is full.
    """
    known = set(already)
    fresh = [s for s in sources if s.digest not in known]
    room = max(0, limit - len(known))
    return fresh[:room], fresh[room:]


def write_queue(items: list[Source], path: Path = QUEUE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps([s.queued() for s in items], indent=2))
