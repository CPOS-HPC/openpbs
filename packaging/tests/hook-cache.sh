#!/usr/bin/env bash
set -eu
build=${1:?provide configured build directory}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
libs=$(python3-config --embed --ldflags 2>/dev/null) || libs=$(python3-config --ldflags)
gcc -O2 -g -I"$build/src/include" -Isrc/include -Isrc/lib/Libpython $(python3-config --includes) \
    packaging/tests/hook-cache.c src/lib/Libifl/list_link.c $libs -o "$tmp/cache"
for indexed in 0 1; do
    timeout 30 "$tmp/cache" "$indexed" 8 10000
    timeout 30 "$tmp/cache" "$indexed" 8192 5
done
