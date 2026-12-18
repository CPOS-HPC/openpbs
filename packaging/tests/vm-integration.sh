#!/usr/bin/env bash
set -Eeuo pipefail
# Run once per disposable, offline EL8 VM. Never provision the marker on a cluster.
mode=${1:?fresh, upgrade or mixed}
[[ $mode == fresh || $mode == upgrade || $mode == mixed ]]
[[ $EUID == 0 && $(hostname -s) == pbs-lab && -f /run/openpbs-disposable-vm ]]
systemd-detect-virt --vm
[[ $(ls /sys/class/net) == lo && ! -e /etc/pbs.conf && ! -e /opt/pbs && ! -e /var/spool/pbs ]]
[[ $(getent hosts pbs-lab | awk 'NR==1{print $1}') == 192.0.2.40 ]]
ip -4 addr show lo | grep -F '192.0.2.40/'
unset PBS_SERVER PBS_CONF_FILE PBS_HOME PBS_EXEC LD_LIBRARY_PATH
export PATH=/opt/pbs/bin:/opt/pbs/sbin:/usr/sbin:/usr/bin
cd "$(dirname "$0")/../.."
version=$(sed -n 's/^VERSION=//p' packaging/VERSION)
current=(artifacts/RPMS/x86_64/openpbs-{server,devel}-"$version"-*.rpm)
old=("${OFFICIAL:-/srv/official}"/openpbs-{server,devel}-23.06.06-0.x86_64.rpm)
lab=$(mktemp -d)
if [[ $mode == upgrade ]]; then
    rpm -ivh "${old[@]}"
else
    rpm -ivh "${current[@]}"
fi
useradd -m labjob
service_script=/etc/init.d/pbs
sed -i -e 's/^PBS_START_MOM=.*/PBS_START_MOM=1/' -e 's/^PBS_SERVER=.*/PBS_SERVER=pbs-lab/' /etc/pbs.conf
start() {
    "$service_script" start
    for i in {1..60}; do
        if qstat -B; then return 0; fi
        sleep 2
    done
    return 1
}
submit() {
    printf '%s\n' 'cd "$HOME"' 'sleep 2' 'echo done' |
        runuser -u labjob -- /opt/pbs/bin/qsub -q lab "$@"
}
start
qmgr -c 'set server job_history_enable=True'
qmgr -c 'set server job_history_duration=8760:00:00'
qmgr -c 'create queue lab queue_type=Execution,enabled=True,started=True'
if ! pbsnodes pbs-lab >/dev/null 2>&1; then qmgr -c 'create node pbs-lab'; fi
qmgr -c 'set node pbs-lab resources_available.ncpus=2'
qmgr -c 'set server scheduling=True'
pbsnodes -a
completed=$(submit -N 00123 -v EMPTY=)
for i in {1..90}; do
    if qstat -xf "$completed" | grep -q 'job_state = F'; then break; fi
    sleep 2
done
history() {
    qstat -xf "$completed" >"$lab/history"
    grep 'job_state = F' "$lab/history"
    grep 'Exit_status = 0' "$lab/history"
    grep -F ";E;$completed;" /var/spool/pbs/server_priv/accounting/*
    qstat -fQ lab
    pbsnodes -a
}
history
delete=$(submit -h)
qdel "$delete"
held=$(submit -h)
array=$(submit -h -J 1-3)
dep=$(submit -W "depend=afterok:$held")
qmgr -c 'set server scheduling=False'
queued=$(submit)
pbsnodes -o pbs-lab
"$service_script" stop
if [[ $mode == upgrade ]]; then
    cp -a /etc/pbs.conf "$lab/conf"
    tar --xattrs --acls --selinux -C /var/spool -cpf "$lab/home.tar" pbs
    rpm -Uvh --test "${current[@]}"
    rpm -Uvh "${current[@]}"
    diff -u "$lab/conf" /etc/pbs.conf
fi
start
history
qstat -xf -F json "$completed" | python3 -c 'import json,sys; j=next(iter(json.load(sys.stdin)["Jobs"].values())); assert j["Job_Name"]=="00123"'
qstat -f "$held" | grep 'job_state = H'
qstat -f "$queued" | grep 'job_state = Q'
qstat -f "$array"
qstat -f "$dep" | grep 'depend = '
pbsnodes -a | grep offline
pbsnodes -r pbs-lab
if [[ $mode == mixed ]]; then
    # Run extracted release-0 programs with their own libraries and configuration.
    mkdir "$lab/legacy"
    for role in client execution; do
        mkdir "$lab/legacy/$role"
        rpm2cpio "${OFFICIAL:-/srv/official}/openpbs-$role-23.06.06-0.x86_64.rpm" |
            (cd "$lab/legacy/$role" && cpio -idm --quiet './opt/pbs/*')
    done
    for role in client execution; do
        prefix="$lab/legacy/$role/opt/pbs"
        sed "s|^PBS_EXEC=.*|PBS_EXEC=$prefix|" /etc/pbs.conf >"$lab/$role.conf"
        legacy=(env PBS_CONF_FILE="$lab/$role.conf" LD_LIBRARY_PATH="$prefix/lib")
        "${legacy[@]}" "$prefix/bin/qstat" --version | grep 23.06.06
        "${legacy[@]}" "$prefix/bin/qstat" -xf "$completed"
    done
    "$service_script" stop
    sed -i 's/^PBS_START_MOM=.*/PBS_START_MOM=0/' /etc/pbs.conf
    start
    "${legacy[@]}" "$prefix/sbin/pbs_mom"
    for i in {1..45}; do
        if pbsnodes -a | grep -q 'version = 23.06.06'; then break; fi
        sleep 2
    done
    pbsnodes -a | grep 'version = 23.06.06'
fi
qmgr -c 'set server scheduling=True'
for i in {1..60}; do
    if qstat -xf "$queued" | grep -q 'job_state = F'; then break; fi
    sleep 2
done
qstat -xf "$queued" | grep 'Exit_status = 0'
if [[ $mode == fresh ]]; then
    running=$(printf 'sleep 180\n' | runuser -u labjob -- /opt/pbs/bin/qsub -q lab)
    for i in {1..45}; do
        if qstat -f "$running" | grep -q 'job_state = R'; then break; fi
        sleep 2
    done
    qstat -f "$running" | grep 'job_state = R'
    qterm -t quick
    for i in {1..45}; do
        if ! pgrep -x pbs_server.bin >/dev/null; then break; fi
        sleep 1
    done
    pbs_server
    sleep 10
    qstat -f "$running" | grep 'job_state = R'
    qdel "$running"
fi
if [[ $mode == upgrade ]]; then
    "$service_script" stop
    rpm -Uvh --oldpackage --test "${old[@]}"
    rpm -Uvh --oldpackage "${old[@]}"
    mv /var/spool/pbs "$lab/post-upgrade"
    tar --xattrs --acls --selinux -C /var/spool -xpf "$lab/home.tar"
    cp -a "$lab/conf" /etc/pbs.conf
    start
    qstat --version | grep 23.06.06
    history
fi
echo "PASS $mode. Retain the logs and discard the VM."
