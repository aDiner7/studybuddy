# The hosted product (docs/hosted-prd.md). One image, two processes: the
# web app and the nightly worker (fly.toml). whisper.cpp stays out: the
# recordings helper transcribes on the student's machine.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
WORKDIR /app
# Tectonic compiles LaTeX drafts; Node, Chromium and mermaid-cli draw the
# diagrams. Chromium runs without a sandbox inside the container, which the
# puppeteer config says; the renderer reads both paths from the environment.
# Node 22 from NodeSource: mermaid-cli 11 pulls a puppeteer that refuses
# Debian's Node 20. Tectonic is pinned: its release assets carry the version
# in the file name, so "latest" has no stable URL.
ARG TECTONIC_VERSION=0.17.0
# pg_dump refuses a server newer than itself, and Fly's Postgres is 18 while
# Debian's client is 17: with storage fixed, every backup died at the dump (2026-09-17).
# The client comes from the PostgreSQL project's own repository, at the
# server's major version; raise this when the server is upgraded.
ARG PG_MAJOR=18
ENV STUDYBUDDY_PG_BIN=/usr/lib/postgresql/${PG_MAJOR}/bin
RUN apt-get update && apt-get install -y --no-install-recommends \
        chromium fonts-dejavu-core fonts-inter ca-certificates curl gnupg bubblewrap \
    && install -d /usr/share/postgresql-common/pgdg \
    && curl -fsSL -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc https://www.postgresql.org/media/keys/ACCC4CF8.asc \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt $(. /etc/os-release && echo "$VERSION_CODENAME")-pgdg main" \
       > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update && apt-get install -y --no-install-recommends postgresql-client-${PG_MAJOR} \
    && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/* \
    && npm install --global --no-fund --no-audit @mermaid-js/mermaid-cli@11 \
    && curl -fsSL "https://github.com/tectonic-typesetting/tectonic/releases/download/tectonic%40${TECTONIC_VERSION}/tectonic-${TECTONIC_VERSION}-x86_64-unknown-linux-musl.tar.gz" \
       | tar -xz -C /usr/local/bin tectonic
# No network for the diagram renderer: every hostname resolves to nothing
# and a dead proxy catches the rest, so a diagram naming an image URL
# fetches nothing (Codex pass B). The bundle loads from file://.
RUN printf '{"executablePath": "/usr/bin/chromium", "args": ["--no-sandbox", "--disable-dev-shm-usage", "--host-resolver-rules=MAP * ~NOTFOUND", "--proxy-server=127.0.0.1:9", "--disable-extensions"]}' \
    > /app/puppeteer.json
ENV STUDYBUDDY_MMDC=/usr/lib/node_modules/@mermaid-js/mermaid-cli/src/cli.js \
    STUDYBUDDY_PUPPETEER_CONFIG=/app/puppeteer.json \
    PUPPETEER_SKIP_DOWNLOAD=1 \
    TECTONIC_CACHE_DIR=/var/cache/tectonic
# Warm Tectonic's package cache at build time: the confined compile has no
# network, so every package a draft may need must already be here.
RUN mkdir -p /var/cache/tectonic /tmp/warm && printf '\\documentclass{article}\\usepackage{amsmath,amssymb,graphicx,hyperref,geometry,booktabs,enumitem,fontspec}\\setmainfont{lmroman10-regular.otf}[BoldFont=lmroman10-bold.otf]\\begin{document}$x^2$ \\textbf{b}\\end{document}' > /tmp/warm/w.tex \
    && tectonic --outdir /tmp/warm /tmp/warm/w.tex && rm -rf /tmp/warm
# And everything a LaTeX mock paper may load (decision 2026-11-17), at each size the exam class sets: Tectonic
# fetches file by file, so the warm document uses what papers use.
COPY docker/warm-mock.tex /tmp/warm-mock.tex
RUN mkdir -p /tmp/warm && for s in 10 11 12; do sed "s/\\[11pt,/[${s}pt,/" /tmp/warm-mock.tex > /tmp/warm/m$s.tex \
    && tectonic --outdir /tmp/warm /tmp/warm/m$s.tex || exit 1; done && rm -rf /tmp/warm /tmp/warm-mock.tex
# And a resume as StudyBuddy sets one (decision 2026-11-23): its class size, its italic and its small capitals.
COPY docker/warm-resume.tex /tmp/warm/warm-resume.tex
RUN tectonic --outdir /tmp/warm /tmp/warm/warm-resume.tex && rm -rf /tmp/warm
# The lock, not the ranges: every deploy installs the versions the tests ran
# against, each checked against its hash. Regenerate it with the command in
# its first lines; .github/workflows/audit.yml scans it for known holes.
COPY requirements-server.lock ./
RUN pip install --no-cache-dir --require-hashes -r requirements-server.lock
# Not root: a hole in the app is then a hole in one unprivileged user, not
# the machine. bwrap (the LaTeX sandbox) needs user namespaces for this;
# Fly's kernel allows them (max_user_namespaces 3716, checked 2026-09-17).
# The home directory is Chromium's; the Tectonic cache is written at compile.
RUN useradd --create-home --uid 10001 studybuddy && chown -R studybuddy /var/cache/tectonic
COPY src ./src
# Per-university data the planner reads (closed days). Nothing else under
# data/ ships: it is one student's semester.
COPY data/yu-no-class-days.json ./data/
USER studybuddy
# Fly's release_command (fly.toml) runs `python -m studybuddy_server.migrate` as
# this user before every deploy, and the web/worker processes run
# studybuddy_server.main / studybuddy_server.scheduler. A build context missing any of
# those files (a stale or partial checkout) must fail HERE, at build, not at
# Fly's release step — that is the deploy that read "No module named
# studybuddy_server.migrate". migrate and scheduler import with no DB or secrets, so
# import them outright; main builds the app (settings, engine) at import time,
# so only assert it is present and importable on the path.
RUN python -c "import importlib.util as u, studybuddy_server.migrate, studybuddy_server.scheduler; assert u.find_spec('studybuddy_server.main'), 'studybuddy_server.main not importable'"
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "studybuddy_server.main:app", "--host", "0.0.0.0", "--port", "8000"]
