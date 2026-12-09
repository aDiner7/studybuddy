#!/usr/bin/env bash
# Copies the marketing page's hosted build into the server's static files.
# The page is authored in the studybuddy-site-design repo (site/index.tmpl.html);
# its build.py writes site/hosted/ split into files, because this server's
# Content-Security-Policy allows no inline style, script or data: image.
# Run after every page change, then commit the copies: the Docker image is
# built from this repo alone.
set -euo pipefail
cd "$(dirname "$0")/.."
SRC=${SITE_HOSTED:-../studybuddy-site-design/site/hosted}
[ -f "$SRC/site.html" ] || { echo "no hosted build at $SRC: run build.py in the site repo"; exit 1; }
cp "$SRC"/site.html "$SRC"/site.css "$SRC"/site.js "$SRC"/site-inter.woff2 "$SRC"/site-*.jpg src/studybuddy_server/static/
ls -la src/studybuddy_server/static/site*
