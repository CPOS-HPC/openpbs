#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/.."
engine=${ENGINE:-podman}
[[ $engine == podman || $engine == docker ]]
scripts/run.sh verify
scripts/builddeps.sh test
exec bash tests/smoke-roles.sh
