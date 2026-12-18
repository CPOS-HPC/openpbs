#!/usr/bin/env bash
# Disposable, single-node history fixture. Never resume scheduling here.
set -Eeuo pipefail
[[ $(systemd-detect-virt --vm) == qemu && $(ls /sys/class/net) == lo ]]
[[ $(hostname -s) == pbs-lab && -f /run/openpbs-disposable-vm && -s /root/queued.id ]]
export PATH=/opt/pbs/bin:/opt/pbs/sbin:/usr/sbin:/usr/bin
grep -Fxq PBS_SERVER=pbs-lab /etc/pbs.conf
[[ -z ${PBS_DEFAULT:-} && -z ${PBS_CONF_FILE:-} ]]
case ${1:-} in
    check|reapply) ;;
    *) exit 2 ;;
esac
check_dispatch() {
    qstat -Bf | grep -E '^ +scheduling = False$'
    qstat -f "$(cat /root/queued.id)" | grep -E '^ +job_state = Q$'
}
node_state() {
    pbsnodes -av | awk '
        /^[^[:space:]]/ {nodes++; if ($0 != "pbs-lab") bad=1}
        $1 == "state" && $2 == "=" {states++; print $3}
        END {if (nodes != 1 || states != 1 || bad) exit 1}'
}
check_dispatch
state=$(node_state)
if [[ $state == free ]]; then
    echo "Mismatch: expected offline, observed free. Keep dispatch disabled." >&2
    [[ $1 == reapply ]] || exit 3
    pbsnodes -o pbs-lab
fi
[[ $(node_state) == offline ]]
check_dispatch
echo "PASS offline inventory, queue and dispatch gate"
