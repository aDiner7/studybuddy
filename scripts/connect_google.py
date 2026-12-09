"""Connect Google: sign in once for the calendar (token.json), then once more
as the school account for mail (token-school.json).

    python scripts/connect_google.py

The zip ships the shared StudyBuddy OAuth client as credentials.json, so a new
student never sees the Google Cloud console. Only when that file is missing
(a clone from GitHub, or a fork) does the script walk the console pages in
order, wait for Enter after each, and pick the downloaded client up from
~/Downloads (or $DOWNLOADS). Both sign-ins are Google's own page in your
browser. Run it again any time: steps already done are skipped.
See decisions/2026-09-05-one-shared-oauth-client-ships-in-the-zip.md.

Was scripts/connect_google.sh until 2026-09-07; Python so it runs on Windows.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from studybuddy.platform import IS_WINDOWS, venv_python  # noqa: E402
from set_canvas_token import env_value, inside_venv, set_env_line  # noqa: E402


def lock_down(path: Path) -> None:
    if not IS_WINDOWS and path.exists():
        path.chmod(stat.S_IRUSR | stat.S_IWUSR)


def step(title: str, instructions: str, url: str) -> None:
    print(f"\n== {title}\n{instructions}")
    if not webbrowser.open(url):
        print(f"   open: {url}")
    input("   Press Enter when that is done. ")


def obtain_client(creds: Path, downloads: Path, py: Path) -> int:
    print(f"No {creds}: you cloned the code instead of unzipping it, so you need your own OAuth client.")
    print("Sign in to Google in your browser as the account whose calendar StudyBuddy should write.")
    step("1 of 5: create a project",
         "   Name: StudyBuddy. Click Create, wait for it, and make sure StudyBuddy is the selected project at the top of the page.",
         "https://console.cloud.google.com/projectcreate")
    step("2 of 5: enable the Calendar API", "   Click Enable.",
         "https://console.cloud.google.com/apis/library/calendar-json.googleapis.com")
    step("3 of 5: enable the Gmail API",
         "   Click Enable. This is for reading school mail; without it the mail sign-in fails.",
         "https://console.cloud.google.com/apis/library/gmail.googleapis.com")
    step("4 of 5: consent screen and test users",
         "   If it asks you to configure: External, app name StudyBuddy, your email in both contact fields.\n"
         "   Then under Audience -> Test users, click Add users and add TWO addresses:\n"
         "   your own Gmail (for the calendar) and your @mail.yu.edu address (for school mail).\n"
         "   An address missing here makes Google refuse that sign-in later with access_denied.\n"
         "   Then open Branding, fill in Application home page and Application privacy policy\n"
         "   link (https://github.com/aDiner7/coast for both), add github.com under Authorised\n"
         "   domains, and Save. Back on Audience, click Publish app and Confirm. While the app\n"
         "   stays in Testing, every sign-in below silently stops working after seven days.",
         "https://console.cloud.google.com/auth/audience")
    step("5 of 5: create the OAuth client",
         "   Application type: Desktop app. Name: StudyBuddy. Click Create, then Download JSON.",
         "https://console.cloud.google.com/apis/credentials/oauthclient")

    print(f"\nLooking for the downloaded client_secret*.json in {downloads} ...")
    found: Path | None = None
    for _ in range(90):
        candidates = sorted(downloads.glob("client_secret*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        if candidates:
            found = candidates[0]
            break
        time.sleep(2)
    if found is None:
        print(f"Not found after three minutes. Save the JSON as {creds} and run this again.", file=sys.stderr)
        return 1
    try:
        is_desktop = "installed" in json.loads(found.read_text())
    except ValueError:
        is_desktop = False
    if not is_desktop:
        print(f"{found} is not a Desktop app client. Repeat step 5 with application type Desktop app.",
              file=sys.stderr)
        return 1
    shutil.move(str(found), str(creds))      # Downloads may be on another drive
    lock_down(creds)
    print(f"Saved {creds}.")
    return 0


def main() -> int:
    inside_venv()
    os.chdir(ROOT)
    creds = Path(env_value("GOOGLE_CREDENTIALS_PATH") or "./credentials.json")
    token = Path(env_value("GOOGLE_TOKEN_PATH") or "./token.json")
    school_token = Path(env_value("GOOGLE_SCHOOL_TOKEN_PATH") or "./token-school.json")
    downloads = Path(os.environ.get("DOWNLOADS", Path.home() / "Downloads"))
    py = venv_python(ROOT)

    if creds.exists():
        print(f"Using the shared StudyBuddy client ({creds}). No Google Cloud console needed.")
    else:
        rc = obtain_client(creds, downloads, py)
        if rc:
            return rc

    print("\nOpening Google sign-in for the CALENDAR. Pick your own Gmail.\n"
          "Google will say it has not verified this app: click Advanced, then 'Go to StudyBuddy (unsafe)'.\n"
          "That screen is Google's default for any small app. The grant is stored on this computer.\n"
          "Click through it only for this script, from Ari's zip; never for a StudyBuddy prompt you did not start.")
    from studybuddy.calendar_sync import google_service
    svc = google_service(str(creds), str(token))
    svc.events().list(calendarId="primary", maxResults=1).execute()
    print(f"\nGoogle Calendar is connected. The grant is saved in {token}.")
    lock_down(token)

    # School mail: a second grant on a second account, kept in its own token so
    # the mail grant can never touch the calendar and vice versa.
    if school_token.exists():
        print(f"School mail is already connected ({school_token}).")
        return 0
    if not env_value("SCHOOL_EMAIL"):
        email = "".join(input("\nYour school email address (…@mail.yu.edu): ").split())
        if not email:
            print("No address entered. Run this again to connect school mail.", file=sys.stderr)
            return 1
        set_env_line("SCHOOL_EMAIL", email)
    print("\nOpening Google sign-in for SCHOOL MAIL. This time pick your @mail.yu.edu account.\n"
          "If the university blocks it (admin_policy_enforced), school mail is simply unavailable; "
          "everything else still works.")
    subprocess.run([str(py), str(ROOT / "scripts" / "school_mail_auth.py")], cwd=ROOT,
                   env={**os.environ, "PYTHONPATH": "src", "PYTHONUTF8": "1"}, check=True)
    lock_down(school_token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
