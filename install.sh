#!/bin/sh
set -eu
cd "$(dirname "$0")"
base=${HERMES_HOME:-$HOME/.hermes}/plugins
dest=$base/hermes-media-reader
case "$#:${1-}" in
  0:)
    mkdir -p "$base"
    mkdir -m 700 "$dest" ;;
  1:--update)
    [ -d "$dest" ] && [ ! -L "$dest" ] || { printf 'Not installed: %s\n' "$dest" >&2; exit 1; }
    for f in __init__.py worker.py plugin.yaml README.md; do
      [ -f "$dest/$f" ] && [ ! -L "$dest/$f" ] || { printf 'Missing or unsafe: %s\n' "$f" >&2; exit 1; }
    done ;;
  *) printf 'Usage: sh install.sh [--update]\n' >&2; exit 2 ;;
esac
install -m 600 __init__.py worker.py plugin.yaml README.md "$dest/"
if [ $# -eq 0 ]; then
  printf 'Copied to %s. Enable with: hermes plugins enable hermes-media-reader\n' "$dest"
else
  printf 'Updated %s. Restart the affected Hermes clients.\n' "$dest"
fi
