#!/usr/bin/env bash
set -Eeuo pipefail
guest=$1
trap 'echo "FAIL guest $guest at $LINENO"' ERR
[[ $EUID == 0 && $(systemd-detect-virt --vm) =~ ^(qemu|kvm)$ ]]
[[ $(hostname -s) == pbs-lab && $(ls /sys/class/net) == lo && -f /run/openpbs-disposable-vm ]]
[[ $(getenforce) == Enforcing && $(wc -l < /proc/swaps) == 1 && ! -e /dev/nvidia0 ]]
[[ ! -e /etc/pbs.conf && ! -e /opt/pbs && ! -e /var/spool/pbs ]]
[[ $(findmnt -n -o SOURCE /) == "$(findmnt -n -o SOURCE -T /opt)" ]]
findmnt -n -o OPTIONS /lab | grep -w ro
if systemd-detect-virt --chroot; then exit 1; fi
mapfile -t target < /lab/target
el=${target[0]}
profile=${target[1]}
tag=${target[2]}
fingerprint=${target[3]}
[[ $(rpm -E %rhel) == "$el" ]]
export PATH=/opt/pbs/bin:/opt/pbs/sbin:/usr/sbin:/usr/bin:/sbin:/bin
vm=/lab/packaging/tests/vm
tests=$vm/release
hooks=/lab/src/hooks/cgroups
export PYTHONPATH=/lab/test/fw:$vm/v2
export LAB_RPM_DIR=/root/new/RPMS/x86_64
cd /root

diagnostics() {
    local status=$?
    trap - ERR
    if [[ $status != 0 && -d /var/spool/pbs/mom_logs ]]; then
        set +e
        pbsnodes -av
        qstat -ans
        grep -hE 'pbs_cgroups|[Rr]eject|[Ff]ailed|[Ee]rror' /var/spool/pbs/mom_logs/* | tail -50
        grep -hE 'avc:.*denied' /var/log/audit/audit.log | tail -8
    fi
    exit "$status"
}
trap diagnostics EXIT

provision() {
    rpm --import /lab/deps/{rocky,epel}
    mapfile -t packages < /lab/deps/runtime
    # Pinned cloud images can have older, mutually dependent Python subpackages.
    # Accept installed versions that satisfy the full transaction without erasing any packages.
    dnf -y --setopt=best=False --disablerepo='*' --repofrompath=offline,file:///lab/deps/repo --enablerepo=offline \
        --setopt=offline.gpgcheck=1 --setopt=offline.module_hotfixes=1 --setopt=install_weak_deps=False \
        install "${packages[@]}"
    useradd -m labjob
    touch /etc/cloud/cloud-init.disabled
    systemctl mask --now sshd.service sshd-keygen.target
    local args=''
    if [[ $1 == base-v1 && $el != 8 ]]; then
        args="systemd.unified_cgroup_hierarchy=0 systemd.legacy_systemd_cgroup_controller=1 SYSTEMD_CGROUP_ENABLE_LEGACY_FORCE=1 swapaccount=1"
    elif [[ $1 == base-v2 && $el == 8 ]]; then
        args="systemd.unified_cgroup_hierarchy=1 cgroup_no_v1=all swapaccount=1"
        sed -i "/^options /s/$/ $args/" /boot/loader/entries/*.conf
    fi
    if [[ -n $args ]]; then grubby --update-kernel=ALL --args="$args"; fi
    dnf -q --disablerepo='*' check
    command -v gpg
}

verify() {
    local key=RPM-GPG-KEY-openpbs.asc zip=openpbs-$tag.$profile.el$el.x86_64.zip
    local pkg out f count=0
    cd /lab
    export GNUPGHOME
    GNUPGHOME=$(mktemp -d)
    gpg --batch --no-autostart --import "$key"
    gpg --batch --with-colons --list-keys | awk -F: '$1=="pub"{p=1} p && $1=="fpr"{print $10;p=0}' \
        > "$GNUPGHOME/primary"
    [[ $(cat "$GNUPGHOME/primary") == "$fingerprint" ]]
    gpg --batch --status-fd 1 --verify SHA256SUMS.asc SHA256SUMS > "$GNUPGHOME/status"
    awk -v fp="$fingerprint" '$2=="VALIDSIG" && $NF==fp {print;n++} END{exit n!=1}' "$GNUPGHOME/status"
    sha256sum SHA256SUMS "$zip"
    for f in "$key" INSTALL.md "$zip"; do
        awk -v f="$f" '$2 == f' SHA256SUMS | sha256sum -c -
    done
    python3 -m zipfile -e "$zip" /root/new
    cd /root/new
    sha256sum -c SHA256SUMS
    mkdir "$GNUPGHOME/db"
    rpmkeys --dbpath "$GNUPGHOME/db" --import /lab/"$key"
    for pkg in RPMS/x86_64/*.rpm SRPMS/*.rpm; do
        out=$(LC_ALL=C rpmkeys --dbpath "$GNUPGHOME/db" -Kv "$pkg")
        echo "$out"
        grep -Eiq 'RSA/SHA256 Signature, key ID [a-f0-9]+: OK' <<<"$out"
        count=$((count+1))
    done
    test "$count" = 10
    cd /root
    for f in new/RPMS/x86_64/openpbs-{server,client,devel,execution}-$tag.$profile.el$el.x86_64.rpm; do
        awk -v f="${f##*/}" '$2 == f' /lab/SHA256SUMS | sed 's@  @  new/RPMS/x86_64/@' | sha256sum -c -
    done
    rpmkeys --import /lab/"$key"
    echo PASS signed release and all 10 RPM signatures
}

server() {
    python3 -B -m unittest discover -s "$vm/v2"
    python3 -B /lab/packaging/tests/gpu/test_policy.py
    python3 -B /lab/packaging/tests/gpu/test_hook.py
    echo PASS hook unit suites
    cat /proc/cmdline
    stat -fc %T /sys/fs/cgroup
    if [[ $1 == v2 ]]; then
        bash "$vm/v2/probe.sh"
        install -m0644 /lab/packaging/examples/cgroups-v2/pbsjobsv2.service /run/systemd/system/
        systemctl daemon-reload
        systemctl start pbsjobsv2
        sleep 2
        for key in cpu memory cpuset; do
            grep -w "$key" /sys/fs/cgroup/system.slice/pbsjobsv2.service/cgroup.subtree_control
        done
    else
        [[ -d /sys/fs/cgroup/memory && -d /sys/fs/cgroup/devices ]]
    fi
    bash "$vm/scenario.sh" install new
    rpm -q openpbs-{server,devel}-"$tag.$profile.el$el"
    test "$(rpm -qa 'openpbs-*' | wc -l)" = 2
    for hook in pbs_cgroups pbs_cgroups_v2; do
        qmgr -c "list hook $hook" | grep "enabled = false"
        for ext in PY CF; do
            cmp "$hooks/$hook.$ext" "/opt/pbs/lib/python/altair/pbs_hooks/$hook.$ext"
        done
    done
    echo PASS installed hook code/config and opt-in defaults
    bash "$vm/scenario.sh" jobs
    echo PASS baseline
    bash /lab/packaging/tests/hook.sh
    echo PASS isolated pbs_python
    for daemon in pbs_mom pbs_server.bin; do
        pid=$(pgrep -xo "$daemon")
        test "$(stat -Lc '%d:%i' /proc/"$pid"/root)" = "$(stat -Lc '%d:%i' /)"
        readlink /proc/"$pid"/exe
    done
    ldd /opt/pbs/sbin/pbs_mom | grep -E 'libpython|libc\.so'
    ldd /opt/pbs/sbin/pbs_server.bin | grep -E 'libpq|libc\.so'
    echo PASS native PBS daemons
    source "$tests/regression.sh"
}

case $1 in
    base-v1|base-v2) provision "$1" ;;
    client|execution|v1|v2)
        rpm -q glibc postgresql-server postgresql-contrib
        echo PASS native root and no chroot
        verify
        if [[ $1 == client || $1 == execution ]]; then
            rpm -iv "$LAB_RPM_DIR/openpbs-$1-$tag.$profile.el$el.x86_64.rpm"
            rpm -q "openpbs-$1-$tag.$profile.el$el"
            if [[ $1 == execution ]]; then exe=pbs_mom; else exe=qstat; fi
            "$exe" --version | grep -F "${tag%-*}"
            echo PASS standalone "$1" install
        else
            server "$1"
        fi
        ;;
    *) exit 2 ;;
esac
echo PASS guest "$1"
