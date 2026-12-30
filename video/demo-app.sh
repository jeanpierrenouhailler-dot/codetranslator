#!/bin/sh
# Prepares and serves CodeTranslator for a video-studio capture (see video/video.config.ts).
#
#   sh video/demo-app.sh prepare        copy this working tree to a neutral folder and build it (app.build)
#   sh video/demo-app.sh serve <port>   start the built copy with an empty database (app.command)
#
# The application runs from a copy at a neutral path, with an empty database and workspace:
# - the real data (data/codetranslator.sqlite, data/workspaces/) is never opened, copied or filmed;
# - the absolute paths shown on screen (origin of a demonstration project, export folder) do not reveal this
#   machine's home folder;
# - the build writes to the copy's dist/, never to this repository's dist/.
# The copy excludes .git, data/, video/, build outputs and every .env file except .env.example. node_modules is
# hard-linked (no copy), without node_modules/.vite, which Vite rewrites in place.
set -eu

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${CODETRANSLATOR_DEMO_DIR:-/var/tmp/codetranslator-demo}"

case "${1:-}" in
  prepare)
    mkdir -p "$DEST"
    rsync -a --delete \
      --exclude=/.git --exclude=/node_modules --exclude=/data --exclude=/video --exclude=/dist --exclude=/release \
      --exclude=/deb --exclude=/.claude --exclude='.env*' \
      --exclude=__pycache__ --exclude=.mypy_cache --exclude=.ruff_cache \
      "$ROOT/" "$DEST/"
    cp "$ROOT/.env.example" "$DEST/.env.example"
    rsync -a --delete --exclude=/.vite --link-dest="$ROOT/node_modules/" "$ROOT/node_modules/" "$DEST/node_modules/"
    cd "$DEST"
    ./node_modules/.bin/vite build
    ;;
  serve)
    PORT="${2:?port}"
    [ -f "$DEST/dist/index.html" ] || { echo "Copie non construite : lancer « sh video/demo-app.sh prepare »." >&2; exit 1; }
    # A fresh, fictitious state at every capture: no project, no history, default settings.
    rm -rf "$DEST/data"
    mkdir -p "$DEST/data"
    cd "$DEST"
    export PORT NODE_ENV=production
    export CODETRANSLATOR_DB_PATH="$DEST/data/codetranslator.sqlite"
    export CODETRANSLATOR_WORKSPACE="$DEST/data/workspaces"
    exec ./node_modules/.bin/tsx server.ts
    ;;
  *)
    echo "Usage : sh video/demo-app.sh prepare | serve <port>" >&2
    exit 2
    ;;
esac
