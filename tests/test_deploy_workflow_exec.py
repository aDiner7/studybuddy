"""Executable tests for the deploy workflow's gate shell.

The sibling test_deploy_workflow.py string-matches the YAML; this extracts each
step's `run:` block straight from deploy.yml and actually runs it under bash
with stubbed git/gh/flyctl/curl/jq on PATH, so a gate that reads right but
behaves wrong is caught. No YAML library (none is in the server lock): the
block scalars are pulled by hand, exactly as the string-match test reads the
file as text.

Covered: a stale review, a post-review code change, red CI, a deploy that fails
into a successful rollback, a rollback that itself fails, and the Fly Machines
pairing check that guards the saved rollback config.
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "deploy.yml"
TEXT = WORKFLOW.read_text()

bash_missing = shutil.which("bash") is None
jq_missing = shutil.which("jq") is None


# --- pull a step's `run:` block out of the YAML without a YAML parser --------
def extract_run(step_name: str) -> str:
    lines = TEXT.splitlines()
    start = None
    for idx, ln in enumerate(lines):
        if ln.strip() == f"- name: {step_name}":
            start = idx
            break
    assert start is not None, f"step not found: {step_name}"
    run_indent = None
    j = start + 1
    while j < len(lines):
        st = lines[j].strip()
        assert not st.startswith(("- name:", "- uses:")), f"no run: for {step_name}"
        if st.startswith("run: |") or st.startswith("run: >"):
            run_indent = len(lines[j]) - len(lines[j].lstrip(" "))
            break
        j += 1
    assert run_indent is not None, f"no run: for {step_name}"
    body = []
    k = j + 1
    while k < len(lines):
        s = lines[k]
        if s.strip() == "":
            body.append("")
        else:
            indent = len(s) - len(s.lstrip(" "))
            if indent <= run_indent:
                break
            body.append(s)
        k += 1
    nonblank = [b for b in body if b.strip()]
    minind = min(len(b) - len(b.lstrip(" ")) for b in nonblank)
    return "\n".join(b[minind:] if b.strip() else "" for b in body)


REVIEW_STEP = "Require a recorded SAFE TO SHIP review"
CI_STEP = "Require green CI on this commit"
RECORD_STEP = "Record the current image for rollback"
DEPLOY_STEP = "Deploy, verify, and roll back on failure"


def run_script(script: str, env: dict, stub_dir: Path | None = None, cwd=None):
    e = {**os.environ, **env}
    if stub_dir is not None:
        e["PATH"] = str(stub_dir) + os.pathsep + e["PATH"]
    return subprocess.run(
        ["bash", "-c", script], env=e, cwd=cwd, capture_output=True, text=True
    )


def write_stub(bindir: Path, name: str, body: str):
    p = bindir / name
    p.write_text("#!/usr/bin/env bash\n" + body)
    p.chmod(0o755)


def noop_sleep(bindir: Path):
    write_stub(bindir, "sleep", 'exit 0\n')


# --- a real git repo shaped like a merge-train landing -----------------------
GIT_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
}


def git(repo: Path, *args, check=True):
    return subprocess.run(["git", *args], cwd=repo, check=check, capture_output=True,
                          text=True, env={**os.environ, **GIT_ENV})


def write(repo: Path, rel: str, text: str):
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


REVIEW_BODY = "Whole-train review.\n\nSHA: {sha}\n\nVERDICT: PASS\n\nSAFE TO SHIP\n"


def build_repo(tmp_path: Path, *, kind: str) -> Path:
    """A master with a merge commit at HEAD (HEAD^1 master, HEAD^2 train head).

    kind:
      clean           - review names the reviewed commit; only results/ differs
                        from the train head. The gate must pass.
      post_review     - code changed after the reviewed commit, so a non-results
                        path differs from the train head. The gate must refuse.
      stale           - the review file was already in master, not introduced
                        by this merge. The gate must refuse at the stale check.
      merge_conflict  - the train and master both touch a file and the merge
                        resolves it to a blob in neither parent. The review
                        covers the train head, but the deployed merge commit
                        carries that unreviewed resolution; the gate must refuse.
      master_side     - as merge_conflict, but the merge takes master's blob
                        verbatim, silently dropping a reviewed train change.
                        The gate must refuse.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "master")
    write(repo, "README", "base\n")
    if kind in ("merge_conflict", "master_side"):
        write(repo, "src/shared.py", "base\n")
    if kind == "stale":
        # Review file lives in master already, so the merge introduces nothing.
        write(repo, "results/TRAIN14-REVIEW.md", REVIEW_BODY.format(sha="0" * 40))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")

    if kind in ("merge_conflict", "master_side"):
        # Master moves the shared file on its own line of history.
        write(repo, "src/shared.py", "master side\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "master edits shared")

    git(repo, "checkout", "-q", "-b", "train", "master" if kind not in ("merge_conflict", "master_side") else "HEAD~1")
    if kind in ("merge_conflict", "master_side"):
        write(repo, "src/shared.py", "train side\n")
    write(repo, "src/app.py", "print('v1')\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "train code")
    reviewed = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo,
                              capture_output=True, text=True).stdout.strip()

    if kind in ("clean", "merge_conflict", "master_side"):
        write(repo, "results/TRAIN14-REVIEW.md", REVIEW_BODY.format(sha=reviewed))
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "record review")
    elif kind == "post_review":
        # Review names the earlier commit, but the train head also carries a
        # code change made after the review.
        write(repo, "results/TRAIN14-REVIEW.md", REVIEW_BODY.format(sha=reviewed))
        write(repo, "src/extra.py", "print('snuck in')\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "record review + extra code")
    elif kind == "rename_into_results":
        # Review names the earlier commit, then the reviewed source is moved
        # under results/: a rename would show only the excluded destination.
        write(repo, "results/TRAIN14-REVIEW.md", REVIEW_BODY.format(sha=reviewed))
        git(repo, "mv", "src/app.py", "results/app.py")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "record review + move code")
    elif kind == "stale":
        # No fresh review on the train; the one in master is the only one.
        pass

    git(repo, "checkout", "-q", "master")
    if kind in ("merge_conflict", "master_side"):
        # The merge conflicts on src/shared.py; resolve it to a third blob that
        # is in neither parent — an unreviewed merge resolution. (check=False:
        # the conflict is expected and makes merge exit non-zero.)
        git(repo, "merge", "--no-ff", "-m", "Merge train", "train", check=False)
        write(repo, "src/shared.py", "master side\n" if kind == "master_side" else "resolved differently\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "--no-edit")
    else:
        git(repo, "merge", "-q", "--no-ff", "-m", "Merge train", "train")
    return repo


# ---------------------------------------------------------------------------
# Review gate (BLOCKER 1)
# ---------------------------------------------------------------------------
@pytest.mark.skipif(bash_missing, reason="bash required")
def test_review_gate_accepts_a_covering_review(tmp_path):
    repo = build_repo(tmp_path, kind="clean")
    r = run_script(extract_run(REVIEW_STEP), env={}, cwd=repo)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "SAFE TO SHIP" in r.stdout


@pytest.mark.skipif(bash_missing, reason="bash required")
def test_review_gate_refuses_a_stale_review(tmp_path):
    repo = build_repo(tmp_path, kind="stale")
    r = run_script(extract_run(REVIEW_STEP), env={}, cwd=repo)
    assert r.returncode != 0
    assert "stale review" in (r.stdout + r.stderr)


@pytest.mark.skipif(bash_missing, reason="bash required")
def test_review_gate_refuses_a_post_review_code_change(tmp_path):
    repo = build_repo(tmp_path, kind="post_review")
    r = run_script(extract_run(REVIEW_STEP), env={}, cwd=repo)
    assert r.returncode != 0
    out = r.stdout + r.stderr
    assert "not covered by" in out
    assert "src/extra.py" in out


@pytest.mark.skipif(bash_missing, reason="bash required")
def test_review_gate_refuses_an_unreviewed_merge_resolution(tmp_path):
    # The review covers the train head, but the deployed merge commit (HEAD)
    # resolves a conflict to a blob in neither parent — unreviewed code.
    repo = build_repo(tmp_path, kind="merge_conflict")
    r = run_script(extract_run(REVIEW_STEP), env={}, cwd=repo)
    assert r.returncode != 0
    out = r.stdout + r.stderr
    assert "differs from the reviewed train head" in out
    assert "src/shared.py" in out


@pytest.mark.skipif(bash_missing, reason="bash required")
def test_review_gate_refuses_when_the_sha_line_is_missing(tmp_path):
    repo = build_repo(tmp_path, kind="clean")
    # Strip the SHA line from the checked-out review file.
    f = repo / "results" / "TRAIN14-REVIEW.md"
    f.write_text("Whole-train review.\n\nSAFE TO SHIP\n")
    r = run_script(extract_run(REVIEW_STEP), env={}, cwd=repo)
    assert r.returncode != 0
    assert "no 'SHA:" in (r.stdout + r.stderr)


# ---------------------------------------------------------------------------
# CI gate
# ---------------------------------------------------------------------------
def _ci_env():
    return {
        "GH_TOKEN": "x",
        "SHA": "deadbeef",
        "REQUIRED_WORKFLOWS": "server-tests.yml",
        "DEADLINE_MINS": "1",
        "GITHUB_REPOSITORY": "o/r",
    }


@pytest.mark.skipif(bash_missing or jq_missing, reason="bash and jq required")
def test_ci_gate_refuses_red_ci(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    noop_sleep(bindir)
    write_stub(bindir, "gh",
               'echo \'{"workflow_runs":[{"run_number":1,"status":"completed",'
               '"conclusion":"failure","event":"push","head_branch":"master"}]}\'\n')
    r = run_script(extract_run(CI_STEP), env=_ci_env(), stub_dir=bindir)
    assert r.returncode != 0
    assert "concluded 'failure'" in (r.stdout + r.stderr)


@pytest.mark.skipif(bash_missing or jq_missing, reason="bash and jq required")
def test_ci_gate_passes_green_ci(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    noop_sleep(bindir)
    write_stub(bindir, "gh",
               'echo \'{"workflow_runs":[{"run_number":1,"status":"completed",'
               '"conclusion":"success","event":"push","head_branch":"master"}]}\'\n')
    r = run_script(extract_run(CI_STEP), env=_ci_env(), stub_dir=bindir)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "success" in r.stdout


# ---------------------------------------------------------------------------
# Rollback-config pairing (BLOCKER 2)
# ---------------------------------------------------------------------------
def _record_env(tmp_path: Path):
    return {
        "APP": "studybuddy-school",
        "FLY_API_TOKEN": "tok",
        "RUNNER_TEMP": str(tmp_path),
        "GITHUB_OUTPUT": str(tmp_path / "out"),
    }


def _releases_stub(bindir: Path, image: str, releases_json: str | None = None):
    if releases_json is None:
        releases_json = f'[{{"Status":"complete","ImageRef":"{image}","Version":5}}]'
    write_stub(bindir, "flyctl", f'''
case "$1" in
  releases) echo '{releases_json}' ;;
  config) echo 'app = "studybuddy-school"' > fly.toml ;;  # mimic `config save`: writes ./fly.toml in cwd
  *) exit 0 ;;
esac
''')


@pytest.mark.skipif(bash_missing or jq_missing, reason="bash and jq required")
def test_record_step_saves_config_when_the_image_is_live(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _releases_stub(bindir, "registry.fly.io/studybuddy-school:deployment-AAA")
    write_stub(bindir, "curl",
               'echo \'[{"state":"started","config":{"image":'
               '"registry.fly.io/studybuddy-school:deployment-AAA"}}]\'\n')
    env = _record_env(tmp_path)
    (tmp_path / "out").write_text("")
    r = run_script(extract_run(RECORD_STEP), env=env, stub_dir=bindir)
    assert r.returncode == 0, r.stdout + r.stderr
    out = (tmp_path / "out").read_text()
    assert "previous=registry.fly.io/studybuddy-school:deployment-AAA" in out
    assert "rollback_config=" in out


@pytest.mark.skipif(bash_missing or jq_missing, reason="bash and jq required")
def test_record_step_refuses_when_the_live_image_differs(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _releases_stub(bindir, "registry.fly.io/studybuddy-school:deployment-AAA")
    # The started machine runs a DIFFERENT image than the rollback target, so
    # the live config cannot be proven to pair with it.
    write_stub(bindir, "curl",
               'echo \'[{"state":"started","config":{"image":'
               '"registry.fly.io/studybuddy-school:deployment-BBB"}}]\'\n')
    env = _record_env(tmp_path)
    (tmp_path / "out").write_text("")
    r = run_script(extract_run(RECORD_STEP), env=env, stub_dir=bindir)
    assert r.returncode != 0
    assert "other than the rollback image" in (r.stdout + r.stderr)


@pytest.mark.skipif(bash_missing or jq_missing, reason="bash and jq required")
def test_record_step_refuses_when_a_newer_release_exists(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    img = "registry.fly.io/studybuddy-school:deployment-AAA"
    # v6 is a newer, failed config-only release that reused the same image. The
    # live config belongs to v6, not to the complete v5 we would roll back to,
    # so even though the started machine still runs the rollback image the
    # deploy must refuse.
    _releases_stub(bindir, img, releases_json=(
        f'[{{"Status":"complete","ImageRef":"{img}","Version":5}},'
        f'{{"Status":"failed","ImageRef":"{img}","Version":6}}]'))
    write_stub(bindir, "curl",
               f'echo \'[{{"state":"started","config":{{"image":"{img}"}}}}]\'\n')
    env = _record_env(tmp_path)
    (tmp_path / "out").write_text("")
    r = run_script(extract_run(RECORD_STEP), env=env, stub_dir=bindir)
    assert r.returncode != 0
    assert "newest release is v6" in (r.stdout + r.stderr)


@pytest.mark.skipif(bash_missing or jq_missing, reason="bash and jq required")
def test_record_step_refuses_a_release_that_races_the_config_save(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    img = "registry.fly.io/studybuddy-school:deployment-AAA"
    # A stateful flyctl: the first `releases` read sees only the complete v5;
    # by the second read (after config save) a v6 has appeared — an external
    # `fly deploy` raced the capture. The pairing no longer holds, so refuse.
    counter = tmp_path / "rcount"
    counter.write_text("0")
    write_stub(bindir, "flyctl", f'''
case "$1" in
  releases)
    n=$(cat "{counter}"); n=$((n + 1)); echo "$n" > "{counter}"
    if [ "$n" -le 1 ]; then
      echo '[{{"Status":"complete","ImageRef":"{img}","Version":5}}]'
    else
      echo '[{{"Status":"complete","ImageRef":"{img}","Version":5}},{{"Status":"pending","ImageRef":"{img}","Version":6}}]'
    fi ;;
  config) echo 'app = "studybuddy-school"' > fly.toml ;;  # mimic `config save`: writes ./fly.toml in cwd
  *) exit 0 ;;
esac
''')
    write_stub(bindir, "curl",
               f'echo \'[{{"state":"started","config":{{"image":"{img}"}}}}]\'\n')
    env = _record_env(tmp_path)
    (tmp_path / "out").write_text("")
    r = run_script(extract_run(RECORD_STEP), env=env, stub_dir=bindir)
    assert r.returncode != 0
    assert "appeared while capturing the rollback config" in (r.stdout + r.stderr)


@pytest.mark.skipif(bash_missing or jq_missing, reason="bash and jq required")
def test_record_step_refuses_when_no_machine_is_started(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _releases_stub(bindir, "registry.fly.io/studybuddy-school:deployment-AAA")
    write_stub(bindir, "curl", 'echo \'[]\'\n')
    env = _record_env(tmp_path)
    (tmp_path / "out").write_text("")
    r = run_script(extract_run(RECORD_STEP), env=env, stub_dir=bindir)
    assert r.returncode != 0
    assert "No started machine" in (r.stdout + r.stderr)


# ---------------------------------------------------------------------------
# Deploy / verify / rollback
# ---------------------------------------------------------------------------
HEALTHY_CURL = '''
args="$*"
case "$args" in
  *"/health"*) echo "200" ;;
  *"/mcp"*) printf 'HTTP/1.1 401 Unauthorized\\r\\nWWW-Authenticate: Bearer resource_metadata="https://x/m"\\r\\n\\r\\n' ;;
esac
'''

DOWN_CURL = '''
args="$*"
case "$args" in
  *"/health"*) echo "000" ;;
  *"/mcp"*) printf 'HTTP/1.1 502 Bad Gateway\\r\\n\\r\\n' ;;
esac
'''


def _deploy_env():
    return {
        "APP": "studybuddy-school",
        "PREV": "registry.fly.io/studybuddy-school:deployment-PREV",
        "ROLLBACK_CONFIG": "/tmp/rollback-fly.toml",
        "BASE": "https://example.invalid",
        "GITHUB_SHA": "deadbeef",
    }


@pytest.mark.skipif(bash_missing, reason="bash required")
def test_deploy_failure_rolls_back_successfully(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    noop_sleep(bindir)
    # The live deploy (--remote-only) fails; the rollback deploy (--image) wins.
    write_stub(bindir, "flyctl", '''
for a in "$@"; do
  [ "$a" = "--remote-only" ] && { echo "deploy failed"; exit 1; }
  [ "$a" = "--image" ] && { echo "rollback deploy ok"; exit 0; }
done
exit 0
''')
    write_stub(bindir, "curl", HEALTHY_CURL)
    r = run_script(extract_run(DEPLOY_STEP), env=_deploy_env(), stub_dir=bindir)
    assert r.returncode == 1
    out = r.stdout + r.stderr
    assert "rolled back to" in out
    assert "production may be down" not in out


@pytest.mark.skipif(bash_missing, reason="bash required")
def test_live_check_failure_rolls_back_successfully(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    noop_sleep(bindir)
    # The deploy "succeeds" but the site never verifies; after rollback the
    # old image verifies, so this is a clean rollback.
    write_stub(bindir, "flyctl", 'exit 0\n')
    # Down until the rollback runs, healthy after. Track with a marker file.
    marker = tmp_path / "rolled"
    write_stub(bindir, "flyctl", f'''
for a in "$@"; do
  [ "$a" = "--image" ] && {{ : > "{marker}"; exit 0; }}
done
exit 0
''')
    write_stub(bindir, "curl", f'''
args="$*"
if [ -f "{marker}" ]; then
  case "$args" in
    *"/health"*) echo "200" ;;
    *"/mcp"*) printf 'HTTP/1.1 401 Unauthorized\\r\\nWWW-Authenticate: Bearer resource_metadata="https://x/m"\\r\\n\\r\\n' ;;
  esac
else
  case "$args" in
    *"/health"*) echo "000" ;;
    *"/mcp"*) printf 'HTTP/1.1 502 Bad Gateway\\r\\n\\r\\n' ;;
  esac
fi
''')
    r = run_script(extract_run(DEPLOY_STEP), env=_deploy_env(), stub_dir=bindir)
    assert r.returncode == 1
    out = r.stdout + r.stderr
    assert "the live check failed after deploy" in out
    assert "rolled back to" in out
    assert "production may be down" not in out


@pytest.mark.skipif(bash_missing, reason="bash required")
def test_rollback_failure_is_loud(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    noop_sleep(bindir)
    # Both the live deploy and the rollback deploy fail: the site may be down.
    write_stub(bindir, "flyctl", 'echo "flyctl failed"; exit 1\n')
    write_stub(bindir, "curl", DOWN_CURL)
    r = run_script(extract_run(DEPLOY_STEP), env=_deploy_env(), stub_dir=bindir)
    assert r.returncode == 1
    assert "production may be down" in (r.stdout + r.stderr)


@pytest.mark.skipif(bash_missing, reason="bash required")
def test_rollback_skips_the_release_command(tmp_path):
    # A failed deploy may have applied a migration the old image cannot locate;
    # the rollback must not rerun the old image's migrate release command.
    bindir = tmp_path / "bin"
    bindir.mkdir()
    noop_sleep(bindir)
    log = tmp_path / "flyctl.log"
    write_stub(bindir, "flyctl", f'''
echo "$@" >> "{log}"
for a in "$@"; do
  [ "$a" = "--remote-only" ] && exit 1
done
exit 0
''')
    write_stub(bindir, "curl", HEALTHY_CURL)
    r = run_script(extract_run(DEPLOY_STEP), env=_deploy_env(), stub_dir=bindir)
    assert r.returncode == 1
    rollback = [l for l in log.read_text().splitlines() if "--image" in l]
    assert rollback, "no rollback deploy ran"
    assert all("--skip-release-command" in l for l in rollback)


@pytest.mark.skipif(bash_missing, reason="bash required")
def test_review_gate_refuses_a_merge_that_drops_a_reviewed_change(tmp_path):
    # The merge resolves the conflict by taking master's side verbatim: no path
    # is in neither parent, yet the reviewed train change never ships.
    repo = build_repo(tmp_path, kind="master_side")
    r = run_script(extract_run(REVIEW_STEP), env={}, cwd=repo)
    assert r.returncode != 0
    out = r.stdout + r.stderr
    assert "differs from the reviewed train head" in out
    assert "src/shared.py" in out


@pytest.mark.skipif(bash_missing, reason="bash required")
def test_review_gate_refuses_a_rename_into_results(tmp_path):
    # Moving reviewed code under results/ after the review deletes it from the
    # deployed tree; rename detection must not hide the source path.
    repo = build_repo(tmp_path, kind="rename_into_results")
    r = run_script(extract_run(REVIEW_STEP), env={}, cwd=repo)
    assert r.returncode != 0
    assert "src/app.py" in (r.stdout + r.stderr)


def _git_tip_stub(bindir: Path, tip: str, log: Path):
    write_stub(bindir, "git", f'''
[ "$1" = "ls-remote" ] && {{ echo "{tip}	refs/heads/master"; exit 0; }}
exit 1
''')
    write_stub(bindir, "flyctl", f'''
echo "$@" >> "{log}"
exit 0
''')


@pytest.mark.skipif(bash_missing, reason="bash required")
def test_a_stale_push_run_does_not_deploy(tmp_path):
    # A newer commit landed on master after this run's sha: the run must refuse
    # before touching production, so an older commit never overwrites a newer.
    bindir = tmp_path / "bin"
    bindir.mkdir()
    noop_sleep(bindir)
    log = tmp_path / "flyctl.log"
    _git_tip_stub(bindir, "b" * 40, log)
    write_stub(bindir, "curl", HEALTHY_CURL)
    env = {**_deploy_env(), "EVENT": "push", "SHA": "a" * 40}
    r = run_script(extract_run(DEPLOY_STEP), env=env, stub_dir=bindir)
    assert r.returncode == 1
    assert "no longer master's tip" in (r.stdout + r.stderr)
    assert not log.exists() or "--remote-only" not in log.read_text()


@pytest.mark.skipif(bash_missing, reason="bash required")
def test_a_push_run_at_master_tip_deploys(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    noop_sleep(bindir)
    log = tmp_path / "flyctl.log"
    _git_tip_stub(bindir, "a" * 40, log)
    write_stub(bindir, "curl", HEALTHY_CURL)
    env = {**_deploy_env(), "EVENT": "push", "SHA": "a" * 40}
    r = run_script(extract_run(DEPLOY_STEP), env=env, stub_dir=bindir)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "--remote-only" in log.read_text()


@pytest.mark.skipif(bash_missing or jq_missing, reason="bash and jq required")
def test_ci_gate_ignores_a_green_pull_request_run(tmp_path):
    # The master push run is red; a newer pull_request run on the same sha is
    # green. Only the push-to-master run counts, so the gate must refuse.
    bindir = tmp_path / "bin"
    bindir.mkdir()
    noop_sleep(bindir)
    write_stub(bindir, "gh",
               'echo \'{"workflow_runs":['
               '{"run_number":1,"status":"completed","conclusion":"failure","event":"push","head_branch":"master"},'
               '{"run_number":2,"status":"completed","conclusion":"success","event":"pull_request","head_branch":"other"}'
               ']}\'\n')
    r = run_script(extract_run(CI_STEP), env=_ci_env(), stub_dir=bindir)
    assert r.returncode != 0
    assert "concluded 'failure'" in (r.stdout + r.stderr)


def _review_repo_with_body(tmp_path: Path, body: str) -> Path:
    repo = build_repo(tmp_path, kind="clean")
    review = repo / "results" / "TRAIN14-REVIEW.md"
    sha = [l.split()[1] for l in review.read_text().splitlines() if l.startswith("SHA:")][0]
    # Rewrite the review in the merge commit itself (results/ only, so the
    # coverage checks still pass) to test the verdict lines alone.
    review.write_text(body.format(sha=sha))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--amend", "--no-edit")
    return repo


@pytest.mark.skipif(bash_missing, reason="bash required")
def test_review_gate_refuses_a_fail_verdict(tmp_path):
    repo = _review_repo_with_body(tmp_path, "SHA: {sha}\n\nVERDICT: FAIL\n\nSAFE TO SHIP\n")
    r = run_script(extract_run(REVIEW_STEP), env={}, cwd=repo)
    assert r.returncode != 0
    assert "VERDICT: FAIL" in (r.stdout + r.stderr)


@pytest.mark.skipif(bash_missing, reason="bash required")
def test_review_gate_refuses_a_review_without_a_pass_verdict(tmp_path):
    repo = _review_repo_with_body(tmp_path, "SHA: {sha}\n\nSAFE TO SHIP\n")
    r = run_script(extract_run(REVIEW_STEP), env={}, cwd=repo)
    assert r.returncode != 0
    assert "VERDICT: PASS" in (r.stdout + r.stderr)


@pytest.mark.skipif(bash_missing, reason="bash required")
def test_review_gate_accepts_the_train_report_format(tmp_path):
    body = ("# Train 14 review\n\nSHA: {sha}\nBase: " + "0" * 40 + "\n\n"
            "- NIT: something small\n\nVERDICT: PASS\n\nSAFE TO SHIP\n")
    repo = _review_repo_with_body(tmp_path, body)
    r = run_script(extract_run(REVIEW_STEP), env={}, cwd=repo)
    assert r.returncode == 0, r.stdout + r.stderr
