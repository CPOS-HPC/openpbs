#!/usr/bin/env bash
set -Eeuo pipefail
[[ $(systemd-detect-virt --vm) =~ ^(qemu|kvm)$ && $(ls /sys/class/net) == lo && -f /run/openpbs-disposable-vm ]]
[[ $(hostname -s) == pbs-lab && -f /lab/history.sql ]]
source /lab/history-count.sh
export PATH=/opt/pbs/bin:/opt/pbs/sbin:/usr/sbin:/usr/bin
cd /root
trap 'echo "FAIL $* line $LINENO"; journalctl -u pbs -n 12 --no-pager; exit 1' ERR
new=("${LAB_RPM_DIR:-/lab/new}"/openpbs-{server,devel}-[0-9]*.rpm)
old=(/lab/old/openpbs-{server,devel}-23*.rpm)
start() {
    date -u
    systemctl start pbs
    for i in {1..600}; do
        if qstat -B >/tmp/server 2>/dev/null; then break; fi
        sleep 2
    done
    qstat -B
    qstat --version
    cat /var/spool/pbs/pbs_version
    date -u
}
submit() {
    printf 'cd "$HOME"\nsleep %d\necho complete\n' "${duration:-2}" |
        runuser -u labjob -- bash -c 'cd "$HOME"; exec /opt/pbs/bin/qsub -q lab -j oe "$@"' bash "$@"
}
state() {
    for i in {1..90}; do
        if qstat -xf "$1" > /tmp/check 2>/dev/null && grep -F "job_state = $2" /tmp/check; then
            echo "OK job=$1 state=$2"; return 0
        fi
        sleep 2
    done
    cat /tmp/check; return 1
}
case "$1" in
    install)
        [[ ! -e /opt/pbs && ! -e /etc/pbs.conf ]]
        if [[ $2 == old ]]; then packages=("${old[@]}"); else packages=("${new[@]}"); fi
        rpm -iv --test "${packages[@]}"
        rpm -iv "${packages[@]}" 2>&1 | tee /tmp/lab-install
        if grep -qi "scriptlet failed" /tmp/lab-install; then exit 1; fi
        sed -i -e 's/^PBS_START_MOM=.*/PBS_START_MOM=1/' -e 's/^PBS_SERVER=.*/PBS_SERVER=pbs-lab/' /etc/pbs.conf
        cat /etc/pbs.conf
        systemctl daemon-reload
        start
        ;;
    jobs)
        qmgr -c 'set server job_history_enable=True'
        qmgr -c 'set server job_history_duration=8760:00:00'
        qmgr -c 'create queue lab queue_type=Execution,enabled=True,started=True'
        if ! pbsnodes pbs-lab >/dev/null 2>&1; then qmgr -c 'create node pbs-lab'; fi
        qmgr -c 'set node pbs-lab resources_available.ncpus=2'
        qmgr -c 'set server scheduling=True'
        pbsnodes -a
        for i in {1..120}; do
            if pbsnodes -av > /tmp/lab-node && grep -q 'state = free' /tmp/lab-node; then break; fi
            sleep 1
        done
        grep 'state = free' /tmp/lab-node
        echo 'PASS node ready before first job'
        submit -N 00123 >seed.id
        state "$(cat seed.id)" F
        grep 'Exit_status = 0' /tmp/check
        grep -F ";E;$(cat seed.id);" /var/spool/pbs/server_priv/accounting/*
        submit -h >deleted.id
        qdel "$(cat deleted.id)"
        state "$(cat deleted.id)" F
        qstat -xf "$(cat deleted.id)" | grep -E 'job_state|Exit_status|comment'
        ;;
    workload)
        submit -h >held.id
        submit -h -J 1-3 >array.id
        submit -W "depend=afterok:$(cat held.id)" >dep.id
        qmgr -c 'set server scheduling=False'
        submit >queued.id
        pbsnodes -o pbs-lab
        pbsnodes -av | grep -E "state = .*offline"
        qstat -t
        cp /etc/pbs.conf /root/original.conf
        ;;
    check)
        qstat -Bf | grep -E 'job_history|pbs_version|state_count|scheduling'
        qstat -Qf lab | grep -E 'queue_type|enabled|started|total_jobs'
        state "$(cat seed.id)" F
        grep 'Exit_status = 0' /tmp/check
        state "$(cat held.id)" H
        state "$(cat queued.id)" Q
        state "$(cat array.id)" H
        qstat -tf "$(cat array.id)" > /tmp/array
        grep -E "Job Id:|job_state =" /tmp/array
        [[ $(grep -c 'job_state = Q' /tmp/array) == 3 ]]
        state "$(cat dep.id)" H
        qstat -f "$(cat dep.id)" | grep -F "depend = afterok:$(cat held.id)"
        grep -F ";E;$(cat seed.id);" /var/spool/pbs/server_priv/accounting/*
        diff -u /root/original.conf /etc/pbs.conf
        pbsnodes -av > /tmp/nodes
        cat /tmp/nodes
        grep -E 'state = .*offline' /tmp/nodes
        ;;
    population)
        qselect -x -s F > /root/finished
        awk -F. -v expected="$history_count" -v last="$history_last" '$1 ~ /^1[0-9]{6}$/ {if ($1<1000001 || $1>last || seen[$1]++) bad++; n++} END {print "SYNTHETIC",n,"invalid",bad+0; exit(n!=expected || bad!=0)}' /root/finished
        for n in 1000001 1000365 "$history_last"; do
            state "$n" F
            grep -E 'Job_Name|Exit_status|obittime' /tmp/check
        done
        ;;
    run)
        pbsnodes -r pbs-lab
        qmgr -c 'set server scheduling=True'
        state "$(cat queued.id)" F
        grep 'Exit_status = 0' /tmp/check
        ;;
    running)
        duration=600 submit >running.id
        state "$(cat running.id)" R
        for i in {1..60}; do
            qstat -xf "$(cat running.id)" > /tmp/check
            if grep -E 'session_id = [1-9]' /tmp/check > /root/session.before; then break; fi
            sleep 1
        done
        test -s /root/session.before
        cat /root/session.before
        pgrep -x pbs_mom > /root/mom.before
        pgrep -x pbs_server.bin > /root/server.before
        qterm -t quick
        for i in {1..90}; do if ! pgrep -x pbs_server.bin >/dev/null; then break; fi; sleep 1; done
        if pgrep -x pbs_server.bin; then exit 1; fi
        systemd-run --unit=lab-restart --property=Type=forking --property=GuessMainPID=no /opt/pbs/libexec/pbs_init.d start
        state "$(cat running.id)" R
        grep 'session_id' /tmp/check | diff - /root/session.before
        pgrep -x pbs_mom | diff - /root/mom.before
        [[ $(pgrep -x pbs_server.bin) != $(cat /root/server.before) ]]
        qdel "$(cat running.id)"
        state "$(cat running.id)" F
        submit >after.id
        state "$(cat after.id)" F
        grep 'Exit_status = 0' /tmp/check
        ;;
    up|down)
        [[ ! -f /var/spool/pbs/datastore/postmaster.pid ]]
        bash /lab/db.sh preflight
        if [[ $1 == up ]]; then args=(-Uv "${new[@]}"); else args=(-Uv --oldpackage "${old[@]}"); fi
        rpm --test "${args[@]}"
        rpm "${args[@]}" 2>&1 | tee /tmp/lab-transaction
        if grep -qi "scriptlet failed" /tmp/lab-transaction; then exit 1; fi
        systemctl daemon-reload
        diff -u /root/original.conf /etc/pbs.conf
        start
        ;;
    start) start ;;
    stop) systemctl stop pbs; test ! -e /var/spool/pbs/datastore/postmaster.pid ;;
    *) exit 2 ;;
esac
echo "PASS $*"
