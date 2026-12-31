#!/usr/bin/env bash
# Get the newest Touchline. Your data is backed up first.
source "$(dirname "$0")/common.sh"
git -C "$APP" pull --ff-only
exec "$APP/scripts/install.sh"
