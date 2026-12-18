#!/usr/bin/env bash
set -Eeuo pipefail
[[ $(systemd-detect-virt --vm) == qemu && $(ls /sys/class/net) == lo && -f /run/openpbs-disposable-vm ]]
[[ $(hostname -s) == pbs-lab && -f /root/seed.id ]]
source /lab/history-count.sh
export PATH=/opt/pbs/bin:/opt/pbs/sbin:/usr/sbin:/usr/bin
cd /root
date -u
rpm -q openpbs-server openpbs-devel
sha256sum /etc/pbs.conf
cmp /root/original.conf /etc/pbs.conf
ps -C pbs_server.bin,pbs_sched,pbs_mom -o comm,pid,etime,rss,pcpu
grep -E '^Vm(HWM|RSS)' /proc/"$(pgrep -xo pbs_server.bin)"/status
grep -E 'Server pid = .* ready|scheduler connected|Recovered queue' /var/spool/pbs/server_logs/* | tail -10
qstat -Bf | grep -E 'pbs_version|job_history|scheduling|state_count'
qstat -tf "$(cat array.id)" | grep -E 'Job Id:|job_state ='
qstat -f "$(cat dep.id)" | grep -F "depend = afterok:$(cat held.id)"
pbsnodes -av | grep -E 'pbs_version|state ='
for n in 1000001 1000365 "$history_last"; do
    qstat -xf "$n" > /tmp/history
    grep -F "Job_Name = hist$((n-1000000))" /tmp/history
    grep 'Exit_status = 0' /tmp/history
done
if [[ $1 == write ]]; then
    [[ ! -e post.id ]]
    echo hostname | runuser -u labjob -- bash -c 'cd "$HOME"; exec /opt/pbs/bin/qsub -q lab -h -N postupgrade' >post.id
fi
if [[ $1 == write || $1 == read ]]; then
    qstat -xf "$(cat post.id)" > /tmp/post
    grep -F 'Job_Name = postupgrade' /tmp/post
    grep -F 'job_state = H' /tmp/post
    cat post.id
fi
echo "PASS verify $1"
