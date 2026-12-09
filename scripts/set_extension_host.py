"""Point the StudyBuddy for Canvas extension at your own server.

    .venv/bin/python scripts/set_extension_host.py https://your.host

Chrome reads the server's address from the manifest, so it cannot come from a
setting at run time: this writes it into the four files that name it. The
origin must be https, or http on localhost for a local server.
"""
import ipaddress
import re
import sys
from pathlib import Path

EXT = Path(__file__).resolve().parent.parent / "extensions" / "canvas"
FILES = ("manifest.json", "background.js", "popup.js", "popup.html")
ORIGIN = re.compile(r"\A(https|http)://([A-Za-z0-9.-]+)(?::([0-9]{1,5}))?\Z", re.ASCII)
LABEL = re.compile(r"\A[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\Z")


def valid(origin: str) -> bool:
    """A bare origin: https with a real hostname, or http on localhost; a port, if any, from 1 to 65535."""
    m = ORIGIN.match(origin)
    if not m:
        return False
    scheme, host, port = m.groups()
    if scheme == "http" and host != "localhost":
        return False
    if port is not None and not 1 <= int(port) <= 65535:
        return False
    if host.rsplit(".", 1)[-1].isdigit():          # a browser reads a host ending in a number as IPv4
        try:
            ipaddress.IPv4Address(host)
        except ValueError:
            return False
        return True
    return len(host) <= 253 and all(LABEL.match(label) for label in host.split("."))


CONST = re.compile(r'const STUDYBUDDY = "([^"]+)";')


def current(folder: Path = EXT) -> str:
    """The origin the extension names now, read from background.js."""
    m = CONST.search((folder / "background.js").read_text(encoding="utf-8"))
    if not m:
        sys.exit("background.js has no `const STUDYBUDDY = \"...\";` line")
    return m.group(1)


def set_host(folder: Path, origin: str) -> None:
    if not valid(origin):
        sys.exit(f"not a bare origin like https://your.host: {origin!r}")
    old = current(folder)
    texts = {n: (folder / n).read_text(encoding="utf-8") for n in FILES}
    for name, text in texts.items():
        if old not in text:
            sys.exit(f"{name} does not name {old}; nothing was changed")
    for name, text in texts.items():
        (folder / name).write_text(text.replace(old, origin), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    set_host(EXT, sys.argv[1])
    print(f"extensions/canvas now talks to {sys.argv[1]}")
