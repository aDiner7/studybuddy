# Self-hosted CI workflows (not activated)

Three workflows under `.github/workflows/` run the test, audit and security
checks on a **self-hosted** runner. They are dispatch-only, read-only
(`permissions: contents: read`), use no secrets, and pin every action by
commit SHA. The older `tests.yml`, `audit.yml`, `security.yml`,
`server-tests.yml` and `deploy.yml` are untouched. They keep their triggers
and `ubuntu-latest`; moving them is a separate proposal.

| File | Jobs | What runs |
|---|---|---|
| `selfhosted-tests.yml` | `suite`, `server` | `pytest` over `tests/` without `tests/server`; `pytest tests/server` against its own throwaway Postgres 16 cluster |
| `selfhosted-audit.yml` | `pip-audit` (from the hash-locked `requirements-ci.lock`) | `pip-audit -r requirements-server.lock --require-hashes --disable-pip` |
| `selfhosted-security.yml` | `secret-scan`, `static-analysis` | gitleaks 8.28.0 (checksum-verified) over the dispatched ref's history, refusing any in-tree gitleaks config; ruff `E9,F63,F7` and bandit high/high on `src` (both blocking), ruff `F821` report-only |

## Runner prerequisites (the operator's or Ari's job)

Nothing here registers a runner. Until one exists, a dispatched run queues
and does nothing.

1. Register a runner for `aDiner7/coast` carrying the labels
   `self-hosted`, `Linux`, `X64` and **`coast-ci`**.
   The runner goes in an **isolated container on ci-5**, with **no other
   repo sharing it**, and runs as an **ephemeral single-job runner**.
2. The runner service must be an **unprivileged** user. `initdb` refuses
   root, and the workflows run repository code (`pytest`).
3. Install on the host: `python3.12` with `venv`, `curl`, `git`, and
   `postgresql-16` server binaries at `/usr/lib/postgresql/16/bin`
   (`initdb`, `pg_ctl`). Do not enable the system Postgres service; the tests
   start their own cluster on a unix socket.
4. Outbound HTTPS to `github.com`, `release-assets.githubusercontent.com` (the gitleaks
   download redirects there), `pypi.org` and `files.pythonhosted.org`.
5. Treat the runner as disposable. Anyone with write access can dispatch a
   workflow on any branch, and the workflow file from that branch is the one
   that runs, so dispatch means arbitrary code as the runner user. GitHub has
   no approval gate for `workflow_dispatch`. Use an ephemeral machine or
   container with no credentials, an egress allowlist, and no other repos
   sharing it; do not register it at organisation level. An `environment:`
   with required reviewers is the one gate available if wanted. `python -I`
   is not a sandbox.
6. A second dispatch on the same ref cancels the first (`concurrency`).

## Activating

1. Complete the prerequisites above.
2. Actions tab, choose the workflow, then **Run workflow** on the branch to check.
3. Read `suite` and `server` first; compare against the baseline below.

## Baseline on a fresh clone (container run, 2026-10-08)

- `suite`: 1461 passed, 11 failed, 31 skipped. The failures are in
  `test_dashboard.py` (5), `test_drive.py` (2), `test_gpa.py`,
  `test_mail_link.py`, `test_mail_prune.py` and `test_new_assignments.py`.
  Most read the author's untracked `data/` (e.g. `data/gpa.json`), one has a
  hard-coded date, and `test_drive.py:358` uses `pytest` without importing it. The
  job is red by design (informational) until those are fixed or the author runs it with a `data/`. This
  is the known "full suite needs a student's data/" gap (`tests.yml`).
- `server`: green expected. In this container 6 `test_google_mirror.py` tests
  failed only because `HTTPLIB2_CA_CERTS` pointed at a root-only CA bundle;
  with it unset a non-root run gave 1279 passed, 158 skipped. The skips are
  mostly jsdom/node tests (no `npm install` in `tools/jsrunner`) plus tests
  needing `tectonic` or `mermaid-cli`; `server-tests.yml` skips the same ones.
  Install those on the runner if they should run.
- `pip-audit`: no known vulnerabilities. gitleaks: no leaks. bandit: nothing at
  high/high. ruff `F821`: 9 existing findings (8 `Any` in
  `src/coast_server/app.py`, 1 `pytest` in `tests/test_drive.py`), hence report-only.
