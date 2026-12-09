"""Environment and settings. Fail loudly at import time on missing secrets."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from studybuddy import licence

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parents[2]


class ConfigError(RuntimeError):
    """Raised when required configuration is absent or malformed."""


def _require(key: str) -> str:
    value = os.getenv(key, "").strip()
    if not value:
        raise ConfigError(
            f"{key} is not set. Copy .env.example to .env and fill it in."
        )
    return value


_CANVAS_ORIGIN = re.compile(r"https://(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+instructure\.com")


def canvas_base_url(raw: str) -> str:
    """The Canvas origin, or ConfigError.

    The licence binds a Canvas user ID, so the answer to /users/self has to
    come from Canvas itself, not from a host a copied .env names. Only an
    https origin on instructure.com passes, and it is matched as a whole
    string rather than parsed: urlsplit and requests disagree on strings
    like `https://evil.net\\@yu.instructure.com`, and a whole-string match
    leaves nothing for two parsers to disagree about. No port, path, query
    or userinfo.
    """
    base = raw.strip().rstrip("/").lower()
    if not _CANVAS_ORIGIN.fullmatch(base):
        raise ConfigError(
            "CANVAS_BASE_URL must be your school's Canvas on instructure.com, "
            f"such as https://yu.instructure.com; got {raw!r}"
        )
    return base


@dataclass(frozen=True)
class Settings:
    canvas_base_url: str
    canvas_token: str
    db_path: Path
    default_target_grade: str
    canvas_term_id: str | None
    licence_canvas_id: str = ""

    @classmethod
    def load(cls) -> "Settings":
        line = os.getenv("STUDYBUDDY_LICENCE", "").strip()
        if not line:
            raise ConfigError(
                "STUDYBUDDY_LICENCE is not set. Paste the whole STUDYBUDDY_LICENCE=... line "
                f"from your purchase into .env. No licence yet? Buy at {licence.PURCHASE_URL}"
            )
        try:
            bound = licence.verify(line, public_key_b64=licence.PUBLIC_KEY_B64)
        except licence.LicenceError as error:
            raise ConfigError(str(error)) from error
        base = canvas_base_url(_require("CANVAS_BASE_URL"))
        db = Path(os.getenv("DB_PATH", REPO_ROOT / "data" / "canvas.db"))
        db.parent.mkdir(parents=True, exist_ok=True)
        return cls(
            canvas_base_url=base,
            canvas_token=_require("CANVAS_TOKEN"),
            db_path=db,
            default_target_grade=os.getenv("DEFAULT_TARGET_GRADE", "A-"),
            canvas_term_id=os.getenv("CANVAS_TERM_ID", "").strip() or None,
            licence_canvas_id=bound.canvas_id,
        )
