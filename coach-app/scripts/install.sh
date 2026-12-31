#!/usr/bin/env bash
# Install or refresh Touchline on this computer. Safe to run again: accounts and team data are kept.
source "$(dirname "$0")/common.sh"

PYTHON=""
for p in python3.14 python3.13 python3.12 python3.11 python3.10 python3; do
  command -v "$p" >/dev/null && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 10))' && { PYTHON="$p"; break; }
done
[ -n "$PYTHON" ] || stop "Touchline needs Python 3.10 or newer."
command -v systemctl >/dev/null || stop "This computer doesn't use systemd, so Touchline can't be kept running this way."
command -v curl >/dev/null || stop "Install curl first."

mkdir -p "$DATA" "$UNITS"; chmod 700 "$DATA"
if [ -z "$(port)" ]; then
  want="${TOUCHLINE_PORT:-8790}"
  ! curl -s --max-time 2 -o /dev/null "http://localhost:$want/" || stop "Something else is using port $want. Run this again with another, for example: TOUCHLINE_PORT=8791 $0"
  setting TOUCHLINE_PORT "$want"
fi

say "Setting up"
[ -x "$PY" ] || "$PYTHON" -m venv "$DATA/venv" || stop "Python couldn't make its own folder. On Ubuntu or Debian, install python3-venv, then run this again."
"$PY" -m pip install -q --disable-pip-version-check -r "$APP/server/requirements.txt"
[ ! -f "$DATA/touchline.db" ] || (cd "$APP/server" && TOUCHLINE_DATA="$DATA" "$PY" -m touchline backup)

cat > "$UNITS/touchline.service" <<UNIT
[Unit]
Description=Touchline coaching app
After=network.target

[Service]
WorkingDirectory=$APP/server
Environment=TOUCHLINE_DATA=$DATA PYTHONDONTWRITEBYTECODE=1
EnvironmentFile=$CONF
ExecStart=$PY -m touchline serve
Restart=always
RestartSec=5
UMask=0077
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ReadWritePaths=$DATA

[Install]
WantedBy=default.target
UNIT
cat > "$UNITS/touchline-backup.service" <<UNIT
[Unit]
Description=Back up Touchline

[Service]
Type=oneshot
WorkingDirectory=$APP/server
Environment=TOUCHLINE_DATA=$DATA
ExecStart=$PY -m touchline backup
UNIT
cat > "$UNITS/touchline-backup.timer" <<UNIT
[Unit]
Description=Back up Touchline every night

[Timer]
OnCalendar=*-*-* 03:20
Persistent=true

[Install]
WantedBy=timers.target
UNIT
systemctl --user daemon-reload
systemctl --user enable touchline.service
systemctl --user restart touchline.service
loginctl enable-linger "$USER" 2>/dev/null || say "Note: Touchline will stop when you sign out of this computer. To keep it running: sudo loginctl enable-linger $USER"
up || stop "Touchline didn't start. To see why: journalctl --user -u touchline -n 30"

if ! systemctl --user is-enabled -q touchline-backup.timer 2>/dev/null && [ -t 0 ]; then
  read -r -p $'\nBack up every night at 3:20 and keep the last 14? [y/N] ' yes
  if [ "$yes" = y ] || [ "$yes" = Y ]; then systemctl --user enable --now touchline-backup.timer; fi
fi
say "Touchline is running at http://localhost:$(port)"
