#!/usr/bin/env bash
# Everyday jobs: owner EMAIL, reset EMAIL, backup, restore FILE, doctor.
source "$(dirname "$0")/common.sh"
[ -x "$PY" ] || stop "Run install.sh first."
set -a; . "$CONF"; TOUCHLINE_DATA="$DATA"; set +a
file=()
if [ "${1:-}" = restore ]; then
  [ -f "${2:-}" ] || stop "Say which backup. They are in $DATA/backups"
  file=("$(realpath "$2")"); systemctl --user stop touchline.service; trap 'systemctl --user start touchline.service' EXIT
  cd "$APP/server"; "$PY" -m touchline restore "${file[0]}"; exit
fi
cd "$APP/server"; "$PY" -m touchline "$@"
