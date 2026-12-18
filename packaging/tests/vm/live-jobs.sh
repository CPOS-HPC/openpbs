#!/usr/bin/env bash
# Seed the two-guest regression. The separate MoM stays up throughout rollback.
set -Eeuo pipefail
[[ $(systemd-detect-virt --vm) == qemu && -f /run/openpbs-disposable-vm ]]
[[ $(hostname -s) == pbs-lab && -z $(ip route show default) && $(ls /sys/class/net | wc -l) == 2 ]]
export PATH=/opt/pbs/bin:/opt/pbs/sbin:/usr/sbin:/usr/bin
cd /root
submit() {
    local seconds=$1
    shift
    printf 'sleep %d\n' "$seconds" | runuser -u labjob -- bash -c \
        'cd "$HOME"; exec /opt/pbs/bin/qsub -q lab -k oe "$@"' bash "$@"
}
wait_for() {
    for i in {1..90}; do
        if qstat -xf "$(cat "$1.id")" >/tmp/live-job && grep -qF "job_state = $2" /tmp/live-job; then
            return 0
        fi
        sleep 2
    done
    echo "Timeout waiting for $1 to enter $2" >&2
    exit 1
}
case ${1:?} in
    seed)
        [[ ! -e seed.id && ! -e running.id ]]
        qmgr -c 'set node pbs-peer resources_available.ncpus=2'
        submit 1 -N completed >seed.id
        wait_for seed F
        grep -F 'Exit_status = 0' /tmp/live-job
        submit 1 -N deleted -h >deleted.id
        qdel "$(cat deleted.id)"
        wait_for deleted F
        submit 7200 -N persistent >running.id
        wait_for running R
        qmgr -c 'set server scheduling=False'
        submit 2 -N pending >queued.id
        wait_for queued Q
        submit 1 -N heldarray -h -J 1-3 >array.id
        wait_for array H
        ;;
    finish)
        qdel "$(cat running.id)"
        wait_for running F
        qmgr -c 'set server scheduling=True'
        wait_for queued F
        grep -F 'Exit_status = 0' /tmp/live-job
        ;;
    *) exit 2 ;;
esac
echo "PASS live jobs $1"
