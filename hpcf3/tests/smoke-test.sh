#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/.."
engine=${ENGINE:-podman}
[[ $engine == podman || $engine == docker ]]
scripts/run.sh verify
scripts/builddeps.sh test
cd ../artifacts
for role in server execution client; do
    packages=(RPMS/x86_64/openpbs-"$role"-23.06.06-*.rpm)
    if [[ $role == server ]]; then
        packages+=(RPMS/x86_64/openpbs-devel-23.06.06-*.rpm)
    fi
    # No bind mounts, no network and no host service socket.
    tar -cf - "${packages[@]}" | "$engine" run --rm -i --network=none \
        --hostname pbs-test localhost/hpcf3-pbs-test:8.10 bash -Eeuc '
        cd /tmp
        tar -xf -
        rpm -ivh --test RPMS/x86_64/*.rpm
        rpm -ivh RPMS/x86_64/*.rpm
        bash /installed.sh
    ' 2>&1 | tee "logs/smoke-$role.log"
    if grep -Eq 'scriptlet failed|scriptlet failure' "logs/smoke-$role.log"; then exit 1; fi
done
