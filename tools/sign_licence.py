#!/usr/bin/env python3
"""Issue licences with a raw 32-byte private key, stored with mode 0600.

Run keygen once and paste its public-key constant into src/studybuddy/licence.py.
Keep the private key on Ari's machine; never distribute it with StudyBuddy.
"""
from __future__ import annotations

import argparse
import base64
import os
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from studybuddy.licence import sign


def _iso_day(value: str) -> date:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise argparse.ArgumentTypeError("expiry must be YYYY-MM-DD")
    return date.fromisoformat(value)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", type=Path, default=Path("~/.config/studybuddy/licence_signing.key"))
    commands = parser.add_subparsers(dest="command", required=True)
    keygen_parser = commands.add_parser("keygen", help="Create a new raw 32-byte signing key")
    sign_parser = commands.add_parser("sign", help="Print a signed STUDYBUDDY_LICENCE line")
    for command_parser in (keygen_parser, sign_parser):
        command_parser.add_argument("--key", type=Path, default=argparse.SUPPRESS)
    sign_parser.add_argument("email")
    sign_parser.add_argument("canvas_id", help="the buyer's Canvas user ID, digits only; scripts/set_canvas_token.sh prints it")
    sign_parser.add_argument("expires", type=_iso_day, metavar="YYYY-MM-DD")
    args = parser.parse_args()
    key_path = args.key.expanduser()
    try:
        if args.command == "keygen":
            key_path.parent.mkdir(parents=True, exist_ok=True)
            private_key = Ed25519PrivateKey.generate()
            descriptor = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "wb") as key_file:
                key_file.write(private_key.private_bytes_raw())
            public_key = base64.urlsafe_b64encode(private_key.public_key().public_bytes_raw())
            public_key_b64 = public_key.decode().rstrip("=")
            print(public_key_b64)
            print(f'PUBLIC_KEY_B64: str = "{public_key_b64}"')
        else:
            private_key = Ed25519PrivateKey.from_private_bytes(key_path.read_bytes())
            print(f"STUDYBUDDY_LICENCE={sign(args.email, args.canvas_id, args.expires, private_key)}")
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
