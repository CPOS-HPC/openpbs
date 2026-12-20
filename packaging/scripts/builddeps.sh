#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/.."
engine=${ENGINE:-podman}
[[ $engine == podman || $engine == docker ]]
rocky=${ROCKY_VERSION:-8.10}
case $rocky in
    8.10|9|10) ;;
    *) echo "Unsupported Rocky release: $rocky" >&2; exit 2 ;;
esac
# Limit the build context to public packaging inputs.
tar -cf - containers/Containerfile.rocky rpm/openpbs.spec tests/installed.sh tests/hook.sh tests/database.sh tests/vm/datastore.sql |
    "$engine" build --build-arg "ROCKY_VERSION=$rocky" --target "${1:-builder}" \
        --build-arg GITHUB_ACTIONS --build-arg "BUILDER_UID=${BUILDER_UID:-1000}" \
        -t "localhost/openpbs-${1:-builder}:$rocky" -f containers/Containerfile.rocky -
