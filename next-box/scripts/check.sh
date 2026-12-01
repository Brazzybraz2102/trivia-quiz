#!/usr/bin/env bash
# Everything a change must pass before it's kept, in one go: the Python tests on SQLite, the same tests on
# PostgreSQL when DATABASE_URL is set in the shell (not read from .env), then the browser tests. Stops at the first
# failure. About 10-15 minutes.
#   scripts/check.sh
#   DATABASE_URL=postgresql://nextbox:...@127.0.0.1/nextbox_test scripts/check.sh   # PostgreSQL too
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd -P)"
cd "$HERE"
PY="${NEXTBOX_PYTHON:-$HERE/.venv/bin/python}"
if [[ ! -x "$PY" ]]; then
  echo "No Python at $PY. Run scripts/install.sh first (or set NEXTBOX_PYTHON to the Python that has Next Box)."
  exit 1
fi
echo "1/3  Python tests on SQLite"
env -u DATABASE_URL "$PY" -m pytest -q -p no:cacheprovider
if [[ -n "${DATABASE_URL:-}" ]]; then
  echo "2/3  Python tests on PostgreSQL"
  "$PY" -m pytest -q -p no:cacheprovider
else
  echo "2/3  Python tests on PostgreSQL: skipped (set DATABASE_URL in the shell to run them)"
fi
echo "3/3  Browser tests"
NEXTBOX_PYTHON="$PY" scripts/browser-tests.sh
echo
echo "All checks passed."
