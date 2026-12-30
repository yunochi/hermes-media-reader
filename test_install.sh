#!/bin/sh
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d "${TMPDIR:-/tmp}/reader-test.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
export HERMES_HOME="$tmp/test home"
dest=$HERMES_HOME/plugins/hermes-media-reader
reject() { if sh install.sh "$@"; then exit 1; fi; }
reject --update
reject --unknown
sh install.sh
reject
touch "$dest/keep"
printf 'old version\n' > "$dest/worker.py"
sh install.sh --update
for f in __init__.py worker.py plugin.yaml README.md; do cmp "$f" "$dest/$f"; done
test -f "$dest/keep"
test ! -e "$dest/.installed.sha256"
test "$(find "$HERMES_HOME" -mindepth 1 -maxdepth 1 -printf '%f')" = plugins
ln -sf "$tmp/outside" "$dest/worker.py"
reject --update
test ! -e "$tmp/outside"
printf 'Installer tests passed\n'
