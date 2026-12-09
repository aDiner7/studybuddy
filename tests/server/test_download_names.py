"""deepsec, 2026-11-21: a download's Content-Disposition was built by hand from a name the student or the agent
chose, so a name outside Latin-1 (Hebrew) made the response raise, and a quote broke the header. Every download
names its file through one helper: an ASCII filename= for old browsers and the exact name in RFC 5987 filename*."""
import re
from urllib.parse import quote

from tests.server.test_connector import _sid, _sign_in, client  # noqa: F401  (client is a fixture)
from tests.server.test_documents import _submission


def test_a_hebrew_or_quoted_filename_downloads_under_both_names(client, app_engine):
    _sign_in(client)
    sid = _sid(client, app_engine)
    for name in ("שיעורי-בית.txt", 'my "best" draft\\v2.txt'):
        sub = _submission(app_engine, sid, "source", "print(1)\n", {"filename": name})
        r = client.get(f"/work/{sub}.txt")
        assert r.status_code == 200 and r.content == b"print(1)\n", name
        cd = r.headers["content-disposition"]
        fallback = re.fullmatch(r'attachment; filename="([^"\\]*)"; filename\*=UTF-8\'\'(\S+)', cd)
        assert fallback, cd
        assert fallback.group(1).isascii() and fallback.group(1).endswith(".txt"), cd
        assert fallback.group(2) == quote(name, safe=""), cd
