"""What is left of StudyBuddy's pages in the student's own Claude (plan 2026-10-02). The page itself, and
the connector's way of drawing StudyBuddy's routes for it, were deleted on 2026-11-22 (decision
2026-11-22-the-dashboard-code-is-deleted): there is no page in any chat. Kept: the header the
routes still refuse an approval from, the gate that sends a browser off the dashboard's pages, and
the doors the connector runs off the event loop."""
from __future__ import annotations

import hashlib
import hmac
from typing import Any

# A LaTeX mock paper is compiled as it is kept, seconds no other student should wait on (Codex pass 3), by
# its tool, its door or the door's name called flat.
HEAVY = {("studybuddy_write", "mock_exam"), ("studybuddy_write", "revise")}
# Tools heavy by their name alone, whatever arguments ride along (Codex pass 4: an extra `what` dodged the pair).
HEAVY_TOOLS = {"submit_mock_exam", "mock_exam", "revise"}
HEADER = "x-studybuddy-in-claude"         # was sent by the page drawn for Claude; nothing sends it now
# The site draws the dashboard for the page in Claude alone (decision 2026-10-03): a browser is sent on,
# the admin to /admin and a student to /open. Off only in the tests, which browse the dashboard
# as the page in Claude saw it (tests/server/conftest.py).
BROWSER_GATE = True


def proof(secret: str) -> str:
    """What the header carries: keyed by the server's secret, so a browser cannot send it (Ari,
    2026-10-03)."""
    return hmac.new(secret.encode(), b"studybuddy-in-claude", hashlib.sha256).hexdigest()


def from_claude(headers: Any, secret: str) -> bool:
    # Bytes: compare_digest raises on a str that is not ASCII, and the header is the sender's (Codex, 2026-10-03).
    return hmac.compare_digest(headers.get(HEADER, "").encode(), proof(secret).encode())


def heavy(message: Any) -> bool:
    """A call that holds the process for seconds: the connector runs it off the event loop, so one
    student's call does not stall everyone's (security review, 2026-10-02). Every other call runs as before."""
    if not isinstance(message, dict) or message.get("method") != "tools/call":
        return False
    params = message.get("params") or {}
    if not isinstance(params, dict):         # mcp.handle answers it with an error (Codex pass 1)
        return False
    args = params.get("arguments") or {}
    return params.get("name") in HEAVY_TOOLS or (
        params.get("name"), args.get("what") if isinstance(args, dict) else None) in HEAVY
