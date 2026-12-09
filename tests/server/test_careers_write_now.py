"""Helpers for Careers tests (_key, _sort). The page's Write it now tests went with the page (decision 2026-11-22)."""
import json

from sqlalchemy import text

from studybuddy_server import agentpath, careers, tools
from studybuddy_server.db import student_scope
from tests.server.test_careers import _admin, _lead
from tests.server.test_careers_pack import FIT, POSTING, FakeModel, _items, _ready
from tests.server.test_connector import _tool


def _now(app_engine, sid, key) -> list:
    return tools.call(app_engine, sid, "studybuddy_write", {"what": "write_job", "args": {"key": key}})["items"]


def _sort(app_engine, sid) -> int:
    """The server's sort, as off the agent path; then the student is on it, as the page in Claude needs."""
    agentpath.switch(app_engine, sid, False)
    n = careers.score_new(app_engine, sid, FakeModel())
    agentpath.switch(app_engine, sid, True)
    return n


def _key(app_engine, sid, title) -> str:
    return next(r.lead_key for r in careers.leads(app_engine, sid)[1] if r.title == title)

