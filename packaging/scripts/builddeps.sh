#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/.."
engine=${ENGINE:-podman}
[[ $engine == podman || $engine == docker ]]
# Limit the build context to public packaging inputs.
tar -cf - containers/Containerfile.rocky8 rpm/openpbs.spec tests/installed.sh tests/hook.sh tests/database.sh tests/vm/datastore.sql |
    "$engine" build --target "${1:-builder}" -t "localhost/openpbs-${1:-builder}:8.10" \
        -f containers/Containerfile.rocky8 -
