#!/usr/bin/env bash
set -Eeuo pipefail
# Single-ID Rocky 8 login node fallback. Only rpmbuild and its private
# dependency transaction run here. Never expose host /opt, /var or /etc.
work=$PWD/artifacts
if [[ ${PROFILE:-} == official || ${PROFILE:-} == compat ]]; then work+=/compat; fi
[[ $EUID != 0 && -f $work/.openpbs-build && ! -L artifacts && ! -L $work ]]
tmp=$(mktemp -d /tmp/openpbs-build.XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
mkdir -p "$tmp"/{etc,db,doc,licenses}
cp -a --no-preserve=ownership /usr/{include,lib64,share/libtool} "$tmp/"
find "$tmp" -type d ! -perm -u+w -exec chmod u+w {} +
cp -a --no-preserve=ownership /etc/{alternatives,os-release,rocky-release,redhat-release,ld.so.conf,nsswitch.conf,rpm,crypto-policies} "$tmp/etc/"
printf 'root:x:0:0:root:/root:/bin/bash\n' >"$tmp/etc/passwd"
printf 'root:x:0:\n' >"$tmp/etc/group"
echo '127.0.0.1 localhost pbs-build' >"$tmp/etc/hosts"
# EL8 Berkeley DB. Do this only on a quiescent RPM database.
cp /var/lib/rpm/[A-Z]* "$tmp/db/"
pkg=libtool-ltdl-devel-2.4.6-25.el8.x86_64.rpm
if [[ -n ${LTDL_RPM:-} ]]; then
    cp "$LTDL_RPM" "$tmp/$pkg"
else
    curl -fLsS --proto '=https' --proto-redir '=https' \
        "https://dl.rockylinux.org/pub/rocky/8/AppStream/x86_64/os/Packages/l/$pkg" -o "$tmp/$pkg"
fi
rpm -Kv "$tmp/$pkg" | tee "$tmp/signature"
grep -qi 'RSA/SHA256 Signature, key ID 6d745a60: OK' "$tmp/signature"
[[ $(rpm -qp --qf '%{NAME}-%{VERSION}-%{RELEASE}.%{ARCH}.rpm' "$tmp/$pkg") == "$pkg" ]]
env -i PATH=/usr/bin:/usr/sbin HOME=/root LANG=C.UTF-8 SOURCE_DATE_EPOCH="$SOURCE_DATE_EPOCH" \
    bwrap --unshare-all --die-with-parent --new-session --uid 0 --gid 0 --hostname pbs-build \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib \
    --symlink usr/lib64 /lib64 --symlink usr/sbin /sbin --dev /dev --proc /proc \
    --dir /root --dir /tmp --dir /var/tmp --bind "$tmp/etc" /etc \
    --bind "$tmp/db" /var/lib/rpm --bind "$tmp/include" /usr/include \
    --bind "$tmp/lib64" /usr/lib64 --bind "$tmp/doc" /usr/share/doc \
    --bind "$tmp/licenses" /usr/share/licenses --bind "$tmp/libtool" /usr/share/libtool \
    --ro-bind "$tmp/$pkg" /dependency.rpm --bind "$work" "$work" \
    --chdir "$work" bash -ec 'rpm -ivh /dependency.rpm; exec rpmbuild "$@"' bash "$@"
