#!/usr/bin/env bash
set -Eeuo pipefail
[[ $(systemd-detect-virt --vm) == qemu && $(ls /sys/class/net) == lo && -f /run/openpbs-disposable-vm ]]
[[ ! -e /opt/pbs && ! -e /etc/pbs.conf && ! -e /var/spool/pbs ]]
[[ $(cat /etc/rocky-release) == "Rocky Linux release 8.10 "* ]]
rpm --import /lab/RPM-GPG-KEY-{EPEL-8,rockyofficial}
dnf -y --disablerepo='*' --repofrompath=offline,file:///lab/repo --enablerepo=offline \
    --setopt=offline.gpgcheck=1 --setopt=offline.module_hotfixes=1 --setopt=install_weak_deps=False \
    install libpciaccess cjson chkconfig hostname hwloc-libs libedit libical postgresql-server postgresql-contrib postfix \
    tcl tk libXft libICE libSM libstdc++ python3 ncurses-libs binutils procps-ng iproute shadow-utils \
    util-linux gzip tar cpio diffutils time
rpm -q postgresql-server postgresql-contrib glibc rocky-release
rpm -q --qf '%{VERSION}\n' postgresql-server | grep -Fx 10.23
useradd -m labjob
touch /etc/cloud/cloud-init.disabled
systemctl mask --now sshd.service sshd-keygen.target
echo LAB_PROVISIONED
