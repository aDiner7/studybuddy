"""Read-only export of one student's notes, homework and mock-exam items for the brief eval: each
stored brief and the newest work the student's own agent submitted for it. Runs on the Fly worker,
where studybuddy_server and the database are; writes gzipped JSON lines to a file for `fly sftp get`.

    python /tmp/export.py <sign-in email> /tmp/items.jsonl.gz
"""
import gzip
import json
import sys

from sqlalchemy import text

from studybuddy_server.db import app_engine, migrate_engine, student_scope

KINDS = ("notes", "homework", "mock_exam")
email, out = sys.argv[1], sys.argv[2]
with migrate_engine().connect() as c:
    sid = c.execute(text("SELECT id FROM students WHERE lower(email)=lower(:e) AND state<>'deleted'"),
                    {"e": email}).scalar()
if sid is None:
    sys.exit(f"no account has signed in as {email}")
rows = []
with student_scope(app_engine(), sid) as c:
    items = c.execute(text(
        "SELECT w.id, w.kind, w.status, w.created_at, w.title, co.code AS course, w.brief FROM work_items w "
        "LEFT JOIN courses co ON co.id = w.course_id "
        "WHERE w.student_id = :s AND w.kind = ANY(:k) ORDER BY w.created_at"), {"s": sid, "k": list(KINDS)}).mappings().all()
    for w in items:
        sub = c.execute(text(
            "SELECT version, kind, content, meta FROM submissions WHERE item_id = :i "
            "ORDER BY version DESC LIMIT 1"), {"i": w["id"]}).mappings().first()
        rows.append({"id": str(w["id"]), "kind": w["kind"], "status": w["status"],
                     "created_at": w["created_at"].isoformat(), "title": w["title"], "course": w["course"],
                     "brief": w["brief"], "agent_work": dict(sub) if sub else None})
with gzip.open(out, "wt") as f:
    f.write("\n".join(json.dumps(r, default=str) for r in rows))
for kind in KINDS:
    mine = [r for r in rows if r["kind"] == kind]
    print(f"{kind}: {len(mine)} items, {sum(r['agent_work'] is not None for r in mine)} with the agent's work")
print(f"-> {out}")
