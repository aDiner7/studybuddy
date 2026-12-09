"""Self-serve "my school isn't listed" (decision 2026-10-23): a student whose
Canvas is not in the `universities` table gives its address, StudyBuddy proves it is
a genuine Canvas instance, and — if it is — creates the school and binds them.

No student is ever stuck behind the supported-school list. The proof is done
server-side so a typo, a phishing page, or a random web server cannot become a
"school": a real Canvas answers `GET /api/v1/users/self` unauthenticated with a
401 that carries Canvas's own `WWW-Authenticate` realm or an `X-Canvas-Meta`
naming the `api_show` action (verified against canvas.vu.nl, canvas.harvard.edu
and umich.instructure.com; an unknown *.instructure.com and plain web servers
return 404).

The probe is SSRF-safe: the hostname is resolved here, every resolved address is
vetted public (the same rule careers_people._public uses for mail servers), and
the request connects to the vetted IP with the hostname only as SNI/Host, so DNS
rebinding cannot swap the address under us. Redirects are followed by hand (https
only, at most two), and every hop is re-vetted. Nothing authenticated is ever
sent: no cookies, no credentials.
"""
from __future__ import annotations

import ipaddress
import logging
import re
import socket
import ssl
import time
from urllib.parse import urljoin, urlsplit

log = logging.getLogger(__name__)

MAX_INPUT = 200                 # universities.canvas_origin and Snapshot.origin are capped here too
MAX_REDIRECTS = 2               # the initial request plus at most this many hops
CONNECT_SECONDS = 5.0           # one TCP/TLS connect
READ_SECONDS = 5.0              # one response's headers
MAX_BODY = 64 * 1024            # bytes read off a response before it is cut; only the status and headers matter
_CANVAS_REALM = 'realm="canvas-lms"'
_CANVAS_META = "n=api_show"

# IPv6 prefixes that smuggle an IPv4 address inside (mapped/compatible ::/8, NAT64, 6to4, Teredo). A private IPv4
# wrapped in one reads as global to ipaddress, so they are refused outright — mirrors careers_people._WRAPPED.
_WRAPPED = [ipaddress.ip_network(n) for n in ("::/8", "64:ff9b::/96", "64:ff9b:1::/48", "2002::/16", "2001::/32")]


class InvalidOrigin(ValueError):
    """The text the student typed is not a Canvas address StudyBuddy can even try."""


class NotCanvas(ValueError):
    """The address resolved and answered, but it is not a genuine Canvas instance (or we could not reach it)."""


class Blocked(NotCanvas):
    """A resolved address was private/loopback/etc., or DNS failed: never probed, so never a school."""


def normalize_origin(raw: str) -> str:
    """The https origin of what the student typed, or raise InvalidOrigin.

    Accepts a bare host (`canvas.vu.nl`) or a full URL
    (`https://school.instructure.com/courses/123`); returns `https://<host>`
    with the host lowercased and any path, query, fragment, port or userinfo
    dropped. Rejects non-http(s) schemes, a port other than 443, userinfo, IP
    literals, bare hostnames without a dot, and over-long or whitespace-bearing
    input."""
    raw = (raw or "").strip()
    if not raw or len(raw) > MAX_INPUT:
        raise InvalidOrigin("empty or too long")
    if any(c.isspace() for c in raw):
        raise InvalidOrigin("whitespace in address")
    if "\\" in raw:                       # a browser reads a backslash as a slash; a resolver must not guess
        raise InvalidOrigin("backslash in address")
    if "://" in raw:
        scheme, rest = raw.split("://", 1)
        if scheme.lower() not in ("http", "https"):
            raise InvalidOrigin("only http(s) addresses")
        candidate = "https://" + rest     # normalize to https; an http Canvas redirects there anyway
    else:
        # No `://`. A leading `token:` whose tail is not a port is a scheme (javascript:, mailto:, ftp:) and
        # never a Canvas address; `host:443` is a host and a port, left for urlsplit and the port rule below.
        authority = raw.split("/", 1)[0]
        if ":" in authority and not authority.split(":", 1)[1].isdigit():
            raise InvalidOrigin("only http(s) addresses")
        candidate = "https://" + raw
    try:
        u = urlsplit(candidate)
    except ValueError as exc:
        raise InvalidOrigin("unparseable address") from exc
    if u.username or u.password:
        raise InvalidOrigin("no username or password in the address")
    try:
        port = u.port
    except ValueError as exc:
        raise InvalidOrigin("bad port") from exc
    if port is not None and port != 443:
        raise InvalidOrigin("only the standard https port")
    host = (u.hostname or "").lower()
    if not host:
        raise InvalidOrigin("no host")
    try:                                  # an IDN host must encode; reject what will not
        host = host.encode("idna").decode("ascii").rstrip(".").lower()
    except (UnicodeError, ValueError) as exc:
        raise InvalidOrigin("not a hostname") from exc
    if not host or "." not in host:
        raise InvalidOrigin("a bare hostname is not a school address")
    try:                                  # an IP literal is never a school; it is an SSRF target
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise InvalidOrigin("an IP address is not a school address")
    return "https://" + host


def _public(address: str) -> bool:
    """Whether an address is a public one a probe may connect to (careers_people._public): never private,
    loopback, link-local, multicast, reserved, CGNAT, unspecified, an IPv6 ULA, or an IPv4 wrapped in IPv6."""
    ip = ipaddress.ip_address(address)
    return (ip.is_global and not ip.is_multicast and not ip.is_reserved
            and not (ip.version == 6 and any(ip in n for n in _WRAPPED)))


def _resolve(host: str) -> list[str]:
    """Every address the host resolves to, A and AAAA. Its own seam so tests pin DNS without a network."""
    try:
        return sorted({info[4][0] for info in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)})
    except socket.gaierror as exc:
        raise Blocked(f"could not resolve {host}") from exc


def _vet(host: str) -> str:
    """Resolve the host and refuse unless every address is public; return the address to connect to."""
    addrs = _resolve(host)
    if not addrs:
        raise Blocked(f"could not resolve {host}")
    for a in addrs:
        try:
            ok = _public(a)
        except ValueError:
            ok = False
        if not ok:
            raise Blocked(f"{host} resolves to a non-public address")
    return addrs[0]


def _fetch(ip: str, host: str) -> tuple[int, dict[str, str]]:
    """GET https://{host}/api/v1/users/self, connected at the vetted `ip` but with the hostname as SNI/Host so a
    rebind cannot swap the address and the certificate is still checked against the hostname. No cookies, no
    credentials. Returns (status, lowercased headers); the body is read only to the cap and discarded.

    Raw ssl over a pinned socket on purpose: an HTTP client resolves the host itself, which would undo the
    vetting. Its own seam so tests need no network."""
    ctx = ssl.create_default_context()
    sock = socket.create_connection((ip, 443), timeout=CONNECT_SECONDS)
    try:
        sock.settimeout(CONNECT_SECONDS)                 # the TLS handshake's own budget
        with ctx.wrap_socket(sock, server_hostname=host) as tls:
            req = (
                "GET /api/v1/users/self HTTP/1.1\r\n"
                f"Host: {host}\r\n"
                "User-Agent: StudyBuddy-school-probe/1\r\n"
                "Accept: application/json\r\n"
                "Connection: close\r\n\r\n"
            )
            tls.sendall(req.encode("ascii"))
            # One overall deadline, not a per-recv timeout: a server dribbling one byte every few seconds must
            # not hold the worker past READ_SECONDS (a slow-loris that each recv's timeout alone would allow).
            deadline = time.monotonic() + READ_SECONDS
            buf = b""
            while b"\r\n\r\n" not in buf and len(buf) < MAX_BODY:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise NotCanvas("that address was too slow to answer")
                tls.settimeout(remaining)
                chunk = tls.recv(4096)
                if not chunk:
                    break
                buf += chunk
    finally:
        sock.close()
    head = buf.split(b"\r\n\r\n", 1)[0].decode("iso-8859-1", "replace")
    lines = head.split("\r\n")
    if not lines or len(lines[0].split(" ", 2)) < 2:
        raise NotCanvas("no HTTP status in the reply")
    try:
        status = int(lines[0].split(" ", 2)[1])
    except ValueError as exc:
        raise NotCanvas("no HTTP status in the reply") from exc
    headers: dict[str, str] = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()      # one copy is enough: Canvas sends each of these once
    return status, headers


def _is_canvas(headers: dict[str, str]) -> bool:
    return (_CANVAS_REALM in headers.get("www-authenticate", "").lower()
            or _CANVAS_META in headers.get("x-canvas-meta", ""))


def verify_canvas(origin: str, *, resolve=_vet, fetch=_fetch) -> str:
    """Prove `origin` is a genuine Canvas instance and return the origin it finally answered from (after any
    redirects). Raise NotCanvas/Blocked otherwise. `resolve` and `fetch` are seams the tests replace."""
    current = origin
    for _hop in range(MAX_REDIRECTS + 1):
        host = urlsplit(current).hostname or ""
        ip = resolve(host)
        try:
            status, headers = fetch(ip, host)
        except (OSError, ssl.SSLError) as exc:
            raise NotCanvas(f"could not reach {host}") from exc
        if status in (301, 302, 303, 307, 308):
            location = headers.get("location", "")
            if not location:
                raise NotCanvas("a redirect with no destination")
            try:                              # a redirect to an IP literal, a bad port or a non-https scheme is
                current = normalize_origin(_redirect_origin(current, location))   # not Canvas, never a 500
            except InvalidOrigin as exc:
                raise NotCanvas("a redirect to an address StudyBuddy cannot follow") from exc
            continue
        if status == 401 and _is_canvas(headers):
            return current
        raise NotCanvas("that address answered, but not the way Canvas does")
    raise NotCanvas("too many redirects")


def _redirect_origin(current: str, location: str) -> str:
    """The origin a Location points at, resolved against the current URL and required to be https. A scheme other
    than https (downgrade to http, or anything stranger) is refused before normalize_origin ever sees it."""
    try:                                  # a malformed Location (unbalanced brackets, a bad port) is not a crash
        target = urljoin(current, location)
        scheme = urlsplit(target).scheme.lower()
    except ValueError as exc:
        raise NotCanvas("a redirect StudyBuddy cannot parse") from exc
    if scheme and scheme != "https":
        raise NotCanvas("a redirect left https")
    return target


def slug_for(host: str) -> str:
    """A base slug from a host (`canvas.vu.nl` -> `canvas-vu-nl`); the caller makes it unique."""
    base = re.sub(r"[^a-z0-9]+", "-", host.lower()).strip("-")[:50].strip("-")
    return base or "school"


def clean_name(name: str | None, host: str) -> str:
    """The school's display name: the student's own, trimmed and capped, else the host itself."""
    name = " ".join((name or "").replace("\x00", "").split())[:120]
    return name or host
