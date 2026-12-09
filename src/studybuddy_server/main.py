"""The ASGI entry point: settings from the environment, Google for real."""
from __future__ import annotations

import logging

from studybuddy_server import auth, documents, monitoring
from studybuddy_server.app import Deps, create_app
from studybuddy_server.db import app_engine, billing_engine
from studybuddy_server.settings import ServerSettings

monitoring.init_sentry()

# Without a handler the web process drops every INFO line, the request
# timings included. Only our own loggers go to INFO; libraries stay at WARNING.
logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("studybuddy_server").setLevel(logging.INFO)

_settings = ServerSettings.from_env()


def _scorer():
    """The client Careers sorts leads with as they arrive (decision 2026-10-01).
    Short of patience: a slow answer leaves the lead for the night."""
    import os
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    import anthropic
    return anthropic.Anthropic(timeout=20.0, max_retries=1)


_engine = app_engine(_settings.database_url)

app = create_app(Deps(
    settings=_settings,
    engine=_engine,
    billing=billing_engine(),
    verify=auth.google_verifier(_settings.google_client_id, _settings.google_client_secret),
    draw=documents.draw_later,
    scorer=_scorer(),
))

