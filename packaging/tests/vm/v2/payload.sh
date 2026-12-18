#!/usr/bin/env bash
# Guest only. Use a fresh writable overlay of the stopped EL8 lab disk.
set -Eeuo pipefail
[[ $EUID == 0 && $(systemd-detect-virt --vm) == qemu ]]
[[ $(ls /sys/class/net) == lo && -f /run/openpbs-disposable-vm ]]
[[ $(hostname -s) == pbs-lab && $(getenforce) == Enforcing ]]
[[ $(stat -fc %T /sys/fs/cgroup) == cgroup2fs && -b /dev/vdb5 ]]
[[ $(findmnt -n -o SOURCE /) == /dev/vda* ]]
root=/srv/rocky8
[[ ! -e $root ]]
systemctl is-active pbsjobsv2.service
for key in cpu cpuset memory; do
    grep -qw "$key" /sys/fs/cgroup/system.slice/pbsjobsv2.service/cgroup.subtree_control
done
mkdir "$root"
mount /dev/vdb5 "$root"
grep -Fxq PBS_SERVER=pbs-lab "$root/etc/pbs.conf"
for fs in /proc /dev /sys; do
    mount --rbind "$fs" "$root$fs"
    mount --make-rslave "$root$fs"
done
mount -t tmpfs tmpfs "$root/run"
mkdir -p "$root"/run/{lock/subsys,postgresql}
touch "$root/run/openpbs-disposable-vm"
# Only in these disposable guests. Do not turn off SELinux.
semanage port -a -t postgresql_port_t -p tcp 15007
chcon -R -t postgresql_db_t "$root/var/spool/pbs/datastore"
chcon -t postgresql_var_run_t "$root/run/postgresql"
chroot "$root" /bin/bash -ec '
    cd /tmp
    chown postgres:postgres /run/postgresql
    rpm -q openpbs-server
    runuser -u postgres -- /usr/bin/pg_ctl -D /var/spool/pbs/datastore \
        -o "-p 15007" -l /var/lib/pgsql/v2-test.log -w start
    /opt/pbs/libexec/pbs_init.d start
    for i in {1..90}; do
        if /opt/pbs/bin/qstat -B >/dev/null 2>&1; then break; fi
        sleep 1
    done
    /opt/pbs/bin/qstat -B
    for hook in pbs_cgroups pbs_cgroups_v2; do
        /opt/pbs/bin/qmgr -c "list hook $hook" | grep "enabled = false"
    done
'
echo 'PASS EL8 payload start with both hooks disabled'
