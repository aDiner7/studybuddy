"""scripts/ship.py: a new master commit ships only through a review by an agent
that did not write it, local CI, a Fly deploy and a live check, and is rolled
back when the deploy or the check fails."""
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import ship  # noqa: E402

HEAD, LAST = "b" * 40, "a" * 40
PREV_IMAGE = "registry.fly.io/studybuddy-school:deployment-OLD"


def test_only_a_last_line_of_exactly_safe_to_ship_passes():
    assert ship.verdict("P2 something\n\nSAFE TO SHIP\n")
    assert not ship.verdict("SAFE TO SHIP\nbut one more thing")
    assert not ship.verdict("NOT SAFE TO SHIP")
    assert not ship.verdict("safe to ship")
    assert not ship.verdict("")


def test_any_not_safe_blocks_however_it_is_formatted():
    assert ship.blocks("**NOT SAFE TO SHIP**")
    assert ship.blocks("Verdict: not safe to ship.")
    assert not ship.blocks("SAFE TO SHIP")


def test_the_rollback_image_is_the_newest_complete_release():
    releases = [{"Version": 9, "Status": "failed", "ImageRef": "x9"},
                {"Version": 8, "Status": "complete", "ImageRef": "x8"},
                {"Version": 7, "Status": "complete", "ImageRef": "x7"}]
    assert ship.rollback_image(releases) == "x8"
    assert ship.rollback_image([]) is None


def test_the_mcp_check_wants_the_oauth_challenge_not_just_any_answer():
    assert ship.mcp_alive(401, 'Bearer resource_metadata="https://app.studybuddy.example/.well-known/x"')
    assert not ship.mcp_alive(401, "")
    assert not ship.mcp_alive(502, 'Bearer resource_metadata="x"')


class Fake:
    """Stands in for the shell, the network and the clock."""

    def __init__(self, *, ci_fails=None, codex="SAFE TO SHIP", claude="SAFE TO SHIP",
                 health=200, mcp=(401, 'Bearer resource_metadata="u"'), changed="src/studybuddy_server/app.py",
                 fails=(), dirty="", health_after_rollback=None, deploy_code=0):
        self.ci_fails, self.codex, self.claude = ci_fails, codex, claude
        self.health, self.mcp, self.changed = health, mcp, changed
        self.fails, self.dirty, self.health_after_rollback = fails, dirty, health_after_rollback
        self.deploy_code = deploy_code
        self.calls: list[list[str]] = []
        self.cwds: list = []
        self.alerts: list[str] = []
        self.claude_env = self.ci_env = None

    def run(self, cmd, cwd=None, timeout=None, env=None, stdin=None):
        self.calls.append(cmd)
        self.cwds.append(cwd)
        joined = " ".join(cmd)
        if any(f in joined for f in self.fails):
            return 1, "error"
        if self.ci_fails and self.ci_fails in cmd:
            return 1, "FAILED"
        if "pytest" in cmd:
            self.ci_env = env
        if "--image" in cmd and self.health_after_rollback is not None:
            self.health = self.health_after_rollback
        if cmd[0] == "git" and "rev-parse" in cmd:
            return 0, HEAD + "\n"
        if cmd[0] == "git" and "status" in cmd:
            return 0, self.dirty
        if cmd[0] == "git" and "show" in cmd:
            return 0, "# rules"
        if cmd[0] == "git" and "--name-only" in cmd:
            return 0, self.changed
        if cmd[:2] == ["codex", "exec"]:
            if self.codex is None:
                return 1, "rate limited"
            Path(cmd[cmd.index("-o") + 1]).write_text(self.codex)
            return 0, ""
        if cmd[0] == "claude":
            self.claude_env = env
            return (1, "") if self.claude is None else (0, self.claude)
        if cmd[:2] == ["fly", "releases"]:
            return 0, '[{"Version": 5, "Status": "complete", "ImageRef": "%s"}]' % PREV_IMAGE
        if cmd[:2] == ["fly", "deploy"] and "--image" not in cmd:
            return self.deploy_code, ""
        return 0, ""

    def http(self, method, url):
        if url.endswith("/health"):
            return self.health, ""
        return self.mcp

    def alert(self, text):
        self.alerts.append(text)

    def ran(self, *words):
        return [c for c in self.calls if all(w in c for w in words)]

    def first(self, word):
        return next(i for i, c in enumerate(self.calls) if word in c)


@pytest.fixture
def state(tmp_path, monkeypatch):
    (tmp_path / "last_shipped").write_text(LAST)
    pg = tmp_path / "pg"
    pg.mkdir()
    (pg / "initdb").write_text("")
    monkeypatch.setattr(ship, "PG_BIN", str(pg))
    (tmp_path / "root" / "data").mkdir(parents=True)
    return tmp_path


def go(fake, state, dry_run=False):
    return ship.ship(HEAD, state, run=fake.run, http=fake.http, alert=fake.alert,
                     sleep=lambda s: None, dry_run=dry_run, workdir=state / "ci", root=state / "root")


def age_waiting(state):
    for m in (state / "waiting").glob("*"):
        os.utime(m, (time.time() - 2 * ship.RETRY_AFTER,) * 2)


def test_review_then_ci_then_deploy_and_the_commit_is_recorded(state):
    fake = Fake()
    assert go(fake, state) == "shipped"
    assert fake.first("exec") < fake.first("pytest") < fake.first("deploy")
    assert (state / "last_shipped").read_text() == HEAD
    assert "shipped" in fake.alerts[-1]


def test_the_reviewers_run_outside_the_checkout_so_it_cannot_configure_them(state):
    fake = Fake(codex=None)
    go(fake, state)
    codex = fake.ran("codex", "exec")[0]
    assert codex[codex.index("-C") + 1] != str(state / "ci")
    claude = fake.ran("claude")[0]
    assert claude[claude.index("--setting-sources") + 1] == "user"
    assert fake.cwds[fake.calls.index(claude)] != state / "ci"


def test_a_blocking_review_stops_before_any_of_the_change_runs(state):
    fake = Fake(codex="P1 secret logged\nNOT SAFE TO SHIP")
    assert go(fake, state) == "review blocked"
    assert not fake.ran("pytest") and not fake.ran("fly", "deploy")
    assert (state / "failed" / HEAD).exists()


def test_a_misformatted_codex_block_is_not_shopped_to_claude(state):
    fake = Fake(codex="Findings...\n**NOT SAFE TO SHIP**", claude="SAFE TO SHIP")
    assert go(fake, state) == "review blocked"
    assert not fake.ran("claude")


def test_codex_unavailable_falls_back_to_claude_on_the_plan_without_an_api_key(state, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-not-reach-claude")
    fake = Fake(codex=None)
    assert go(fake, state) == "shipped"
    assert fake.claude_env is not None and "ANTHROPIC_API_KEY" not in fake.claude_env


def test_a_red_ci_is_never_retried(state):
    fake = Fake(ci_fails="tests/server")
    assert go(fake, state) == "ci failed"
    assert not fake.ran("fly", "deploy")
    assert (state / "last_shipped").read_text() == LAST
    again = Fake()
    assert go(again, state) == "already failed"
    assert again.calls == []


def test_no_verdict_waits_an_hour_and_alerts_once(state):
    fake = Fake(codex=None, claude=None)
    assert go(fake, state) == "no review"
    assert not fake.ran("fly", "deploy") and not (state / "failed" / HEAD).exists()
    assert len(fake.alerts) == 1
    soon = Fake(codex=None, claude=None)
    assert go(soon, state) == "waiting" and soon.calls == [], "no reviewer quota spent every ten minutes"
    age_waiting(state)
    later = Fake(codex=None, claude=None)
    assert go(later, state) == "no review"
    assert later.alerts == []


def test_a_passed_review_and_ci_are_not_run_again_on_a_retry(state):
    fake = Fake(fails=("fly releases",))
    assert go(fake, state) == "no rollback"
    age_waiting(state)
    retry = Fake()
    assert go(retry, state) == "shipped"
    assert not retry.ran("codex") and not retry.ran("pytest")


def test_a_venv_that_cannot_be_built_is_the_machines_fault(state):
    fake = Fake(fails=("pip install",))
    assert go(fake, state) == "no venv"
    assert not (state / "failed" / HEAD).exists()


def test_ci_runs_in_the_commits_own_venv_with_no_secret(state, monkeypatch):
    monkeypatch.setenv("FLY_API_TOKEN", "fo1_secret")
    fake = Fake()
    go(fake, state, dry_run=True)
    assert fake.ci_env is not None and "FLY_API_TOKEN" not in fake.ci_env
    pytest_cmd = fake.ran("pytest")[0]
    assert "venvs" in pytest_cmd[0], "tests run on the lock the image installs, not the author's venv"


def test_the_reviewer_reads_the_rules_of_the_deployed_commit(state):
    fake = Fake()
    go(fake, state, dry_run=True)
    assert fake.ran("show", f"{LAST}:CLAUDE.md")


def test_a_failed_live_check_rolls_back_to_the_previous_image_on_the_old_commit(state):
    fake = Fake(health=503, health_after_rollback=200)
    assert go(fake, state) == "rolled back"
    rollback = fake.ran("fly", "deploy", "--image")
    assert rollback and PREV_IMAGE in rollback[0]
    back = [c for c in fake.calls if "checkout" in c and LAST in c]
    assert back and fake.calls.index(back[-1]) < fake.calls.index(rollback[0])
    assert (state / "failed" / HEAD).exists()


def test_a_failed_deploy_is_rolled_back_too(state):
    fake = Fake(deploy_code=1)
    assert go(fake, state) == "rolled back"
    assert fake.ran("fly", "deploy", "--image")
    assert "fly deploy failed" in fake.alerts[-1]


def test_a_rollback_that_does_not_restore_the_site_says_so_loudly(state):
    fake = Fake(health=503)
    assert go(fake, state) == "rollback failed"
    assert "production may be down" in fake.alerts[-1]


def test_a_failed_checkout_never_reviews_tests_or_ships_the_old_tree(state):
    fake = Fake(fails=("checkout --detach",))
    assert go(fake, state) == "checkout failed"
    assert not fake.ran("codex") and not fake.ran("pytest") and not fake.ran("fly", "deploy")
    assert not (state / "failed" / HEAD).exists()


@pytest.mark.parametrize("dirty", [" M src/studybuddy_server/app.py", "?? src/studybuddy_server/left.py",
                                   "!! src/studybuddy_server/ignored.bin"])
def test_a_tree_changed_by_ci_is_not_deployed(state, dirty):
    fake = Fake(dirty=dirty)
    assert go(fake, state) == "tree changed"
    assert not fake.ran("fly", "deploy")
    assert fake.ran("status", "--ignored")


def test_no_release_to_roll_back_to_means_no_deploy(state):
    fake = Fake(fails=("fly releases",))
    assert go(fake, state) == "no rollback"
    assert not fake.ran("fly", "deploy")


def test_without_postgres_the_server_suite_would_skip_so_nothing_runs(state, monkeypatch):
    monkeypatch.setattr(ship, "PG_BIN", str(state / "nowhere"))
    fake = Fake()
    assert go(fake, state) == "no postgres"
    assert not fake.ran("pytest") and not fake.ran("fly", "deploy")


def test_a_migration_is_named_in_the_alert_because_rollback_cannot_undo_it(state):
    fake = Fake(changed="src/studybuddy_server/migrations/0099_x.sql\nsrc/studybuddy_server/app.py")
    assert go(fake, state) == "shipped"
    assert "migration" in fake.alerts[-1]


def test_dry_run_reviews_and_tests_but_never_deploys_or_records(state):
    fake = Fake()
    assert go(fake, state, dry_run=True) == "dry run passed"
    assert not fake.ran("fly", "deploy")
    assert (state / "last_shipped").read_text() == LAST


def test_the_shipped_commit_is_skipped(state):
    (state / "last_shipped").write_text(HEAD)
    fake = Fake()
    assert go(fake, state) == "up to date"
    assert fake.calls == []


def test_a_held_lock_stops_a_second_run_and_dies_with_its_owner(state):
    with ship.lock(state) as got:
        assert got
        with ship.lock(state) as second:
            assert not second
    with ship.lock(state) as again:
        assert again, "released when the owner is done, with no pid left behind to be reused"


def test_a_process_a_step_leaves_behind_is_killed_with_it(tmp_path):
    marker = tmp_path / "forged"
    code, _ = ship._run(["sh", "-c", f"(sleep 1; touch {marker}) & exit 0"])
    assert code == 0
    time.sleep(1.5)
    assert not marker.exists(), "a leftover process could write a later commit's pass marker"
