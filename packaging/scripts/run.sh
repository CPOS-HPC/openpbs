#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
export PATH=/usr/bin:/usr/sbin LC_ALL=C.UTF-8
unset CFLAGS CXXFLAGS LDFLAGS CPPFLAGS LD_LIBRARY_PATH PYTHONPATH PYTHONHOME
[[ ! -L artifacts ]] || { echo 'Refusing symlinked artifacts' >&2; exit 1; }
exec /usr/libexec/platform-python packaging/scripts/build.py "$@"
