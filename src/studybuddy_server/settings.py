"""Server settings from the environment. Missing secrets fail at start."""
from __future__ import annotations

import os
from dataclasses import dataclass

from studybuddy_server.crypto import MasterKeys


class SettingsError(RuntimeError):
    pass


def _require(key: str) -> str:
    value = os.environ.get(key, "").strip()
    if not value:
        raise SettingsError(f"{key} is not set")
    return value


def admin_emails() -> tuple[str, ...]:
    """STUDYBUDDY_ADMIN_EMAILS, lowercased: the admins the site's door and the connector's dark tools both read."""
    return tuple(e.strip().lower() for e in os.environ.get("STUDYBUDDY_ADMIN_EMAILS", "").split(",") if e.strip())


@dataclass(frozen=True)
class ServerSettings:
    database_url: str
    base_url: str                     # https://app.studybuddy..., no trailing slash
    google_client_id: str
    google_client_secret: str
    master_keys: MasterKeys
    csrf_secret: str
    secure_cookies: bool = True
    stripe_webhook_secret: str = ""
    payment_link: str = ""                 # the $4.99 a month Payment Link URL, for the subscribers Stripe still bills
    paywall: bool = False                  # STUDYBUDDY_PAYWALL=on brings the Subscribe buttons back (decision 2026-11-16)
    referrals: bool = False                # STUDYBUDDY_REFERRALS=on brings back the 7-day week and three friends; off,
                                           # StudyBuddy is totally free (decision 2026-11-21)
    payment_link_id: str = ""              # its Stripe id (plink_...); a session on any other link buys nothing
    billing_portal: str = ""               # Stripe's customer portal login link: where a student cancels
    stripe_api_key: str = ""               # a restricted key for stripe_api.py's three requests; unset, StudyBuddy
                                           # only listens to Stripe
    admin_emails: tuple[str, ...] = ()        # who may see the payout ledger
    support_email: str = ""                   # on the privacy policy and terms
    posthog_key: str = ""                     # the project key (public by design); unset, no session replay
    posthog_host: str = "https://us.i.posthog.com"
    plane_api_key: str = ""                   # unset, the feedback form files nothing in Plane
    plane_workspace: str = ""                 # the workspace slug in Plane's URLs
    plane_project_id: str = ""                # the STUDYBUDDY project, whose Intake gets the copy
    instagram: str = ""                       # StudyBuddy's own handle, the one students follow (the follow gate)
    health_token: str = ""                    # the health loop's bearer for /admin/health.json; unset, the route is 404
    reviewer_password: str = ""               # auth.reviewer_hash of the directory reviewer's password; unset, no /reviewer

    @classmethod
    def from_env(cls) -> "ServerSettings":
        base = _require("STUDYBUDDY_BASE_URL").rstrip("/")
        return cls(
            database_url=_require("STUDYBUDDY_DATABASE_URL"),
            base_url=base,
            google_client_id=_require("STUDYBUDDY_GOOGLE_CLIENT_ID"),
            google_client_secret=_require("STUDYBUDDY_GOOGLE_CLIENT_SECRET"),
            master_keys=MasterKeys.from_env(),
            csrf_secret=_require("STUDYBUDDY_CSRF_SECRET"),
            stripe_webhook_secret=os.environ.get("STUDYBUDDY_STRIPE_WEBHOOK_SECRET", ""),
            payment_link=os.environ.get("STUDYBUDDY_PAYMENT_LINK", ""),
            payment_link_id=os.environ.get("STUDYBUDDY_PAYMENT_LINK_ID", ""),
            paywall=os.environ.get("STUDYBUDDY_PAYWALL", "").strip().lower() == "on",
            referrals=os.environ.get("STUDYBUDDY_REFERRALS", "").strip().lower() == "on",
            billing_portal=os.environ.get("STUDYBUDDY_BILLING_PORTAL", ""),
            stripe_api_key=os.environ.get("STUDYBUDDY_STRIPE_API_KEY", "").strip(),
            admin_emails=admin_emails(),
            support_email=os.environ.get("STUDYBUDDY_SUPPORT_EMAIL", ""),
            posthog_key=os.environ.get("STUDYBUDDY_POSTHOG_KEY", "").strip(),
            posthog_host=os.environ.get("STUDYBUDDY_POSTHOG_HOST", "").strip().rstrip("/") or "https://us.i.posthog.com",
            plane_api_key=os.environ.get("STUDYBUDDY_PLANE_API_KEY", "").strip(),
            plane_workspace=os.environ.get("STUDYBUDDY_PLANE_WORKSPACE", "").strip(),
            plane_project_id=os.environ.get("STUDYBUDDY_PLANE_PROJECT_ID", "").strip(),
            instagram=os.environ.get("STUDYBUDDY_INSTAGRAM", "").strip().lstrip("@").lower(),
            health_token=os.environ.get("STUDYBUDDY_HEALTH_TOKEN", "").strip(),
            reviewer_password=os.environ.get("STUDYBUDDY_REVIEWER_PASSWORD_HASH", "").strip(),
            secure_cookies=base.startswith("https://"),
        )
