"""SQLite schema. Single-user, single file. See CLAUDE.md decision #3."""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS course (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    course_code     TEXT,
    term            TEXT,
    target_grade    TEXT,
    synced_at       TEXT
);

CREATE TABLE IF NOT EXISTS assignment_group (
    id            TEXT PRIMARY KEY,
    course_id     TEXT NOT NULL REFERENCES course(id),
    name          TEXT,
    group_weight  REAL,
    drop_lowest   INTEGER DEFAULT 0,
    drop_highest  INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS assessment (
    id              TEXT PRIMARY KEY,
    course_id       TEXT NOT NULL REFERENCES course(id),
    group_id        TEXT REFERENCES assignment_group(id),
    title           TEXT,
    kind            TEXT,          -- homework|quiz|midterm|final|project
    due_at          TEXT,
    points_possible REAL,
    submitted       INTEGER DEFAULT 0,
    score           REAL,
    updated_at      TEXT,          -- for deadline-change diffing
    source          TEXT           -- canvas|syllabus
);

CREATE TABLE IF NOT EXISTS artifact (
    id           TEXT PRIMARY KEY,   -- canvas file id
    course_id    TEXT REFERENCES course(id),
    kind         TEXT,               -- syllabus|slides|recording|reading
    filename     TEXT,
    content_hash TEXT,               -- extraction cache key with id
    fetched_at   TEXT
);

CREATE TABLE IF NOT EXISTS extraction (
    artifact_id  TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    kind         TEXT NOT NULL,
    payload      TEXT NOT NULL,      -- JSON
    created_at   TEXT,
    PRIMARY KEY (artifact_id, content_hash, kind)
);

CREATE TABLE IF NOT EXISTS time_log (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    assessment_id TEXT REFERENCES assessment(id),
    minutes       REAL NOT NULL,
    logged_at     TEXT
);

CREATE INDEX IF NOT EXISTS idx_assessment_due ON assessment(due_at);
CREATE INDEX IF NOT EXISTS idx_assessment_course ON assessment(course_id);
"""


def connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn
