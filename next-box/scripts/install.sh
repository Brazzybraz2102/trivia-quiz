#!/usr/bin/env bash
# One-shot desktop install: venv, tests, systemd user service, linger.
# Safe to re-run. Never prints secrets.
set -euo pipefail

# The real folder (pwd -P), also when run through the ~/.local/share/nextbox/app link below:
# otherwise that link would be pointed at itself.
HERE="$(cd "$(dirname "$0")/.." && pwd -P)"
cd "$HERE"

# Python 3.11 or newer (the system's python3, or python3.11+ beside it), then .venv and the packages.
source scripts/python.sh
if ! pick_python; then
  python_help
  exit 1
fi
install_packages || exit 1
# Moved to another PC with scripts/move-out.sh (the MOVED-AWAY marker in the data folder)? Then the code is
# updated, but Next Box stays off here, so phones and Home Assistant never get this PC's old lists.
MOVED=no
if .venv/bin/nextbox move marker show >/dev/null 2>&1; then
  MOVED=yes
  MOVED_ON="$(.venv/bin/nextbox move marker show --date 2>/dev/null || true)"
fi
# How hints name this folder's scripts, typed from the home folder (quoted, so a space in a folder name pastes).
if [[ "$HERE" == "$HOME"/* ]]; then printf -v S '~/%q/scripts' "${HERE#"$HOME"/}"; else printf -v S '%q/scripts' "$HERE"; fi
if [[ $MOVED == no ]]; then
  # Asked now, not after the checks: a password prompt minutes later is easy to miss (and sudo's wait runs out).
  if command -v loginctl >/dev/null && ! loginctl show-user "$USER" -p Linger 2>/dev/null | grep -q yes; then
    echo "Enabling linger so Next Box starts at boot without a login (may ask for your password)."
    sudo loginctl enable-linger "$USER" \
      || echo "Couldn't turn that on, so Next Box starts only once you log in. Later: sudo loginctl enable-linger $USER"
  fi
  echo "Checking everything works (about 5-10 minutes)..."
  # The tests always run on throwaway SQLite files: never on the database DATABASE_URL names (in the shell or in
  # .env), and they never read this folder's .env (NEXTBOX_ENV_FILE: a file that can't exist, /dev/null isn't a
  # folder). tests/conftest.py holds the same rules; SPEC §16, the test-database guard.
  if ! env -u DATABASE_URL NEXTBOX_ENV_FILE=/dev/null/no-such.env .venv/bin/python -m pytest -q; then
    echo
    if systemctl --user is-active --quiet nextbox.service 2>/dev/null; then
      echo "Some checks failed (the lines above), so Next Box wasn't restarted: it keeps running as it was."
    else
      echo "Some checks failed (the lines above), so Next Box wasn't started."
    fi
    echo "Run $S/install.sh again. If it fails the same way, send Claude the lines above."
    exit 1
  fi
fi

# Labels draw emoji, Chinese/Japanese and Hindi with these fonts. Without them those characters are
# left off the label (never printed as empty boxes), so this only suggests; it doesn't install anything.
if command -v fc-list >/dev/null; then
  FONTS="$(fc-list 2>/dev/null || true)"
  MISSING=""
  grep -qi "DejaVu Sans" <<<"$FONTS" || MISSING="$MISSING fonts-dejavu-core"
  grep -qiE "Noto Sans CJK|WenQuanYi|IPAGothic|Droid Sans Fallback" <<<"$FONTS" || MISSING="$MISSING fonts-noto-cjk"
  grep -qiE "Noto Sans Devanagari|Lohit Devanagari" <<<"$FONTS" || MISSING="$MISSING fonts-noto-core"
  grep -qiE "Symbola|Noto Emoji|Unifont Upper" <<<"$FONTS" || MISSING="$MISSING fonts-symbola"
  if [[ -n "$MISSING" ]]; then
    echo "For emoji, Chinese, Japanese and Hindi on labels, install these fonts:"
    echo "  sudo apt install$MISSING"
  fi
  unset FONTS MISSING
fi

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created .env from .env.example."
fi
chmod 600 .env
# The server won't start without NEXTBOX_KEY, so make one if it's missing (never shown).
if ! grep -q '^NEXTBOX_KEY=.\+' .env; then
  KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
  if grep -q '^NEXTBOX_KEY=' .env; then
    sed -i "s|^NEXTBOX_KEY=.*|NEXTBOX_KEY=$KEY|" .env
  else
    echo "NEXTBOX_KEY=$KEY" >> .env
  fi
  unset KEY
  echo "Made a NEXTBOX_KEY for you (saved in .env)."
fi
# Still the example printer address: preview only until a real one is set, so nothing hangs.
if grep -q '^PRINTER_IP=192.168.1.50$' .env && ! grep -q '^NEXTBOX_DRY_RUN=' .env; then
  echo "NEXTBOX_DRY_RUN=1" >> .env
  echo "No printer address yet, so Next Box makes previews only. Set PRINTER_IP in .env and delete"
  echo "the NEXTBOX_DRY_RUN=1 line when your printer is ready (or add printers in Admin → Printers)."
fi

# systemd doesn't like spaces in paths ("custom projects"), so point it at a symlink.
LINK="$HOME/.local/share/nextbox/app"
mkdir -p "$(dirname "$LINK")"
ln -sfn "$HERE" "$LINK"

UNIT_DIR="$HOME/.config/systemd/user"
mkdir -p "$UNIT_DIR"
cat > "$UNIT_DIR/nextbox.service" <<EOF
[Unit]
Description=Next Box label printer server (LAN only)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=%h/.local/share/nextbox/app
Environment=NEXTBOX_ENV_FILE=%h/.local/share/nextbox/app/.env
ExecStart=%h/.local/share/nextbox/app/.venv/bin/nextbox serve
Restart=always
RestartSec=5
# 78: Next Box was moved to another PC (scripts/move-out.sh), so it refuses to start: don't keep retrying.
RestartPreventExitStatus=78
UMask=0077
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ReadWritePaths=%h/.local/share/nextbox

[Install]
WantedBy=default.target
EOF

# A checked copy of the database every night, kept in ~/.local/share/nextbox/backups (the newest 14; SPEC §16).
# Written here but never turned on by a script: nothing runs on its own until Mike turns it on himself, with
# the one command install.sh prints at the end. The service runs `nextbox db backup --keep 14` once per start.
# NEXTBOX_BACKUP_TO in .env (optional: a folder on another disk, a USB stick or a synced folder) makes that same
# command put a second checked copy there too; the service is then allowed to write in that folder as well.
# Next Box reads the setting itself (a place, never a secret) and nothing here shows it.
BACKUP_RW="$(NEXTBOX_ENV_FILE="$HERE/.env" .venv/bin/python -c 'from nextbox.config import load_settings
from nextbox.dbtools import backup_unit_line
s = load_settings()
print(backup_unit_line(s.backup_to, s.data_dir))' 2>/dev/null || true)"
cat > "$UNIT_DIR/nextbox-backup.service" <<EOF
[Unit]
Description=Next Box: a checked copy of the database (nextbox db backup)

[Service]
Type=oneshot
WorkingDirectory=%h/.local/share/nextbox/app
Environment=NEXTBOX_ENV_FILE=%h/.local/share/nextbox/app/.env
ExecStart=%h/.local/share/nextbox/app/.venv/bin/nextbox db backup --keep 14
UMask=0077
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ReadWritePaths=%h/.local/share/nextbox
$BACKUP_RW
EOF
cat > "$UNIT_DIR/nextbox-backup.timer" <<EOF
[Unit]
Description=Next Box: copy the database every night (off until you turn it on)

[Timer]
OnCalendar=*-*-* 03:30:00
Persistent=true
RandomizedDelaySec=10min

[Install]
WantedBy=timers.target
EOF

systemctl --user daemon-reload
if [[ $MOVED == yes ]]; then
  systemctl --user disable --now nextbox.service 2>/dev/null || true
  systemctl --user disable --now nextbox-backup.timer 2>/dev/null || true
  echo
  echo "Next Box was moved to another PC${MOVED_ON:+ on $MOVED_ON}, so it stays off on this one"
  echo "(phones and Home Assistant use the new PC). The code here is updated anyway."
  echo "To bring Next Box back to this PC instead: $S/move-out.sh --undo"
  exit 0
fi
systemctl --user enable --now nextbox.service
systemctl --user restart nextbox.service
sleep 2
systemctl --user --no-pager status nextbox.service | head -5
# This PC's address on the home network (the route's own, not a Docker or VPN one) and the port from .env.
ADDR="$(.venv/bin/nextbox move address 2>/dev/null || true)"
IP="${ADDR% *}"
PORT="${ADDR##* }"
if [[ -z "$ADDR" ]]; then
  IP="<this PC's IP>"
  PORT=8787
fi
echo
if ! systemctl --user is-active --quiet nextbox.service; then
  echo "The service didn't start. See why with: journalctl --user -u nextbox -n 20 --no-pager"
fi
echo "On this computer: http://localhost:$PORT/app"
echo "On your phone (same Wi-Fi): http://$IP:$PORT/app"
# ufw's status needs root; its config file (readable by everyone) says whether it's on at all.
if command -v ufw >/dev/null && { sudo -n ufw status 2>/dev/null | grep -q "Status: active" \
    || grep -qs '^ENABLED=yes' /etc/ufw/ufw.conf; }; then
  echo "Your firewall is on. To let phones in: sudo ufw allow from 192.168.0.0/16 to any port $PORT proto tcp"
fi
if systemctl --user is-enabled --quiet nextbox-backup.timer 2>/dev/null; then
  echo "Daily backups are on: a checked copy of the database every night, in ~/.local/share/nextbox/backups."
  if [[ -n "$BACKUP_RW" ]]; then
    echo "Each one is also copied to the second folder set in .env (NEXTBOX_BACKUP_TO)."
  fi
else
  echo "Daily backups are off. For a checked copy of the database every night (the newest 14 kept, in"
  echo "~/.local/share/nextbox/backups), turn them on with:  systemctl --user enable --now nextbox-backup.timer"
fi
echo "Check everything any time with: ${S%/scripts}/.venv/bin/nextbox doctor"
if .venv/bin/nextbox user list | grep -q '(no accounts)'; then
  echo "No sign-in accounts yet. Create yours with: ${S%/scripts}/.venv/bin/nextbox user add <name>"
fi
# The top-bar status square is optional, so it's never added here. Once added, it updates itself.
if [[ -n "${XDG_CURRENT_DESKTOP:-}${DISPLAY:-}${WAYLAND_DISPLAY:-}" && ! -f "$HOME/.config/autostart/nextbox-tray.desktop" ]]; then
  echo "Want a status square in the top bar (green, yellow or red)? Run: $S/install-tray.sh"
fi
