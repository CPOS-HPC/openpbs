#!/usr/bin/env bash
set -Eeuo pipefail
[[ $(systemd-detect-virt --vm) == qemu && -f /run/openpbs-disposable-vm ]]
[[ -z $(ip route show default) && $(ls /sys/class/net | wc -l) == 2 ]]
rpm_checked() {
    rpm "$@" 2>&1 | tee /tmp/mixed-rpm
    if grep -qi "scriptlet failed" /tmp/mixed-rpm; then exit 1; fi
}
export PATH=/opt/pbs/bin:/opt/pbs/sbin:/usr/sbin:/usr/bin
case "$1" in
    controller)
        [[ $(hostname -s) == pbs-lab && ! -e /etc/pbs.conf ]]
        version=${2:-new}
        [[ $version == old || $version == new ]]
        rpm_checked -iv /lab/"$version"/openpbs-{server,devel}-[0-9]*.rpm
        sed -i -e 's/^PBS_SERVER=.*/PBS_SERVER=pbs-lab/' -e 's/^PBS_START_MOM=.*/PBS_START_MOM=0/' /etc/pbs.conf
        systemctl daemon-reload
        systemctl start pbs
        qstat -B
        # Both disposable machines assign labjob UID 1000.
        [[ $(id -u labjob) == 1000 ]]
        qmgr -c "set server flatuid=True"
        qmgr -c 'set server job_history_enable=True'
        qmgr -c "set server job_history_duration=8760:00:00"
        qmgr -c 'create queue lab queue_type=Execution,enabled=True,started=True'
        qmgr -c 'create node pbs-peer'
        qmgr -c 'set server scheduling=True'
        ;;
    old|new)
        [[ $(hostname -s) == pbs-peer ]]
        if [[ $1 == new ]]; then systemctl stop pbs; fi
        rpm_checked -Uv /lab/"$1"/openpbs-execution-*.rpm
        sed -i 's/^PBS_SERVER=.*/PBS_SERVER=pbs-lab/' /etc/pbs.conf
        systemctl daemon-reload
        systemctl start pbs
        rpm -q openpbs-execution
        ;;
    submit)
        [[ $(hostname -s) == pbs-peer ]]
        [[ $(id -u labjob) == 1000 ]]
        qstat --version
        qstat -Bf | grep pbs_version
        pbsnodes -av
        id=$(echo hostname | runuser -u labjob -- bash -c 'cd "$HOME"; exec /opt/pbs/bin/qsub -q lab -k oe')
        echo "$id"
        for i in {1..90}; do
            if qstat -xf "$id" >/tmp/job && grep -F 'job_state = F' /tmp/job; then break; fi
            sleep 2
        done
        grep -F 'exec_host = pbs-peer' /tmp/job
        grep -F 'Exit_status = 0' /tmp/job
        ;;
    *) exit 2 ;;
esac
echo "PASS mixed $*"
