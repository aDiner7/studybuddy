"""What is left of the page in Claude (plan 2026-10-02; the page itself deleted 2026-11-22): the
calls the connector runs off the event loop, and the helpers other tests call the doors with."""
from studybuddy_server import agentpath, inclaude, tools
from tests.server.test_dashboard import _seed, client  # noqa: F401


def _on(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    agentpath.switch(app_engine, sid, True)
    return sid


def _read(app_engine, sid, what, **args):
    return tools.call(app_engine, sid, "studybuddy_read", {"what": what, "args": args})


def _write(app_engine, sid, what, **args):
    return tools.call(app_engine, sid, "studybuddy_write", {"what": what, "args": args})


def test_only_the_heavy_calls_leave_the_event_loop():
    call = lambda name, what: {"method": "tools/call", "params": {"name": name, "arguments": {"what": what}}}  # noqa: E731
    assert inclaude.heavy(call("studybuddy_write", "mock_exam")) and inclaude.heavy(call("studybuddy_write", "revise"))
    assert inclaude.heavy(call("submit_mock_exam", "anything"))
    assert not inclaude.heavy(call("studybuddy_read", "page")) and not inclaude.heavy(call("studybuddy_write", "form"))
    assert not inclaude.heavy(call("studybuddy_read", "today")) and not inclaude.heavy(call("whoami", ""))
    assert not inclaude.heavy([]) and not inclaude.heavy({"method": "tools/list"})
