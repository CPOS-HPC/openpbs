#!/usr/bin/env bash
# Disposable, CPU-only guests. Never enable a controller on the host root.
set -Eeuo pipefail
[[ $EUID == 0 && $(systemd-detect-virt --vm) =~ ^(qemu|kvm)$ ]]
[[ $(ls /sys/class/net) == lo && -f /run/openpbs-disposable-vm ]]
[[ $(hostname -s) == pbs-lab && $(stat -fc %T /sys/fs/cgroup) == cgroup2fs ]]
[[ $(getenforce) == Enforcing ]]
cat /etc/rocky-release
uname -r
systemctl --version | head -1
unit=pbsprobe.service
base=/sys/fs/cgroup/system.slice/$unit
[[ ! -e $base ]]
systemd-run --unit="$unit" -p Delegate=yes -p CPUAccounting=yes -p MemoryAccounting=yes /bin/sleep infinity
trap 'systemctl stop "$unit"' EXIT
cd "$base"
cat cgroup.controllers
mkdir manager
pid=$(systemctl show "$unit" -p MainPID --value)
[[ $pid =~ ^[1-9][0-9]*$ && $(cat cgroup.procs) == "$pid" ]]
echo "$pid" >manager/cgroup.procs
echo '+memory +cpu +cpuset' >cgroup.subtree_control
mkdir payload
cd payload
echo '50000 100000' >cpu.max
echo 67108864 >memory.max
echo 0 >memory.swap.max
cpu=$(cut -d, -f1 cpuset.cpus.effective | cut -d- -f1)
echo "$cpu" >cpuset.cpus
(
    echo "$BASHPID" >cgroup.procs
    grep -Fx "0::/system.slice/$unit/payload" /proc/self/cgroup
    [[ $(cat cpu.max) == '50000 100000' && $(cat memory.max) == 67108864 ]]
    [[ $(cat memory.swap.max) == 0 && $(cat cpuset.cpus.effective) == "$cpu" ]]
    [[ $(awk '/^Cpus_allowed_list:/ {print $2}' /proc/self/status) == "$cpu" ]]
)
cd ..
rmdir payload
cd /
echo 'PASS unified CPU, cpuset, memory, swap, process placement and cleanup'
