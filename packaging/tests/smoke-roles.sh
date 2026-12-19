#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/.."
engine=${ENGINE:-podman}
[[ $engine == podman || $engine == docker ]]
version=$(sed -n "s/^VERSION=//p" VERSION)
cd ../artifacts
if [[ ${PROFILE:-} == official || ${PROFILE:-} == compat ]]; then cd compat; fi
for role in server execution client; do
    packages=(RPMS/x86_64/openpbs-"$role"-"$version"-*.rpm)
    if [[ $role == server ]]; then
        packages+=(RPMS/x86_64/openpbs-devel-"$version"-*.rpm)
    fi
    # pbs_postinstall writes the short hostname into PBS_SERVER. Both
    # forms must resolve without DNS before pbs_python initializes.
    # No bind mounts, no network and no host service socket.
    tar -cf - "${packages[@]}" | "$engine" run --rm -i --network=none \
        --env VERSION="$version" --hostname pbs-test.lab.invalid \
        --add-host pbs-test.lab.invalid:192.0.2.40 --add-host pbs-test:192.0.2.40 \
        "localhost/openpbs-test:${ROCKY_VERSION:-8.10}" bash -Eeuc '
        cd /tmp
        tar -xf -
        rpm -ivh --test RPMS/x86_64/*.rpm
        rpm -ivh RPMS/x86_64/*.rpm
        bash /installed.sh "$VERSION"
        if rpm -q --quiet openpbs-server; then
            runuser -u postgres -- bash /database.sh
            grep -Fx PBS_SERVER=pbs-test /etc/pbs.conf
            getent hosts pbs-test
            getent hosts pbs-test.lab.invalid
            bash /hook.sh
        fi
    ' 2>&1 | tee "logs/smoke-$role.log"
    if grep -Eq 'scriptlet failed|scriptlet failure' "logs/smoke-$role.log"; then exit 1; fi
done
