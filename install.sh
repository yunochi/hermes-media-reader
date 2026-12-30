#!/bin/sh
set -eu
cd "$(dirname "$0")"
base=${HERMES_HOME:-$HOME/.hermes}/plugins
mkdir -p "$base"
dest=$base/hermes-media-reader
mkdir -m 700 "$dest" || exit 1
cp __init__.py worker.py plugin.yaml README.md "$dest/"
printf 'Copied to %s. Enable with: hermes plugins enable hermes-media-reader
' "$dest"
