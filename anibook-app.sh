#!/bin/bash
# Launch the anibook desktop app (Electron shell + Python backend).
# Rebuilds the React UI only if sources changed since the last build.
set -e
DIR="$(cd "$(dirname "$0")/anibook-app" && pwd)"
cd "$DIR"
export PATH="$HOME/.local/bin:$PATH"   # ani-cli, fzf, mpv

# keep the streaming backends current (throttled to once a day, never blocks)
bash "$(dirname "$0")/update.sh" >/dev/null 2>&1 &

# build if dist is missing or any source is newer than the built bundle
needs_build=0
[ -d dist ] || needs_build=1
if [ -d dist ]; then
  if [ -n "$(find src index.html vite.config.js -newer dist/index.html 2>/dev/null)" ]; then
    needs_build=1
  fi
fi
if [ "$needs_build" = "1" ]; then
  echo "building anibook UI…"
  npm run build >/dev/null
fi

exec npm run app
