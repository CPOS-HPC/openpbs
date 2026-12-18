#!/usr/bin/env bash
# Disposable pair only. Leave the remote MoM and its running job untouched.
set -Eeuo pipefail
umask 077
[[ $(systemd-detect-virt --vm) == qemu && -f /run/openpbs-disposable-vm ]]
[[ $(hostname -s) == pbs-lab && -z $(ip route show default) && $(ls /sys/class/net | wc -l) == 2 ]]
grep -Fxq '52:54:00:ab:cd:40' /sys/class/net/*/address
grep -Fxq PBS_START_MOM=0 /etc/pbs.conf
[[ -s /root/ptl-before.json && ! -L /var/spool/pbs && ! -L /opt/pbs ]]
cd /root
case ${1:?} in
    upgrade)
        [[ ! -e controller.tar && ! -e controller.sha256 ]]
        rpm -q openpbs-server-23.06.06-0
        args=(-Uv /lab/new/openpbs-{server,devel}-26*.rpm)
        ;;
    restore)
        [[ ! -e /var/spool/pbs.candidate && ! -e /opt/pbs.candidate ]]
        sha256sum -c controller.sha256
        rpm -q openpbs-server | grep '^openpbs-server-26'
        args=(-Uv --oldpackage /lab/old/openpbs-{server,devel}-23*.rpm)
        ;;
    *) exit 2 ;;
esac
systemctl stop pbs
bash /lab/db.sh preflight
rpm --test "${args[@]}"
if [[ $1 == upgrade ]]; then
    tar --selinux --acls --xattrs -cpf controller.tar -C / etc/pbs.conf var/spool/pbs opt/pbs
    sha256sum controller.tar >controller.sha256
fi
rpm "${args[@]}" 2>&1 | tee /tmp/lab-transaction
if grep -Eqi 'scriptlet (failed|failure)' /tmp/lab-transaction; then exit 1; fi
if [[ $1 == restore ]]; then
    mv /var/spool/pbs /var/spool/pbs.candidate
    mv /opt/pbs /opt/pbs.candidate
    mv /etc/pbs.conf /root/pbs.conf.candidate
    tar --selinux --acls --xattrs -xpf controller.tar -C /
    tar --compare -f controller.tar -C /
    bash /lab/db.sh preflight
fi
systemctl daemon-reload
systemctl start pbs
rpm -q openpbs-server openpbs-devel
echo "PASS controller $1"
