#!/usr/bin/env bash
set -Eeuo pipefail
[[ $(systemd-detect-virt --vm) == qemu && -f /run/openpbs-disposable-vm ]]
[[ $(hostname -s) == pbs-peer && -z $(ip route show default) ]]
rpm_checked() {
    rpm "$@" 2>&1 | tee /tmp/client-rpm
    if grep -qi "scriptlet failed" /tmp/client-rpm; then exit 1; fi
}
export PATH=/opt/pbs/bin:/opt/pbs/sbin:/usr/sbin:/usr/bin
case "$1" in
    old)
        systemctl stop pbs
        rpm -e openpbs-execution
        mv /etc/pbs.conf /root/pbs.conf.execution
        rpm_checked -iv /lab/old/openpbs-client-*.rpm ;;
    new) rpm_checked -Uv /lab/new/openpbs-client-*.rpm ;;
    *) exit 2 ;;
esac
sed -i 's/^PBS_SERVER=.*/PBS_SERVER=pbs-lab/' /etc/pbs.conf
rpm -q openpbs-client
qstat --version
qstat -Bf | grep pbs_version
as_job() { runuser -u labjob -- bash -c 'cd "$HOME"; exec "$@"' bash "$@"; }
id=$(echo hostname | as_job /opt/pbs/bin/qsub -q lab -h)
echo "$id"
as_job /opt/pbs/bin/qstat -f "$id" | grep 'job_state = H'
as_job /opt/pbs/bin/qdel "$id"
qstat -xf "$id" | grep 'job_state = F'
echo "PASS client $1"
