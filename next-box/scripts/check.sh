#!/usr/bin/env bash
# Everything a change must pass before it's kept, in one go: the Python tests on SQLite (with the clock on UTC, then
# on New York time: the two clocks a host and a home PC run on), the same tests on PostgreSQL when DATABASE_URL is
# set in the shell (never read from .env), then the browser tests (at home and hosted). Stops at the first failure.
# The same steps GitHub runs (.github/workflows/next-box.yml at the top of the repository).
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
# The tests never read .env (a file that can't exist: /dev/null isn't a folder). A database they use must have "test"
# in its name and be empty or carry the test-database marker (tests/conftest.py, SPEC §16).
NO_ENV=/dev/null/no-such.env
echo "1/4  Python tests on SQLite, clock on UTC"
env -u DATABASE_URL TZ=UTC NEXTBOX_ENV_FILE="$NO_ENV" "$PY" -m pytest -q -p no:cacheprovider
echo "2/4  Python tests on SQLite, clock on New York time"
env -u DATABASE_URL TZ=America/New_York NEXTBOX_ENV_FILE="$NO_ENV" "$PY" -m pytest -q -p no:cacheprovider
if [[ -n "${DATABASE_URL:-}" ]]; then
  echo "3/4  Python tests on PostgreSQL"
  TZ=UTC NEXTBOX_ENV_FILE="$NO_ENV" "$PY" -m pytest -q -p no:cacheprovider
else
  echo "3/4  Python tests on PostgreSQL: skipped (set DATABASE_URL in the shell to run them)"
fi
echo "4/4  Browser tests, at home and hosted"
NEXTBOX_PYTHON="$PY" scripts/browser-tests.sh
echo
echo "All checks passed."
