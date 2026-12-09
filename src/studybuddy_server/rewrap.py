"""Rotate the token-encryption key (PRD §9): with
STUDYBUDDY_MASTER_KEYS=k2:<new>,k1:<old> set, every stored blob still wrapped
under an older key is re-wrapped under the current one. The data key and
the ciphertext are untouched, so nothing is decrypted. Runs as the owner
role: this is maintenance over every student, not a request in a scope.

    python -m studybuddy_server.rewrap
"""
from __future__ import annotations

import logging

from sqlalchemy import Engine, text

from studybuddy_server.crypto import CryptoError, MasterKeys, key_id, rewrap

log = logging.getLogger(__name__)
COLUMNS = ("canvas_token", "google_refresh")


def rewrap_all(engine: Engine, keys: MasterKeys) -> dict[str, int]:
    """Blobs re-wrapped, per column. Idempotent: a second run does nothing."""
    current = keys.current[0]
    done = {col: 0 for col in COLUMNS}
    done["unknown_key"] = 0
    with engine.begin() as c:
        rows = c.execute(text(
            "SELECT student_id, canvas_token, google_refresh FROM student_secrets")).all()
        for row in rows:
            for col in COLUMNS:
                blob = getattr(row, col)
                if blob is None or key_id(bytes(blob)) == current:
                    continue
                try:
                    fresh = rewrap(bytes(blob), keys)
                except CryptoError:
                    # A key that is no longer configured cannot be re-wrapped
                    # from; the blob is left, counted and logged, never dropped.
                    log.warning("%s for %s is under key %r, not in STUDYBUDDY_MASTER_KEYS",
                                col, row.student_id, key_id(bytes(blob)))
                    done["unknown_key"] += 1
                    continue
                # Compare-and-swap on the ciphertext: a token renewed or a grant
                # removed since the read is left alone, never overwritten.
                changed = c.execute(text(
                    f"UPDATE student_secrets SET {col} = :b WHERE student_id = :s AND {col} = :old"),
                    {"b": fresh, "s": row.student_id, "old": bytes(blob)}).rowcount
                done[col] += changed
    return done


def main() -> int:
    from studybuddy_server.db import migrate_engine

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    keys = MasterKeys.from_env()
    done = rewrap_all(migrate_engine(), keys)
    log.info("re-wrapped under %s: %s", keys.current[0], done)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
