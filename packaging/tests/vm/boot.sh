#!/usr/bin/env bash
set -Eeuo pipefail
# Only run inside a disposable guest created by the NoCloud seed.
[[ $(systemd-detect-virt --vm) =~ ^(qemu|kvm)$ ]]
exec </dev/ttyS1 >/dev/ttyS1 2>&1
stty raw -echo
export PATH=/opt/pbs/bin:/opt/pbs/sbin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin
echo "LAB_BOOT $(cat /etc/rocky-release) $(uname -r) $(getenforce)"
ip link set lo up
interfaces=$(ls /sys/class/net | grep -vx lo || true)
if [[ -z $interfaces ]]; then
    hostnamectl set-hostname pbs-lab
    ip -4 addr replace 192.0.2.40/32 dev lo
else
    [[ $interfaces != *$'\n'* ]]
    case $(cat /sys/class/net/"$interfaces"/address) in
        52:54:00:ab:cd:40) host=pbs-lab; suffix=40 ;;
        52:54:00:ab:cd:41) host=pbs-peer; suffix=41 ;;
        *) exit 1 ;;
    esac
    hostnamectl set-hostname "$host"
    nmcli device set "$interfaces" managed no
    ip link set "$interfaces" up
    ip addr replace "192.0.2.$suffix/24" dev "$interfaces"
fi
[[ -z $(ip route show default) ]]
printf '127.0.0.1 localhost localhost.localdomain\n192.0.2.40 pbs-lab.lab.invalid pbs-lab\n192.0.2.41 pbs-peer.lab.invalid pbs-peer\n' >/etc/hosts
ip -br addr | cat
mkdir -p /lab
mount -o ro,nodev,nosuid -L OPENPBSLAB /lab
touch /run/openpbs-disposable-vm
cd /root
echo LAB_READY
# Serial input comes only from the private local FIFO. No SSH or TCP listeners.
while IFS= read -r line; do
    if bash -c "$line" </dev/null; then echo LAB_RC=0; else echo "LAB_RC=$?"; fi
done
