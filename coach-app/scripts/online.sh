#!/usr/bin/env bash
# Tell Touchline its public address, then check that the address reaches this computer.
source "$(dirname "$0")/common.sh"
host="${1#https://}"; host="${host%/}"
[[ "$host" =~ ^[a-z0-9-]+(\.[a-z0-9-]+)+$ ]] || stop "Use it like this: $0 touchline.example.com"
[ -f "$CONF" ] || stop "Run install.sh first."
setting TOUCHLINE_URL "https://$host"
systemctl --user restart touchline.service
up || stop "Touchline didn't start. To see why: journalctl --user -u touchline -n 30"
for _ in 1 2 3 4 5; do
  if curl -fsS --max-time 10 "https://$host/healthz" 2>/dev/null | grep -q '"touchline"'; then say "https://$host reaches Touchline."; exit 0; fi
  sleep 3
done
stop "Touchline runs here, but https://$host doesn't reach it yet. Check that the tunnel has a route from $host to http://localhost:$(port), then run this again."
