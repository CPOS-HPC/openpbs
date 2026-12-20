#!/usr/bin/env bash
# Run from a clean checkout on a disposable Actions runner.
set -Eeuo pipefail
source packaging/VERSION
tag=$VERSION-$RELEASE
case "$EL" in
    8) rocky=8.10; image=8.10-20240528.0; sha=e56066c58606191e96184de9a9183a3af33c59bcbd8740d8b10ca054a7a89c14 ;;
    9) rocky=9; image=9.9-20261112.0; sha=4f88f4209de50813d8054ab97309e7169a580206a0c4ea04f375d36c4846d50e ;;
    10) rocky=10; image=10.3-20261112.0; sha=68eae06d402c8b19e7dca06e85bdc43a3476089afa3ee20d93d0d43cf9871e9e ;;
    *) exit 2 ;;
esac
[[ $PROFILE =~ ^(hardened|compat)$ && $FINGERPRINT =~ ^[A-F0-9]{40}$ && $SIGNED_ID =~ ^[0-9]+$ ]]
[[ $(git rev-parse HEAD) == "$GITHUB_SHA" ]]
root=$PWD
mkdir evidence
work=$(mktemp -d)
mkdir -p "$work/media/deps"
git archive HEAD src/hooks/cgroups packaging/tests/{vm,gpu,hook.sh} \
    packaging/examples/cgroups-v2/pbsjobsv2.service test/fw/ptl | tar -C "$work/media" -xf -
cp packaging/tests/vm/history{.sql,-count.sh} "$work/media/"
cp signed/assets/{INSTALL.md,RPM-GPG-KEY-openpbs.asc,SHA256SUMS,SHA256SUMS.asc,"openpbs-$tag.$PROFILE.el$EL.x86_64.zip"} "$work/media/"
printf '%s\n' "$EL" "$PROFILE" "$tag" "$FINGERPRINT" > "$work/media/target"
# Docker only resolves the signed distribution dependencies. Guests have no NIC.
ENGINE=docker ROCKY_VERSION="$rocky" bash packaging/scripts/builddeps.sh base
docker run --rm -i -v "$work/media/deps:/out" "localhost/openpbs-base:$rocky" bash -seu <<'DEPS'
dnf -y install createrepo_c
el=$(rpm -E %rhel)
cp "/etc/pki/rpm-gpg/RPM-GPG-KEY-EPEL-$el" /out/epel
if [[ $el == 8 ]]; then
    cp /etc/pki/rpm-gpg/RPM-GPG-KEY-rockyofficial /out/rocky
else
    cp "/etc/pki/rpm-gpg/RPM-GPG-KEY-Rocky-$el" /out/rocky
fi
packages=(libpciaccess numactl-libs cjson chkconfig postgresql-server postgresql-contrib
    postfix hostname hwloc-libs 'libpq.so.5()(64bit)' libical libedit python3 tcl tk
    libXft libSM libICE libstdc++ ncurses-libs shadow-utils util-linux binutils
    findutils procps-ng tar gzip cpio diffutils time iproute gnupg2 grubby which
    python3-setuptools openssl-libs libX11 libXt perl-interpreter)
if [[ $el != 8 ]]; then packages+=(python3-psutil); fi
if [[ $el == 10 ]]; then packages+=(python-unversioned-command); fi
printf '%s\n' "${packages[@]}" > /out/runtime
mkdir /out/repo
dnf -y --setopt=install_weak_deps=False download --resolve --alldeps \
    --arch=x86_64,noarch --destdir=/out/repo "${packages[@]}"
createrepo_c /out/repo
DEPS
cd "$work"
url="https://download.rockylinux.org/pub/rocky/$EL/images/x86_64/Rocky-$EL-GenericCloud-Base-$image.x86_64.qcow2"
curl -fLsS --retry 4 --speed-limit 100000 --speed-time 45 --max-time 600 -o cloud.qcow2 "$url"
echo "$sha  cloud.qcow2" | sha256sum -c -
echo "$sha  $url" > "$root/evidence/image.sha256"
chmod 400 cloud.qcow2
bash "$root/packaging/tests/vm/seed.sh"
genisoimage -quiet -R -J -V cidata -o seed.iso seed
genisoimage -quiet -R -iso-level 3 -V OPENPBSLAB -o lab.iso media
python3 -B "$root/packaging/tests/vm/release/launch.py" "$root/evidence"
cd "$root"
python3 -B packaging/scripts/vm_report.py --cell "$EL" "$PROFILE"
