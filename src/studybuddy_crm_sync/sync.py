"""The sync itself: map a signup to a Twenty Person and upsert it.

Idempotent by construction: every Person carries the signup's id in the
`studybuddyUserId` field, and each record is looked up by that field before a
write, so a rerun PATCHes and never creates a second row. The cursor advances
only past records that upserted cleanly, and never in a dry run.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from . import config, studybuddy, state
from .config import Config
from .twenty import TwentyClient


def split_name(name: str | None, email: str) -> tuple[str, str]:
    """First/last from a StudyBuddy display name, falling back to the email local
    part. The first whitespace token is the first name; the rest, if any, is
    the last name."""
    parts = (name or "").split()
    if not parts:
        local = email.split("@", 1)[0] if email else ""
        return local, ""
    return parts[0], " ".join(parts[1:])


def person_payload(signup: studybuddy.Signup, cfg: Config) -> dict:
    """The Twenty Person body for a signup, under the configured field names."""
    first, last = split_name(signup.name, signup.email)
    f = cfg.fields
    return {
        f.name: {"firstName": first, "lastName": last},
        f.emails: {"primaryEmail": signup.email},
        f.contact_type: cfg.contact_type_value,
        f.school: signup.school,
        f.lead_source: cfg.lead_source_value,
        f.signed_up: True,
        f.studybuddy_user_id: signup.student_id,
        f.social_handle: signup.instagram,
    }


@dataclass
class Result:
    created: int = 0
    updated: int = 0
    would_create: int = 0
    would_update: int = 0
    stopped_at: str | None = None          # student_id of the record that failed
    error: str | None = None               # redacted reason the run stopped
    cursor_advanced: bool = False
    cursor: state.Cursor | None = None
    seen: int = 0                          # rows the door returned
    processed: list[tuple[str, str]] = field(default_factory=list)  # (student_id, action)


def _bounds(cursor: state.Cursor | None,
            since: str | None) -> tuple[datetime | None, tuple[datetime, str] | None]:
    """The door's `p_since` and the client-side skip tuple.

    With an explicit --since the lower bound is that instant and the skip
    tuple guards only the boundary (empty id sorts before any real id), so
    every row at or after --since is included. With a stored cursor the bound
    is the cursor's instant and the skip tuple is the full cursor, so the
    exact last-done row is skipped but newer rows sharing its instant are not.
    """
    if since is not None:
        try:
            since_dt = datetime.fromisoformat(since)
        except ValueError:
            raise ValueError(f"--since is not an ISO 8601 timestamp: {since!r}") from None
        return since_dt, (since_dt, "")
    if cursor is not None:
        return cursor.created_at, cursor.as_tuple()
    return None, None


def upsert(client: TwentyClient, cfg: Config, signup: studybuddy.Signup,
           dry_run: bool) -> str:
    """Look the Person up by studybuddyUserId and create or update. Returns the
    action taken: created/updated, or would_create/would_update in a dry run."""
    existing = client.find_person_by_studybuddy_id(signup.student_id, cfg.fields.studybuddy_user_id)
    if dry_run:
        return "would_update" if existing else "would_create"
    payload = person_payload(signup, cfg)
    if existing:
        client.update_person(existing["id"], payload)
        return "updated"
    client.create_person(payload)
    return "created"


def run(cfg: Config, *, since: str | None = None, limit: int = 500,
        dry_run: bool = False, conn=None, client: TwentyClient | None = None,
        log=None) -> Result:
    """Read new signups and upsert each. Stops at the first failure without
    advancing past it; persists the cursor only after real (non-dry) success."""
    log = log or (lambda _m: None)
    cursor = state.load(cfg.state_path)
    p_since, skip = _bounds(cursor, since)

    own_conn = conn is None
    own_client = client is None
    if client is None:
        client = TwentyClient(cfg.twenty_base_url, cfg.read_api_key())
    if conn is None:
        conn = studybuddy.connect(cfg.studybuddy_database_url)
    try:
        rows = studybuddy.read_signups(conn, p_since, limit)
    finally:
        if own_conn:
            conn.close()
    del own_client  # the client holds no closable resource

    fresh = [s for s in rows if skip is None or (s.created_at, s.student_id) > skip]
    result = Result(seen=len(rows), cursor=cursor)
    log(f"{len(rows)} row(s) from the door, {len(fresh)} new since the cursor")

    new_cursor = cursor
    for s in fresh:
        try:
            action = upsert(client, cfg, s, dry_run)
        except Exception as e:  # noqa: BLE001 - stop; do not advance past a record we did not finish
            result.stopped_at = s.student_id
            result.error = config.redact(e)
            log(f"stopped at {s.student_id}: {result.error}")
            break
        result.processed.append((s.student_id, action))
        if action == "created":
            result.created += 1
        elif action == "updated":
            result.updated += 1
        elif action == "would_create":
            result.would_create += 1
        elif action == "would_update":
            result.would_update += 1
        if not dry_run:
            new_cursor = state.Cursor(created_at=s.created_at, student_id=s.student_id)

    if not dry_run and new_cursor is not None and new_cursor != cursor:
        state.save(cfg.state_path, new_cursor)
        result.cursor = new_cursor
        result.cursor_advanced = True
        log(f"cursor at {new_cursor.created_at.isoformat()} / {new_cursor.student_id}")
    return result


def _metadata_objects(meta: dict) -> list:
    """The object list from Twenty's /rest/metadata/objects, across the shapes
    it has been seen to return: ``{"data": [objects...]}`` (data is the list),
    ``{"data": {"objects": [...]}}`` and a bare ``{"objects": [...]}``. Returns
    [] for anything else, so a surprise shape reports every field missing
    rather than crashing with ``'list' object has no attribute 'get'``."""
    if not isinstance(meta, dict):
        return []
    data = meta.get("data")
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("objects"), list):
        return data["objects"]
    if isinstance(meta.get("objects"), list):
        return meta["objects"]
    return []


def check_fields(cfg: Config, *, client: TwentyClient | None = None) -> dict[str, bool]:
    """Report whether each configured Person field exists in Twenty's metadata.

    Composite fields (`name`, `emails`) are Twenty built-ins; the custom ones
    the sync relies on are what this really checks."""
    if client is None:
        client = TwentyClient(cfg.twenty_base_url, cfg.read_api_key())
    meta = client.metadata_objects()
    objects = _metadata_objects(meta)
    person = next((o for o in objects
                   if o.get("nameSingular") == "person" or o.get("namePlural") == "people"), None)
    present: set[str] = set()
    if person:
        fields_node = person.get("fields")
        items = fields_node.get("edges") if isinstance(fields_node, dict) else fields_node
        for it in items or []:
            node = it.get("node", it) if isinstance(it, dict) else {}
            name = node.get("name")
            if name:
                present.add(name)
    f = cfg.fields
    wanted = {
        f.name, f.emails, f.contact_type, f.school, f.lead_source,
        f.signed_up, f.studybuddy_user_id, f.social_handle,
    }
    return {name: name in present for name in sorted(wanted)}
