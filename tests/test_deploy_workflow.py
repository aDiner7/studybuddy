"""The deploy workflow ships every master merge by itself and ports ship.py's
gates: a recorded SAFE TO SHIP review, green CI on the sha, the Fly deploy, a
live check, and a rollback when the deploy or the check fails. Read as text so
the test needs no YAML dependency in whatever venv a CI shard runs it in."""
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "deploy.yml"
TEXT = WORKFLOW.read_text()


def test_it_deploys_on_a_master_push_and_still_on_demand():
    assert "push:" in TEXT and "branches: [master]" in TEXT
    assert "workflow_dispatch:" in TEXT


def test_deploys_never_overlap_and_are_not_cancelled():
    assert "group: deploy-studybuddy-school" in TEXT
    assert "cancel-in-progress: false" in TEXT


def test_it_adds_no_new_secret_beyond_the_fly_token():
    # The existing deploy token and the built-in GITHUB_TOKEN only.
    assert "secrets.FLY_API_TOKEN" in TEXT
    assert "github.token" in TEXT
    secret_refs = {s.split("}")[0].strip() for s in TEXT.split("secrets.")[1:]}
    assert secret_refs == {"FLY_API_TOKEN"}, f"an unexpected secret: {secret_refs}"


def test_the_review_gate_requires_exactly_safe_to_ship():
    assert "results/TRAIN*-REVIEW.md" in TEXT
    assert '"$last" != "SAFE TO SHIP"' in TEXT


def test_a_stale_review_does_not_authorize_a_later_commit():
    # The chosen review must have ridden in with this commit. Full history
    # (fetch-depth: 0) so the reviewed commit — an ancestor of the train head,
    # not of master's tip — is present for the coverage diff below.
    assert "fetch-depth: 0" in TEXT
    assert 'git diff --name-only HEAD^ HEAD -- "$review"' in TEXT


def test_the_review_must_name_and_cover_the_deployed_commit():
    # The review names the exact reviewed commit on a `SHA: <40-hex>` line and
    # that commit's tree must match the train head (HEAD^2) save for results/,
    # so the review covers the code that ships.
    assert "SHA:" in TEXT and "[0-9a-f]{40}" in TEXT
    assert 'git rev-parse HEAD^2' in TEXT
    assert 'git diff --no-renames --name-only "$sha" "$train_head"' in TEXT
    assert "grep -v '^results/'" in TEXT


def test_an_unreviewed_merge_resolution_is_refused():
    # What ships is HEAD, the merge commit; its tree must equal the reviewed
    # train head's outside results/, so neither a resolution in neither parent
    # nor a reviewed change dropped by taking master's side can ship.
    assert "git diff --no-renames --name-only HEAD^2 HEAD | grep -v '^results/'" in TEXT
    assert "differs from the reviewed train head" in TEXT


def test_the_rollback_config_is_proven_paired_with_the_selected_image():
    # The saved config is trusted only once the Fly Machines API confirms the
    # started machines run the selected rollback image; otherwise the deploy
    # refuses rather than roll back under a mispaired config.
    assert "api.machines.dev/v1/apps/$APP/machines" in TEXT
    assert ".config.image" in TEXT
    assert "grep -vxF" in TEXT
    assert "Started machines run image(s) other than the rollback image" in TEXT


def test_a_newer_release_than_the_rollback_target_blocks_the_deploy():
    # A failed/config-only newer release can reuse the image but change the live
    # config, so the complete release picked must also be the newest overall.
    assert '[ .[] | .Version // 0 ] | max' in TEXT
    assert '"$version" != "$max_version"' in TEXT


def test_a_release_that_races_the_config_save_blocks_the_deploy():
    # The release read and the config save are separate calls; re-read after
    # saving and refuse if a newer release appeared mid-capture.
    assert 'releases2=$(flyctl releases --app "$APP" --json)' in TEXT
    assert '"$max_version2" != "$version"' in TEXT


def test_the_rollback_uses_the_running_images_own_config():
    # The config to roll back with is read from the live app before the deploy,
    # so it pairs exactly with the recorded image. `flyctl config save --config`
    # needs the path to pre-exist, so the save runs in a fresh dir (writing
    # ./fly.toml) and the result is moved into place at $cfg.
    assert 'flyctl config save --app "$APP" --yes' in TEXT
    assert 'mv "$save_dir/fly.toml" "$cfg"' in TEXT
    assert 'flyctl deploy --app "$APP" --image "$PREV" --config "$ROLLBACK_CONFIG"' in TEXT


def test_an_unreadable_rollback_config_blocks_the_deploy():
    # No git fallback: if the live config cannot be captured the deploy refuses,
    # exactly as a missing rollback image does, so image and config always pair.
    assert "Could not save the running app config to roll back to" in TEXT
    assert "git show HEAD^:fly.toml" not in TEXT


def test_the_live_probes_are_bounded():
    assert "--connect-timeout 10 --max-time 20" in TEXT


def test_the_ci_gate_checks_the_push_workflows_for_this_sha():
    assert "server-tests.yml audit.yml" in TEXT
    assert "head_sha=$SHA&event=push&branch=master" in TEXT
    assert 'actions: read' in TEXT


def test_it_deploys_remote_only_to_the_app():
    assert 'flyctl deploy --app "$APP" --remote-only' in TEXT


def test_it_verifies_health_and_the_mcp_oauth_challenge():
    assert "/health" in TEXT and "/mcp" in TEXT
    assert '"$code" = "401"' in TEXT
    assert "resource_metadata=" in TEXT


def test_it_rolls_back_to_the_recorded_image_on_failure():
    assert "previous=$image" in TEXT          # the pre-deploy image is recorded
    assert 'flyctl deploy --app "$APP" --image "$PREV"' in TEXT
    assert "production may be down" in TEXT    # a rollback that does not restore says so


def test_the_gates_run_in_order_before_the_deploy():
    review = TEXT.index("Require a recorded SAFE TO SHIP review")
    ci = TEXT.index("Require green CI on this commit")
    record = TEXT.index("Record the current image for rollback")
    deploy = TEXT.index('flyctl deploy --app "$APP" --remote-only')
    # The rollback is defined as a shell function inside the deploy step, so it
    # precedes the --remote-only call textually; its presence is checked above.
    assert review < ci < record < deploy
