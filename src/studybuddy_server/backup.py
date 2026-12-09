"""Encrypted backups (PRD §9): a pg_dump in custom format, encrypted with
AES-256-GCM under STUDYBUDDY_BACKUP_KEY (its own key, not the token key), put
in an R2 bucket, kept for KEEP_DAYS. Restore rehearsal is the test that
dumps a database, encrypts, decrypts and restores it into a fresh one.

    python -m studybuddy_server.backup            # dump, encrypt, upload, prune
    python -m studybuddy_server.backup restore <object key> <target database url>

R2 speaks S3: STUDYBUDDY_R2_ENDPOINT, STUDYBUDDY_R2_BUCKET, STUDYBUDDY_R2_ACCESS_KEY,
STUDYBUDDY_R2_SECRET_KEY.
"""
from __future__ import annotations

import base64
import logging
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

log = logging.getLogger(__name__)
KEEP_DAYS = 30
PREFIX = "studybuddy-db/"
MAGIC = b"COASTBK1"


class BackupError(RuntimeError):
    pass


def backup_key(raw: str | None = None) -> bytes:
    raw = raw if raw is not None else os.environ.get("STUDYBUDDY_BACKUP_KEY", "")
    try:
        key = base64.b64decode(raw, validate=True)
    except ValueError as exc:
        raise BackupError("STUDYBUDDY_BACKUP_KEY is not base64") from exc
    if len(key) != 32:
        raise BackupError("STUDYBUDDY_BACKUP_KEY must be 32 bytes")
    return key


def encrypt(data: bytes, key: bytes) -> bytes:
    nonce = os.urandom(12)
    return MAGIC + nonce + AESGCM(key).encrypt(nonce, data, MAGIC)


def decrypt(blob: bytes, key: bytes) -> bytes:
    if blob[:8] != MAGIC:
        raise BackupError("not a StudyBuddy backup")
    try:
        return AESGCM(key).decrypt(blob[8:20], blob[20:], MAGIC)
    except InvalidTag as exc:
        raise BackupError("backup does not verify: wrong key or damaged file") from exc


def _pg(tool: str) -> str:
    for d in (os.environ.get("STUDYBUDDY_PG_BIN"), "/opt/homebrew/opt/postgresql@16/bin",
              "/usr/lib/postgresql/16/bin", "/usr/bin"):
        if d and (Path(d) / tool).exists():
            return str(Path(d) / tool)
    return tool


def _split_password(database_url: str) -> tuple[str, dict]:
    """The URL without its password, and the environment that carries it:
    a password on a command line is readable by every process (Codex pass B).
    libpq takes the password in the authority or as `?password=`; both are
    lifted out, percent-decoded, and a bracketed IPv6 host survives the
    rebuild (Codex pass C). A raw `?` or `#` inside the authority is refused:
    libpq would read it as part of the password, this parser as the start of
    the query, and the password would go to argv whole."""
    from urllib.parse import unquote, urlsplit, urlunsplit
    url = database_url.replace("postgresql+psycopg://", "postgresql://")
    authority = url.split("//", 1)[1].split("/", 1)[0] if "//" in url else ""
    if "@" in authority and re.search(r"[?#].*@", authority):
        raise BackupError("percent-encode the password in the database URL, or pass it as ?password=")
    if "#" in url:
        # libpq reads a '#' as part of the value; urlsplit as a fragment.
        raise BackupError("percent-encode '#' in the database URL")
    u = urlsplit(url)
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "LC_ALL")}
    # Names are percent-decoded the way libpq decodes them (Codex pass D:
    # `%70assword=` is `password=`); values with unquote, not parse_qsl,
    # because libpq keeps a '+' as '+'.
    pairs = [(unquote(k), sep, v) for k, sep, v in (pair.partition("=") for pair in u.query.split("&") if pair)]
    password = unquote(u.password) if u.password is not None else None
    for key, _, value in pairs:
        if key == "password":
            password = unquote(value)
    if password is not None:
        env["PGPASSWORD"] = password
        host = u.hostname or ""
        if ":" in host:
            host = f"[{host}]"
        netloc = (f"{u.username}@" if u.username is not None else "") + host + (f":{u.port}" if u.port else "")
        query = "&".join(f"{k}{sep}{v}" for k, sep, v in pairs if k != "password")
        url = urlunsplit((u.scheme, netloc, u.path, query, u.fragment))
    return url, env


def _scrubbed(stderr: str, env: dict) -> str:
    """The tail of a tool's stderr with the password blanked, when there is one."""
    tail = stderr.strip()[-500:]
    return tail.replace(env["PGPASSWORD"], "***") if env.get("PGPASSWORD") else tail


def dump(database_url: str) -> bytes:
    """pg_dump in custom format, as bytes, privileges included: a restore
    must bring the role boundary back with the rows."""
    url, env = _split_password(database_url)
    with tempfile.TemporaryDirectory(prefix="studybuddy-bk-") as tmp:
        out = Path(tmp) / "db.dump"
        # --enable-row-security: the tables force RLS on their owner, whose
        # own policy is "everything"; without the flag pg_dump refuses to COPY.
        proc = subprocess.run([_pg("pg_dump"), "--format=custom", "--no-owner",
                               "--enable-row-security", f"--file={out}", url],
                              capture_output=True, text=True, timeout=1800, env=env)
        if proc.returncode != 0:
            raise BackupError("pg_dump failed: " + _scrubbed(proc.stderr, env))
        return out.read_bytes()


# A role as a grant or a policy names it: bare, or quoted with "" for a quote.
_ROLE = r'(?:"(?:[^"]|"")+"|[A-Za-z_][A-Za-z0-9_$]*)'
_NAMED = re.compile(rf"\b(?:TO|FROM|FOR ROLE)\s+({_ROLE}(?:\s*,\s*{_ROLE})*)")
_NOT_A_ROLE = {"public", "current_user", "current_role", "session_user"}


def roles_named(src: Path) -> set[str]:
    """Every role the dump's grants, policies and default privileges name.
    Roles are the cluster's, not the database's, so a dump carries none of
    them: a new server has to be given each before the first policy."""
    proc = subprocess.run([_pg("pg_restore"), "--schema-only", "--no-owner", "--file=-", str(src)],
                          capture_output=True, text=True, timeout=600)
    if proc.returncode != 0:
        raise BackupError("pg_restore could not read the dump: " + proc.stderr.strip()[-500:])
    names: set[str] = set()
    for line in proc.stdout.splitlines():
        if line.startswith(("GRANT ", "REVOKE ", "CREATE POLICY ", "ALTER DEFAULT PRIVILEGES ")):
            for found in _NAMED.finditer(line):
                for name in re.findall(_ROLE, found.group(1)):
                    name = name[1:-1].replace('""', '"') if name.startswith('"') else name
                    if name.lower() not in _NOT_A_ROLE:
                        names.add(name)
    return names


def ensure_roles(url: str, env: dict, names: set[str]) -> list[str]:
    """Create, as roles that cannot log in, those of `names` the target
    cluster lacks; return them. A user who may not create one is told which
    and what to run, since pg_restore's own error names only the first."""
    if not names:
        return []
    psql = [_pg("psql"), "-X", "-At", "-v", "ON_ERROR_STOP=1", f"--dbname={url}"]
    have = subprocess.run(psql + ["-c", "SELECT rolname FROM pg_roles"], capture_output=True, text=True,
                          timeout=120, env=env)
    if have.returncode != 0:
        raise BackupError("could not list the target's roles: " + _scrubbed(have.stderr, env))
    missing = sorted(names - set(have.stdout.splitlines()))
    for i, name in enumerate(missing):
        quoted = '"' + name.replace('"', '""') + '"'
        made = subprocess.run(psql + ["-c", f"CREATE ROLE {quoted} NOLOGIN"], capture_output=True, text=True,
                              timeout=120, env=env)
        if made.returncode != 0:
            todo = "; ".join('CREATE ROLE "' + n.replace('"', '""') + '" NOLOGIN' for n in missing[i:])
            raise BackupError(f"the dump names role(s) the target lacks and this user may not create. "
                              f"As a superuser run: {todo}. ({_scrubbed(made.stderr, env)})")
    return missing


def restore(data: bytes, target_url: str) -> None:
    """pg_restore into an existing, empty database, privileges included. The
    roles the grants and policies name are made first where the target lacks
    them (2026-09-17: production's dump names studybuddy_app, studybuddy_billing and
    the owner user Fly created, studybuddy_school, and a drill on a fresh server
    died at the first policy). They come back unable to log in; the release
    command re-keys the two login roles from their passwords."""
    url, env = _split_password(target_url)
    with tempfile.TemporaryDirectory(prefix="studybuddy-rs-") as tmp:
        src = Path(tmp) / "db.dump"
        src.write_bytes(data)
        made = ensure_roles(url, env, roles_named(src))
        if made:
            log.info("created role(s) for the restore: %s", ", ".join(made))
        proc = subprocess.run([_pg("pg_restore"), "--no-owner", "--exit-on-error",
                               "--enable-row-security", f"--dbname={url}", str(src)],
                              capture_output=True, text=True, timeout=1800, env=env)
        if proc.returncode != 0:
            raise BackupError("pg_restore failed: " + _scrubbed(proc.stderr, env))


def r2_client():
    import boto3
    return boto3.client("s3", endpoint_url=os.environ["STUDYBUDDY_R2_ENDPOINT"],
                        aws_access_key_id=os.environ["STUDYBUDDY_R2_ACCESS_KEY"],
                        aws_secret_access_key=os.environ["STUDYBUDDY_R2_SECRET_KEY"], region_name="auto")


def object_key(now: datetime) -> str:
    return f"{PREFIX}{now:%Y-%m-%dT%H%M%SZ}.dump.enc"


def prune(client: Any, bucket: str, now: datetime, keep_days: int = KEEP_DAYS) -> list[str]:
    """Delete backups older than keep_days; return what went."""
    gone = []
    resp = client.list_objects_v2(Bucket=bucket, Prefix=PREFIX)
    for obj in resp.get("Contents") or []:
        stamp = obj["Key"][len(PREFIX):len(PREFIX) + 18]
        try:
            when = datetime.strptime(stamp, "%Y-%m-%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if now - when > timedelta(days=keep_days):
            client.delete_object(Bucket=bucket, Key=obj["Key"])
            gone.append(obj["Key"])
    return gone


def run(database_url: str, key: bytes, client: Any, bucket: str, now: datetime | None = None,
        dumper=dump, uploaded: Callable[[], Any] | None = None) -> str:
    """Dump, encrypt, upload, prune. `uploaded` runs the moment the dump is
    in R2, before the prune: the backup is done then, and a prune that fails
    is its own logged error, not a failed backup to be uploaded again
    (review 2026-09-30)."""
    now = now or datetime.now(timezone.utc)
    blob = encrypt(dumper(database_url), key)
    name = object_key(now)
    client.put_object(Bucket=bucket, Key=name, Body=blob, ContentType="application/octet-stream")
    if uploaded is not None:
        uploaded()
    try:
        gone = prune(client, bucket, now)
    except Exception:                                 # noqa: BLE001 - the backup itself is in
        log.exception("backup %s uploaded; pruning the old ones failed", name)
        gone = []
    log.info("backup %s (%d bytes), pruned %d", name, len(blob), len(gone))
    return name


def fetch_and_restore(client: Any, bucket: str, name: str, key: bytes, target_url: str) -> None:
    body = client.get_object(Bucket=bucket, Key=name)["Body"].read()
    restore(decrypt(body, key), target_url)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    key, bucket = backup_key(), os.environ["STUDYBUDDY_R2_BUCKET"]
    if argv[:1] == ["restore"]:
        _, name, target = argv
        fetch_and_restore(r2_client(), bucket, name, key, target)
        log.info("restored %s into %s", name, _split_password(target)[0])
        return 0
    from studybuddy_server.db import normalise
    run(normalise(os.environ["STUDYBUDDY_MIGRATION_DATABASE_URL"]), key, r2_client(), bucket)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
