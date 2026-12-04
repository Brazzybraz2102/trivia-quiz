#!/usr/bin/env bash
# Get the newest Next Box and reinstall it. Keeps your settings (.env), accounts and lists.
#   ~/.local/share/nextbox/app/scripts/update.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd -P)"
cd "$HERE"
REPO=https://github.com/brazzybraz2102/trivia-quiz.git
# Which branch to fetch: the one line of the RELEASE file next to the code (the same file the server's update check
# and move-out.sh read). Only a plain branch name is accepted, so nothing in it can become a git option or a path.
BRANCH="$(head -n1 RELEASE 2>/dev/null | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' || true)"
if [[ -z "$BRANCH" || ! "$BRANCH" =~ ^[A-Za-z0-9._/-]+$ || "$BRANCH" == -* || "$BRANCH" == *..* ]]; then
  echo "The RELEASE file next to the code ($HERE/RELEASE) should hold one branch name (letters, digits, . _ / -),"
  echo "and it doesn't, so nothing was downloaded or changed. Fix that file, or get the code again by hand"
  echo "(README, Install → 1. Get the code) and run scripts/install.sh."
  exit 1
fi
if ! command -v rsync >/dev/null; then  # Ubuntu/Debian, Fedora or Arch
  if command -v apt-get >/dev/null; then sudo apt-get install -y rsync >/dev/null
  elif command -v dnf >/dev/null; then sudo dnf install -y rsync >/dev/null
  elif command -v pacman >/dev/null; then sudo pacman -S --noconfirm rsync >/dev/null
  else echo "Please install rsync, then run this again."; exit 1; fi
fi
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
echo "Downloading the newest Next Box..."
git clone -q --depth 1 -b "$BRANCH" "$REPO" "$TMP/src"
rsync -a --delete --exclude .env --exclude '.env.before-move*' --exclude .venv "$TMP/src/next-box/" "$HERE/"
echo "Installing (your .env, accounts, lists and journal are kept)..."
scripts/install.sh
