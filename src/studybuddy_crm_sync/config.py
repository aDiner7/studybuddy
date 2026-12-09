"""Configuration: env vars and an optional JSON file.

Two kinds of setting live here. Connection and run settings (where Twenty is,
where the API key file is, where the cursor lives) come from the environment.
The Twenty field *API names* and the two select values are mapped in
`FieldNames`/defaults and can be overridden either by a JSON config file
(``--config``) or by env vars, so a different Twenty workspace that named its
custom fields differently needs no code change.

No secret is stored in a field here. The API key is read from a file at run
time (`secrets.api_key`), and the database URL -- which carries the reader's
password -- is kept only as `studybuddy_database_url` and never logged; `redact`
scrubs it from any message that might.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_BASE_URL = "http://localhost:3000"
DEFAULT_API_KEY_FILE = "~/twenty/api-key.txt"
DEFAULT_STATE_PATH = "~/Library/Application Support/studybuddy-crm-sync/state.json"

# These default field API names match the task's Twenty mapping. Each is the
# key under which the value is sent in the Person payload (or, for the two
# composite fields, the top-level composite key).
_FIELD_DEFAULTS = {
    "name": "name",                 # composite: {firstName, lastName}
    "emails": "emails",             # composite: {primaryEmail}
    "contact_type": "contactType",  # select
    "school": "school",             # text
    "lead_source": "leadSource",    # select
    "signed_up": "signedUpToStudyBuddy",  # boolean
    "studybuddy_user_id": "studybuddyUserId",  # text, the dedupe key
    "social_handle": "socialHandle",  # text, may be null
}


@dataclass
class FieldNames:
    """Twenty Person field API names. Overridable per workspace."""
    name: str = "name"
    emails: str = "emails"
    contact_type: str = "contactType"
    school: str = "school"
    lead_source: str = "leadSource"
    signed_up: str = "signedUpToStudyBuddy"
    studybuddy_user_id: str = "studybuddyUserId"
    social_handle: str = "socialHandle"


@dataclass
class Config:
    studybuddy_database_url: str
    twenty_base_url: str = DEFAULT_BASE_URL
    api_key_file: Path = field(default_factory=lambda: Path(DEFAULT_API_KEY_FILE).expanduser())
    state_path: Path = field(default_factory=lambda: Path(DEFAULT_STATE_PATH).expanduser())
    contact_type_value: str = "STUDENT_USER"
    lead_source_value: str = "STUDYBUDDY_SIGNUP"
    fields: FieldNames = field(default_factory=FieldNames)

    def read_api_key(self) -> str:
        """The bearer token, read from disk at call time. Never cached on the
        object, so it is never carried into a log line or a repr."""
        try:
            key = self.api_key_file.read_text(encoding="utf-8").strip()
        except OSError as e:
            raise ConfigError(
                f"cannot read Twenty API key from {self.api_key_file} "
                "(set TWENTY_API_KEY_FILE): " + e.strerror
            ) from None
        if not key:
            raise ConfigError(f"Twenty API key file {self.api_key_file} is empty")
        return key


class ConfigError(Exception):
    pass


def _field_names(file_cfg: dict) -> FieldNames:
    """Field names from JSON `fields` then env `TWENTY_FIELD_<UPPER>`."""
    names = dict(_FIELD_DEFAULTS)
    for k in names:
        if isinstance(file_cfg.get("fields"), dict) and k in file_cfg["fields"]:
            names[k] = str(file_cfg["fields"][k])
        env = os.environ.get("TWENTY_FIELD_" + k.upper())
        if env:
            names[k] = env
    return FieldNames(**names)


def load(config_path: str | os.PathLike | None = None,
         *, state_override: str | None = None) -> Config:
    """Build a Config from env plus an optional JSON file.

    Precedence, lowest to highest: built-in defaults, the JSON file, the
    environment, then an explicit ``--state`` override. The JSON file may hold
    `twenty_base_url`, `state_path`, `contact_type_value`, `lead_source_value`
    and a `fields` map; it must never hold a secret.
    """
    file_cfg: dict = {}
    if config_path:
        try:
            file_cfg = json.loads(Path(config_path).expanduser().read_text(encoding="utf-8"))
        except OSError as e:
            raise ConfigError(f"cannot read config file {config_path}: {e.strerror}") from None
        except json.JSONDecodeError as e:
            raise ConfigError(f"config file {config_path} is not valid JSON: {e}") from None
        if not isinstance(file_cfg, dict):
            raise ConfigError(f"config file {config_path} must be a JSON object")

    db_url = os.environ.get("STUDYBUDDY_CRM_DATABASE_URL", "").strip()
    if not db_url:
        raise ConfigError("STUDYBUDDY_CRM_DATABASE_URL is not set (the read-only StudyBuddy connection)")

    base_url = os.environ.get("TWENTY_BASE_URL") or file_cfg.get("twenty_base_url") or DEFAULT_BASE_URL
    api_key_file = os.environ.get("TWENTY_API_KEY_FILE") or file_cfg.get("api_key_file") or DEFAULT_API_KEY_FILE
    state = state_override or os.environ.get("STUDYBUDDY_CRM_STATE_PATH") or file_cfg.get("state_path") or DEFAULT_STATE_PATH

    return Config(
        studybuddy_database_url=db_url,
        twenty_base_url=base_url.rstrip("/"),
        api_key_file=Path(api_key_file).expanduser(),
        state_path=Path(state).expanduser(),
        contact_type_value=str(os.environ.get("TWENTY_CONTACT_TYPE")
                               or file_cfg.get("contact_type_value") or "STUDENT_USER"),
        lead_source_value=str(os.environ.get("TWENTY_LEAD_SOURCE")
                              or file_cfg.get("lead_source_value") or "STUDYBUDDY_SIGNUP"),
        fields=_field_names(file_cfg),
    )


# A database URL (postgres://user:pw@host/db) and a bearer token are the two
# secrets this tool holds. `redact` scrubs both shapes from any string before
# it is printed or raised, so a connection error or a stack trace cannot leak
# them.
_URL_PW = re.compile(r"(postgres(?:ql)?(?:\+\w+)?://[^:/@\s]+:)[^@\s]+@")
_BEARER = re.compile(r"(?i)(bearer\s+)\S+")


def redact(text: object) -> str:
    s = str(text)
    s = _URL_PW.sub(r"\1***@", s)
    s = _BEARER.sub(r"\1***", s)
    return s
