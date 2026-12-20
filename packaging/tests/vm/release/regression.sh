# Sourced only after guest.sh has verified isolation and installed server + devel.
[[ -f /run/openpbs-disposable-vm && $(hostname -s) == pbs-lab && $(ls /sys/class/net) == lo ]]
ready() {
    for i in {1..120}; do
        if pbsnodes -av 2>/dev/null | grep 'state = free'; then return; fi
        sleep 1
    done
    return 1
}
clean() {
    local jobs
    jobs=$(qselect)
    [[ -z $jobs ]]
}
wait_hook() {
    # Disabled hooks already have the same Python and JSON. The .HK control
    # file carries enablement and frequency, and is copied asynchronously.
    local control=/var/spool/pbs/server_priv/hooks/$hook.HK
    for i in {1..60}; do
        if cmp -s "$control" "$mom.HK"; then break; fi
        sleep 1
    done
    cmp "$control" "$mom.HK"
    echo PASS "$hook" control synchronized "$1"
}
configure() {
    clean
    python3 -B "$tests/config.py" "$1" "$hooks"
    qmgr -c "import hook $hook application/x-config default /root/$1.CF"
    for i in {1..45}; do
        if cmp -s "$1.CF" "$mom.CF"; then break; fi
        sleep 1
    done
    cmp "$1.CF" "$mom.CF"
    systemctl restart pbs
    ready
}

ready
clean
hook=pbs_cgroups
if [[ $1 == v2 ]]; then hook=pbs_cgroups_v2; fi
mom=/var/spool/pbs/mom_priv/hooks/$hook
if [[ $1 == v1 ]]; then
    bash "$vm/cgroups.sh" configure
    wait_hook enabled
    cmp "$hooks/$hook.PY" "$mom.PY"
    sha256sum "$mom.PY"
    python3 -Bu "$vm/memory.py"
    python3 -Bu "$vm/faults.py"
    echo PASS v1 main
    configure old
    chmod 666 /dev/ttyS{2,3}
    python3 -Bu "$tests/oldplus.py"
    echo PASS extended old
else
    base=/sys/fs/cgroup/system.slice/pbsjobsv2.service
    cp "$hooks/$hook.PY" new.PY
    qmgr -c "set hook $hook freq=15,enabled=true"
    wait_hook enabled
    for i in {1..60}; do
        if cmp -s "$mom.PY" new.PY && cmp -s "$mom.CF" "$hooks/$hook.CF"; then break; fi
        sleep 1
    done
    cmp "$mom.CF" "$hooks/$hook.CF"
    cmp "$mom.PY" new.PY
    sha256sum "$mom.PY"
    python3 -Bu "$vm/v2/jobs.py"
    python3 -Bu "$vm/v2/parity.py"
    python3 -Bu "$vm/v2/resize.py"
    qmgr -c 'create resource ngpus type=long,flag=nh'
    sed -i '/^resources:/s/"[[:space:]]*$/,ngpus"/' /var/spool/pbs/sched_priv/sched_config
    qmgr -c 'set node pbs-lab resources_available.ngpus=2'
    kill -HUP "$(pgrep -xo pbs_sched)"
    # mgr_resource_create defers resourcedef distribution. A free node may
    # still reject exec_vnode before its hook interpreter can resolve ngpus.
    server_def=/var/spool/pbs/server_priv/resourcedef
    mom_def=/var/spool/pbs/mom_priv/hooks/resourcedef
    for i in {1..60}; do
        if grep -qw ngpus "$server_def" && cmp -s "$server_def" "$mom_def"; then break; fi
        sleep 1
    done
    cmp "$server_def" "$mom_def"
    grep -w ngpus "$mom_def"
    echo PASS ngpus definition synchronized
    python3 -Bu "$vm/v2/devices.py"
    cmp "$mom.PY" new.PY
    cmp "$mom.CF" "$hooks/$hook.CF"
    python3 -Bu "$vm/v2/jobs.py" --restart
    test -z "$(find "$base" -name 'job-*' -print)"
    echo PASS v2 main
    configure host
    python3 -Bu "$tests/limits.py"
    echo PASS extended host
    configure numa
    python3 -Bu "$tests/numatest.py"
    echo PASS extended numa
fi
clean
ready
python3 -Bu "$tests/live.py" "$1"
clean
cp "$hooks/$hook.CF" original.CF
qmgr -c "import hook $hook application/x-config default /root/original.CF"
qmgr -c "set hook $hook enabled=false"
for h in pbs_cgroups_v2 pbs_cgroups; do
    qmgr -c "list hook $h" | grep 'enabled = false'
done
wait_hook disabled
if [[ $1 == v2 ]]; then
    test -z "$(find "$base" -name 'job-*')"
    if [[ -d /run/pbsjobsv2-grants ]]; then
        test -z "$(find /run/pbsjobsv2-grants -name 'job-*')"
    fi
    systemctl stop pbsjobsv2
    test ! -d "$base"
else
    for k in cpuset memory cpu cpuacct devices; do
        group=/sys/fs/cgroup/$k/pbs_jobs.service/jobid
        if [[ -d $group ]]; then test -z "$(find "$group" -mindepth 1 -type d)"; fi
    done
fi
echo PASS hooks disabled and groups clean
python3 -Bu - <<'PY'
import jobs as lab
job = lab.submit('exit 0', 'select=1:ncpus=1')
assert lab.wait(job, 'F')['Exit_status'] == 0
PY
clean
echo PASS post-disable ordinary job
systemctl stop pbs
for p in pbs_mom pbs_sched pbs_server.bin postgres; do
    if pgrep -a -x "$p"; then exit 1; fi
done
echo PASS PBS stopped
