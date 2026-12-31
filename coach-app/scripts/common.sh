# Shared by the other scripts. Everything runs as you, never as root.
set -euo pipefail
APP="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATA="${TOUCHLINE_DATA:-$HOME/.local/share/touchline}"
CONF="$DATA/settings.env"
UNITS="$HOME/.config/systemd/user"
PY="$DATA/venv/bin/python"
umask 077
say() { printf '\n%s\n' "$*"; }
stop() { printf '\n%s\n' "$*" >&2; exit 1; }
[ "$(id -u)" -ne 0 ] || stop "Run this as yourself, without sudo."
setting() { # setting NAME VALUE: keep the other lines as they are
  touch "$CONF"; { grep -v "^$1=" "$CONF" || true; printf '%s=%s\n' "$1" "$2"; } > "$CONF.new"; mv "$CONF.new" "$CONF"
}
port() { sed -n 's/^TOUCHLINE_PORT=//p' "$CONF" 2>/dev/null || true; }
up() { # wait until Touchline answers on this computer
  for _ in $(seq 20); do curl -fsS --max-time 2 "http://localhost:$(port)/healthz" 2>/dev/null | grep -q '"touchline"' && return 0; sleep 0.5; done
  return 1
}
