#!/usr/bin/env bash
set -Eeuo pipefail
# Run inside the private work directory containing the verified image and ISO.
umask 077
name=${1:?guest name}
parent=${2:-base}
[[ $name =~ ^[a-z]+$ && $parent =~ ^[a-z]+$ && $name != "$parent" ]]
[[ ! -e $name.qcow2 && -f $parent.qcow2 ]]
network=(-nic none)
cpu=Nehalem
video=()
case ${ROCKY_MAJOR:-8} in
    8) ;;
    9) video=(-device VGA) ;;
    10) video=(-device VGA); cpu=max ;;
    *) echo 'Expected ROCKY_MAJOR=8, 9 or 10' >&2; exit 2 ;;
esac
qbuild/qemu-img create -q -f qcow2 -b "$parent.qcow2" -F qcow2 "$name.qcow2" 30G
mkfifo "$name.in"
if [[ $name == controller || $name == peer ]]; then
    [[ ${3:-} =~ ^[0-9]+$ && -S /proc/self/fd/$3 ]]
    mac=40
    if [[ $name == peer ]]; then mac=41; fi
    network=(-netdev "socket,id=pair,fd=$3" -device "virtio-net-pci,netdev=pair,mac=52:54:00:ab:cd:$mac")
fi
exec qbuild/qemu-system-x86_64 -L qemu-7.2.0/pc-bios -nodefaults -no-user-config \
    -machine pc -accel tcg,thread=multi,tb-size=512 -cpu "$cpu" "${video[@]}" -device virtio-rng-pci -smp 4 -m "${LAB_MEMORY_MIB:-12288}" \
    -display none -monitor none "${network[@]}" -no-reboot -name "openpbs-$name" \
    -drive "file=$name.qcow2,if=virtio,format=qcow2,cache=writeback" \
    -drive file=seed.iso,format=raw,media=cdrom,readonly=on,index=2 \
    -drive file=lab.iso,format=raw,media=cdrom,readonly=on,index=3 \
    -serial "file:$name.boot" -serial stdio <>"$name.in" >"$name.log" 2>"$name.err"
