#!/usr/bin/env bash
# Install the shipped hook only on a disposable, loopback-only Rocky guest.
set -Eeuo pipefail
[[ $(systemd-detect-virt --vm) =~ ^(qemu|kvm)$ && -f /run/openpbs-disposable-vm ]]
[[ $(hostname -s) == pbs-lab && $(ls /sys/class/net) == lo && -f /root/seed.id ]]
[[ -d /sys/fs/cgroup/memory && -d /sys/fs/cgroup/devices ]]
export PATH=/opt/pbs/bin:/opt/pbs/sbin:/usr/sbin:/usr/bin
hooks=/opt/pbs/lib/python/altair/pbs_hooks
cd /root
case ${1:?} in
    configure)
        qmgr -c 'create resource ngpus type=long,flag=nh'
        qmgr -c 'create resource nmics type=long,flag=nh'
        sed -i '/^resources:/s/"[[:space:]]*$/,ngpus,nmics"/' /var/spool/pbs/sched_priv/sched_config
        grep '^resources:.*ngpus' /var/spool/pbs/sched_priv/sched_config
        qmgr -c "set hook pbs_cgroups alarm=120,freq=30"
        qmgr -c "import hook pbs_cgroups application/x-python default $hooks/pbs_cgroups.PY"
        ;;
    bad-device|reset)
        [[ -f /root/lab-cgroups.json ]]
        ;;
    *) exit 2 ;;
esac
python3 - "$hooks/pbs_cgroups.CF" "$1" <<'PY'
import json
import sys
with open(sys.argv[1]) as f:
    config = json.load(f)
config['discover_gpus'] = False
config['manage_rlimit_as'] = False
config['online_offlined_nodes'] = False
for name, settings in config['cgroup'].items():
    settings['enabled'] = name in ('memory', 'devices')
config['cgroup']['memory'].update(reserve_amount='512MB', reserve_percent=0)
devices = config['cgroup']['devices']
devices['allow'] = ['b *:* rwm', 'c 1:* rwm', 'c 5:* rwm', 'c 136:* rwm']
if sys.argv[2] == 'bad-device':
    devices['allow'].append('invalid-device-rule')
with open('/root/lab-cgroups.json', 'w') as f:
    json.dump(config, f)
PY
qmgr -c 'import hook pbs_cgroups application/x-config default /root/lab-cgroups.json'
if [[ $1 == configure ]]; then
    qmgr -c 'set hook pbs_cgroups enabled=true'
fi
for i in {1..60}; do
    if cmp -s lab-cgroups.json /var/spool/pbs/mom_priv/hooks/pbs_cgroups.CF; then break; fi
    sleep 1
done
cmp lab-cgroups.json /var/spool/pbs/mom_priv/hooks/pbs_cgroups.CF
if [[ $1 == configure ]]; then
    systemctl restart pbs
    for i in {1..60}; do
        if pbsnodes -av | grep -q "state = free"; then break; fi
        sleep 2
    done
    pbsnodes -av | grep -F "state = free"
fi
pbsnodes -av | grep -E 'state =|resources_available.mem =|resources_available.ngpus ='
echo "PASS cgroups $1"
