# G7 reliability — fixes landed, and a plan for logs and the worker split

Status: plan. The four code fixes below are in `fix/g7-reliability`. The two
infrastructure items (log retention, worker/web split) are **plan only** — no
Fly config, no deploy, no new service is created by this branch.

## What G7 is

From production, against 263 clean nights:

- **9 runs stuck forever at `running`.** A worker died (or threw) mid-night and
  never wrote a finish, so the `runs` row stays `running` and the 07:00 check
  reads the night as still in progress.
- **3 partials**: a connection reset, an SSL error, and a NUL byte in
  `stage_notes`. The first two are transient network blips on a file download;
  the third is a Postgres write that a NUL made impossible.
- **11 "unknown tool" errors**, every one a door `what` (`syllabus_extract`) the
  agent called as a flat tool, which also shows up as **11 syllabus_extract
  failures**. The "schema mismatches" are the same family: a model's `extract`
  structure that did not validate.
- Fly keeps only a few minutes of logs, so by the time any of this is noticed
  the evidence is gone.

## The four code fixes (landed on this branch)

1. **A reaper for stuck runs** (`jobs.reap_stuck_runs`, called from the existing
   scheduler sweep in `scheduler.py` right before the 07:00 check). Any run in
   `running` longer than a configurable timeout (default 2h — one job lease) is
   marked `failed` with a reason in `error` and `failed_step = 'stuck'`. It is
   retried **once**, and only when safe: the run is a nightly, the student is
   `waitlist`/`active` with a way in (a stored Canvas token or an
   `extension_sync` snapshot), **no job will still run the night** (a queued
   job, or a running one the queue will reclaim — but an exhausted job sitting
   `running` with a lapsed lease is dead and does not block the one recovery),
   and **no later run already finished** ok/partial (each attempt opens its own
   run row, so a crash leaves a dead `running` row beside a successful one — a
   re-run on the dead row alone would run a good night twice). The retry is a
   `now` job keyed by campus date, so a second reaping the same day adds
   nothing. Marking `running → failed` is itself what makes it fire at most once.

2. **NUL scrubbing at every text/jsonb write boundary** (`textsafe.clean_text`,
   `clean_json`; `nightly._close_run`, `staging._brief_json` and the cached /
   private-text read paths in `material_text`). Postgres `text` columns and
   `jsonb` values both reject `\x00`; one such byte failed a whole night live.
   NUL carries no meaning, so it is stripped before the write.

3. **Retry of transient download errors with backoff** (`staging._download`).
   A connection reset, dropped TLS handshake, chunked-encoding break or timeout
   is retried up to `DOWNLOAD_TRIES` (3) with exponential backoff and jitter,
   capped, then raised as `DownloadFailed`. A real HTTP error (e.g. 404) is
   **not** retried. The Canvas API calls already retried this way in
   `canvas_client._request`; the streamed file download was the one network path
   that did not.

4. **Flattened door calls routed, not refused** (`tools.call`). When an agent
   calls a door `what` (e.g. `syllabus_extract`) as a tool of its own, it is run
   through its door (`coast_read`/`coast_write`) instead of refused as an
   "unknown tool". The door enforces the same model, gate and consent it always
   would — nothing new is reachable. A genuinely unknown name is still rejected.

### Part-4 investigation: "unknown tool" and syllabus_extract

Root cause, from the code: a staged syllabus item's brief tells the agent to
answer with `coast_write, what "syllabus_extract", args {id, extract}`
(`staging.stage_syllabus`), and the chat-handed path says the same with
`{course, text, extract}` (`tools._syllabus_brief`). Some agents flatten that
into a bare `tools/call` named `syllabus_extract`. Before this branch,
`tools.call` raised `unknown tool` for any name not in `REGISTRY`, so every one
of those 11 calls failed — and because the operation it names is exactly
`syllabus_extract`, the same 11 are the "syllabus_extract failures". The
"schema mismatches" are the residue: calls that reached validation but whose
`extract` object did not match `SyllabusExtract`. That last class is ordinary
LLM output drift, not a bug — the door already returns a clear
`invalid arguments: …` error the agent can retry against, so it is left as is.
Fix 4 removes the first and larger cause by routing the flattened call to its
door.

## Plan: keep 14 days of logs

Goal: never again lose the evidence before the 07:00 check (or a human) can read
it. Fly keeps only minutes; we want **14 days**, at no new cost.

Approach — a Fly log shipper to a free log store:

1. **Ship, don't poll.** Add a Fly [log shipper] app (`flyctl` provisions a
   `fly-log-shipper` machine) that reads the NATS log stream Fly already
   exposes for the org and forwards every line. No change to `coast_server`
   itself — it keeps writing to stdout as now.
2. **Sink: a free-tier log store.** Options, cheapest first:
   - **Better Stack (Logtail)** free tier: 1 GB/mo, 3-day retention — too short
     on retention, so only with a tighter filter.
   - **Grafana Cloud Logs (Loki)** free tier: 50 GB/mo ingest, **14-day
     retention** — matches the goal exactly and is the recommended sink.
   - **Axiom** free tier: 0.5 TB/mo, 30-day retention — also fits, more headroom.
   Recommendation: **Grafana Cloud Loki**, 14-day retention out of the box.
3. **Filter to what matters.** Ship the worker and web app logs; drop health-check
   and static-asset lines so the free quota lasts. Keep every `WARNING`/`ERROR`
   and every reaper/alert line.
4. **Secrets.** The sink's token goes in Fly secrets on the shipper app, never in
   the repo — same rule as the Canvas token.

Cost: $0 at current volume (263 nights/night cycle is well under 50 GB/mo).
Work: one new Fly app + one `fly.toml` for the shipper + one sink account. **Not
done on this branch.**

[log shipper]: https://github.com/superfly/fly-log-shipper

## Plan: split the worker from the web process

Today the scheduler/worker loop and the web app share a process. Problems:

- A web deploy restarts the worker mid-night (a cause of stuck runs).
- Worker CPU (extraction, downloads) contends with request latency.
- One crash takes down both.

Plan:

1. **Two process groups in `fly.toml`.** A `web` group (the HTTP app) and a
   `worker` group (the scheduler sweep + job runner). Fly runs them as separate
   machines from the same image; the entrypoint picks its role from an env var
   (`COAST_ROLE=web|worker`).
2. **One worker machine, not many.** The job queue already leases with a worker
   name (`jobs.worker_name`) and reclaims lapsed leases, so more than one worker
   is safe — but start with one to keep the reaper's accounting simple, and scale
   only if the nightly fan-out needs it.
3. **The reaper stays on the worker's sweep**, where it is now; a web restart no
   longer disturbs it.
4. **Health checks** stay on `web`; the `worker` group gets a lightweight
   liveness check (last-sweep timestamp) so a hung worker is visible — this pairs
   with the log retention above.

Cost: a second machine. On Fly's shared-cpu-1x this is within the existing
allowance for a low-traffic app; confirm before cutting over. Work: `fly.toml`
process groups + an entrypoint role switch + a deploy. **Not done on this
branch** — it changes deploy topology, which this branch explicitly does not
touch.
