"""The driver kit (harness spec 2026-11-04, item 3): StudyBuddy serves the versioned
driver spec itself — studybuddy_read what "driver", and careers_read what "driver"
on the Careers connector — and a call may declare the version it follows as
`driver_spec`. A write declaring a version StudyBuddy no longer takes writes from
is refused; report_run keeps the declared version in the run's record."""
import json
import uuid

import pytest
from sqlalchemy import text

from studybuddy_server import careers_mcp, driver, tools
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401


def test_the_spec_is_served_with_its_version_and_manifest():
    got = driver.served()
    assert got["driver_spec"] == driver.DRIVER_SPEC
    assert got["min_write_spec"] == driver.MIN_WRITE_SPEC
    for contract in ("## Contract A", "## Contract B", "## Contract D"):     # C, screen runs, went with the Mac app
        assert contract in got["text"]
    manifest = got["manifest"]
    # Every tool this server serves has a scope in the manifest, and a read-only
    # tool's scope is the read scope: a host preflights a contract with this.
    assert set(tools.REGISTRY) <= set(manifest["scopes"])
    # get_events is the one read-only tool whose scope is not "read": the
    # permissions map (scopes.py, PERMISSIONS.md) gates the feed under its
    # own "events" scope, and the manifest says so too. Every other
    # read-only tool is the read scope. (Integration fix, 2026-11-04: the
    # events patch put get_events in READ_ONLY after this test was written.)
    assert all(manifest["scopes"][name] == ("events" if name == "get_events" else "read")
               for name in tools.READ_ONLY)
    assert set(manifest["contracts"]) == {"A", "B", "D"}


def test_the_driver_read_runs_on_no_engine_and_is_in_whoamis_can():
    # No student's data is in the answer, so the read runs on no engine at all.
    sid = uuid.uuid4()
    got = tools.call(None, sid, "studybuddy_read", {"what": "driver", "args": {}})
    assert got == driver.served()
    assert "driver" in {c["what"] for c in tools.can()}, "whoami's `can` lists it, so an agent finds it"


def test_a_declaration_is_taken_off_before_the_tool_sees_the_arguments():
    # The door's model takes only `what` and `args`: the declaration rides
    # beside them and never reaches it.
    got = tools.call(None, uuid.uuid4(), "studybuddy_read",
                     {"what": "driver", "args": {}, "driver_spec": driver.DRIVER_SPEC})
    assert got["driver_spec"] == driver.DRIVER_SPEC


def test_a_stale_declaration_refuses_a_write_but_never_a_read():
    sid = uuid.uuid4()
    with pytest.raises(tools.ToolError, match="^stale_driver_spec:"):
        tools.call(None, sid, "submit_draft",
                   {"id": uuid.uuid4(), "kind": "doc", "content": "x", "driver_spec": 0})
    # The read that would fix it is let through on the same declaration.
    assert tools.call(None, sid, "studybuddy_read", {"what": "driver", "driver_spec": 0})
    with pytest.raises(tools.ToolError, match="driver_spec is a whole number"):
        tools.call(None, sid, "submit_draft", {"id": uuid.uuid4(), "driver_spec": "one"})
    with pytest.raises(tools.ToolError, match="driver_spec is a whole number"):
        tools.call(None, sid, "submit_draft", {"id": uuid.uuid4(), "driver_spec": True})


def test_the_careers_connector_serves_the_same_spec_and_refuses_the_same_way():
    sid = uuid.uuid4()
    assert careers_mcp._call(None, sid, "careers_read", {"what": "driver"}, None) == driver.served()
    with pytest.raises(careers_mcp.ToolError, match="^stale_driver_spec:"):
        careers_mcp._call(None, sid, "careers_mark",
                          {"lead_key": "k", "mark": "fit", "driver_spec": 0}, None)
    # A mounted school tool is left for tools.call, which gates it there (report_fill
    # passes _school's own checks untouched, so no engine is needed to see it).
    with pytest.raises(careers_mcp.ToolError, match="^stale_driver_spec:"):
        careers_mcp._call(None, sid, "report_fill",
                          {"lead": "k", "filled": [], "driver_spec": 0}, None)


def test_whoami_names_the_spec_version(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    assert tools.call(app_engine, sid, "whoami", {})["driver_spec"] == driver.DRIVER_SPEC


def test_report_run_keeps_the_declared_version(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    tools.call(app_engine, sid, "report_run", {"summary": "declared", "driver_spec": driver.DRIVER_SPEC})
    tools.call(app_engine, sid, "report_run", {"summary": "silent"})

    def changes(summary: str) -> dict:
        with student_scope(app_engine, sid) as c:
            row = c.execute(text("SELECT changes FROM runs WHERE student_id = :s "
                                 "AND changes->>'summary' = :m"), {"s": sid, "m": summary}).scalar_one()
        return json.loads(row) if isinstance(row, str) else row

    assert changes("declared")["driver_spec"] == driver.DRIVER_SPEC
    assert "driver_spec" not in changes("silent"), "a run that declared none keeps none"
