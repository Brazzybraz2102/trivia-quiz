#!/usr/bin/env bash
# The browser tests (tests/browser): a real Chromium, headless, drives the web app against two throwaway Next Boxes
# that only make previews: one as at home, one as at a hosting company (SPEC §35). Every test runs against both.
# Nothing prints and nothing leaves this computer. About two minutes.
#   scripts/browser-tests.sh                 all of them, both ways
#   scripts/browser-tests.sh mylist          only the files with "mylist" in their name
#   scripts/browser-tests.sh --project=home  only against the Next Box at home (or --project=hosted)
#   scripts/browser-tests.sh --headed        watch the browser do it
# Needs node 20 or newer and Playwright with its Chromium. Once, in this folder:
#   npm install && npx playwright install chromium
# (This script never installs anything itself.)
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd -P)"
cd "$HERE"
PY="${NEXTBOX_PYTHON:-$HERE/.venv/bin/python}"
if [[ ! -x "$PY" ]]; then
  echo "No Python at $PY. Run scripts/install.sh first (or set NEXTBOX_PYTHON to the Python that has Next Box)."
  exit 1
fi
if [[ -x node_modules/.bin/playwright ]]; then
  PW=node_modules/.bin/playwright
elif command -v playwright >/dev/null 2>&1; then
  PW=playwright
else
  echo "Playwright isn't installed. In this folder: npm install && npx playwright install chromium"
  echo "(node 20 or newer is needed first: https://nodejs.org)"
  exit 1
fi
export NEXTBOX_PYTHON="$PY"
exec "$PW" test -c tests/browser/playwright.config.js "$@"
