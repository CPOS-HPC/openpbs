#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
export PATH=/usr/bin:/usr/sbin LC_ALL=C.UTF-8
unset CFLAGS CXXFLAGS LDFLAGS CPPFLAGS LD_LIBRARY_PATH PYTHONPATH PYTHONHOME
[[ ! -L artifacts ]] || { echo 'Refusing symlinked artifacts' >&2; exit 1; }
python=/usr/bin/python3
if [[ -x /usr/libexec/platform-python ]]; then python=/usr/libexec/platform-python; fi
exec "$python" packaging/scripts/build.py "$@"
