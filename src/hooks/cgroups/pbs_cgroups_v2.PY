# SPDX-License-Identifier: AGPL-3.0-only
"""Opt-in CPU and NVIDIA GPU Linux unified hierarchy hook. See packaging/docs/CGROUPS-V2.md."""
import fcntl
import json
import stat
import struct
import subprocess
import os
from pathlib import Path
import re

import pbs


ROOT = Path('/sys/fs/cgroup')
BASE = ROOT / 'system.slice/pbsjobsv2.service'
PERIOD = 100000


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def cpu_list(spec):
    values = set()
    for item in spec.strip().split(','):
        match = re.fullmatch(r'([0-9]+)(?:-([0-9]+))?', item)
        require(match, 'invalid CPU list')
        first = int(match[1])
        last = int(match[2] or first)
        require(first <= last, 'invalid CPU range')
        values.update(range(first, last + 1))
    return values


def allocation(job, host):
    cpus = memory = gpus = 0
    for chunk in job.exec_vnode.chunks:
        require(chunk.vnode_name == host, 'requires a single natural vnode')
        resources = {key: chunk.chunk_resources[key] for key in chunk.chunk_resources.keys()}
        count = int(resources.get('ngpus', 0))
        require(count >= 0 and not int(resources.get('nmics', 0)), 'invalid accelerator request')
        gpus += count
        cpus += int(resources.get('ncpus', 0))
        if 'mem' in resources:
            memory += int(pbs.size_to_kbytes(resources['mem'])) * 1024
    require(cpus > 0 and memory > 0, 'request positive ncpus and mem in select')
    page = os.sysconf('SC_PAGE_SIZE')
    return cpus, ((memory + page - 1) // page) * page, gpus


def leaf(jobid):
    require(re.fullmatch(r'[0-9]+(?:\[[0-9]+\])?\.[A-Za-z0-9_.-]+', jobid),
            'invalid PBS job ID')
    return BASE / ('job-' + jobid)


def read(path):
    return path.read_text().strip()


# The MoM distributes one Python hook. Keep the small x86_64 bpf(2)
# binding here so compute nodes need neither a compiler nor bpftool.
GPU_CONFIG = Path('/etc/pbs-cgroups-v2-gpus.json')
STATE = Path('/run/pbsjobsv2-grants')
BPF_PROG_LOAD, BPF_PROG_ATTACH = 5, 8
BPF_OBJ_GET_INFO_BY_FD, BPF_PROG_QUERY = 15, 16
BPF_PROG_TYPE_CGROUP_DEVICE, BPF_CGROUP_DEVICE = 15, 6
BPF_F_ALLOW_MULTI = 2


def device_number(path):
    node = path.stat()
    require(stat.S_ISCHR(node.st_mode), 'expected a character device')
    return [os.major(node.st_rdev), os.minor(node.st_rdev)]


def inventory(uuids, xml, dev=Path('/dev')):
    import xml.etree.ElementTree as ET
    require(isinstance(uuids, list) and 0 < len(uuids) <= 64
            and len(set(uuids)) == len(uuids), 'invalid GPU inventory')
    cards = {}
    for gpu in ET.fromstring(xml).findall('gpu'):
        uid = gpu.findtext('uuid')
        require(uid in uuids and uid not in cards and re.fullmatch(
            r'GPU-[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', uid),
            'unlisted or duplicate GPU')
        require(gpu.findtext('mig_mode/current_mig') in ('Disabled', 'N/A'),
                'MIG or unknown MIG status')
        minor = int(gpu.findtext('minor_number'))
        require(0 <= minor < 254, 'invalid NVIDIA minor')
        node = device_number(dev / ('nvidia%d' % minor))
        require(node == [195, minor] and node not in cards.values(), 'GPU device mismatch')
        cards[uid] = node
    require(set(cards) == set(uuids), 'GPU inventory changed')
    control = device_number(dev / 'nvidiactl')
    uvm = device_number(dev / 'nvidia-uvm')
    require(control == [195, 255] and uvm[0] != 195 and uvm[1] == 0,
            'invalid NVIDIA shared devices')
    return dict(cards=cards, shared=[control, uvm])


def gpu_inventory():
    require(not Path('/dev/kfd').exists(), 'unsupported accelerator')
    if not GPU_CONFIG.exists():
        require(not any(Path('/dev').glob('nvidia*'))
                and not any(Path('/dev/dri').glob('renderD*')), 'requires a CPU-only host')
        return None
    info = GPU_CONFIG.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022,
            'unsafe GPU config ownership or mode')
    config = json.loads(read(GPU_CONFIG))
    require(set(config) == {'uuids'}, 'invalid GPU configuration')
    xml = subprocess.check_output(['/usr/bin/nvidia-smi', '-q', '-x'],
                                  env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'},
                                  cwd='/', timeout=8, stderr=subprocess.DEVNULL)
    return inventory(config['uuids'], xml)


def device_program(numbers):
    # linux/bpf.h bpf_cgroup_dev_ctx has access_type, major and minor.
    # Permit character read/write only. Deny mknod and every block device.
    insns = []

    def emit(code, dst, src=0, offset=0, imm=0):
        insns.append(struct.pack('<BBhi', code, dst | (src << 4), offset, imm))

    emit(0xb7, 0, imm=0)                   # r0 = deny
    emit(0x61, 2, 1)                       # r2 = access_type
    emit(0x57, 2, imm=0x1ffff)             # type + BPF_DEVCG_ACC_MKNOD
    emit(0x15, 2, offset=1, imm=2)         # char, no mknod
    emit(0x95, 0)                          # exit
    emit(0x61, 2, 1, 4)                    # r2 = major
    emit(0x61, 3, 1, 8)                    # r3 = minor
    emit(0xb7, 0, imm=1)                   # matching rule returns allow
    emit(0x55, 2, offset=1, imm=136)       # pseudoterminal slaves
    emit(0x95, 0)
    for major, minor in [(1, m) for m in (3, 5, 7, 8, 9)] + [(5, 0), (5, 2)] + numbers:
        emit(0x55, 2, offset=2, imm=major)
        emit(0x55, 3, offset=1, imm=minor)
        emit(0x95, 0)
    emit(0xb7, 0, imm=0)
    emit(0x95, 0)
    return b''.join(insns)


def bpf(command, data):
    import ctypes
    require(os.uname().machine == 'x86_64' and ctypes.sizeof(ctypes.c_void_p) == 8,
            'GPU mode requires x86_64')
    libc = ctypes.CDLL(None, use_errno=True)
    result = libc.syscall(321, command, ctypes.byref(data), ctypes.sizeof(data))
    if result < 0:
        error = ctypes.get_errno()
        raise OSError(error, 'bpf(%d) %s' % (command, os.strerror(error)))
    return result


def program_id(group):
    import ctypes as ct
    fd = os.open(str(group), os.O_RDONLY | os.O_DIRECTORY)
    try:
        prog = ct.c_uint32()
        data = ct.create_string_buffer(struct.pack('<IIIIQI', fd, BPF_CGROUP_DEVICE,
                                                  0, 0, ct.addressof(prog), 1), 32)
        bpf(BPF_PROG_QUERY, data)
        require(struct.unpack_from('<I', data, 24)[0] == 1 and prog.value,
                'missing device filter')
        return prog.value
    finally:
        os.close(fd)


def apply_filter(group, numbers):
    import ctypes as ct
    code = device_program(numbers)
    instructions = ct.create_string_buffer(code)
    license_name = ct.create_string_buffer(b'AGPL-3.0-only')
    # EL8 rejects a nonzero expected_attach_type for this program type.
    # Set BPF_CGROUP_DEVICE at attach time only.
    data = ct.create_string_buffer(struct.pack(
        '<IIQQ', BPF_PROG_TYPE_CGROUP_DEVICE, len(code) // 8,
        ct.addressof(instructions), ct.addressof(license_name)), 72)
    prog = bpf(BPF_PROG_LOAD, data)
    try:
        info = ct.create_string_buffer(8)
        bpf(BPF_OBJ_GET_INFO_BY_FD, ct.create_string_buffer(
            struct.pack('<IIQ', prog, 8, ct.addressof(info)), 16))
        fd = os.open(str(group), os.O_RDONLY | os.O_DIRECTORY)
        try:
            bpf(BPF_PROG_ATTACH, ct.create_string_buffer(struct.pack(
                '<IIII', fd, prog, BPF_CGROUP_DEVICE, BPF_F_ALLOW_MULTI), 16))
        finally:
            os.close(fd)
        ident = struct.unpack_from('<I', info, 4)[0]
        require(program_id(group) == ident, 'device filter mismatch')
        return ident
    finally:
        os.close(prog)


def secure_state():
    info = STATE.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o077,
            'unsafe grant directory')


def grant(group, devices):
    # Only root owns these records. Never trust job-supplied environment
    # variables or a stale file from another instance of the same job.
    secure_state()
    record = json.loads(read(STATE / group.name))
    require(record['inode'] == group.stat().st_ino and record['devices'] == devices
            and record['program'] == program_id(group), 'GPU grant or filter changed')
    ids = record['uuids']
    require(len(set(ids)) == len(ids) and set(ids) <= set(devices['cards']),
            'invalid GPU grant')
    return ids


def assign(group, devices, count):
    STATE.mkdir(mode=0o700, exist_ok=True)
    secure_state()
    cards = devices['cards']
    available = set(cards)
    for other in BASE.glob('job-*'):
        if other != group:
            available.difference_update(grant(other, devices))
    require(len(available) >= count, 'insufficient unassigned GPUs')
    ids = sorted(available, key=cards.get)[:count]
    numbers = [cards[uid] for uid in ids] + (devices['shared'] if ids else [])
    ident = apply_filter(group, numbers)
    record = dict(inode=group.stat().st_ino, devices=devices, program=ident, uuids=ids)
    with (STATE / group.name).open('x') as stream:
        json.dump(record, stream)


def check_host():
    conf = pbs.get_pbs_conf()
    home = conf.get('PBS_MOM_HOME') or conf['PBS_HOME']
    legacy = Path(home) / 'mom_priv/hooks/pbs_cgroups.HK'
    # MoM omits the enabled key for an enabled site hook.
    if legacy.exists():
        require('enabled=false' in read(legacy).lower().splitlines(),
                'disable the legacy cgroups hook before enabling v2')
    require(any(row.split()[1:3] == [str(ROOT), 'cgroup2']
                for row in Path('/proc/mounts').read_text().splitlines()),
            'requires a unified cgroup2 mount')
    require({'cpu', 'cpuset', 'memory'} <= set(read(BASE / 'cgroup.subtree_control').split()),
            'missing delegated controllers')
    require(read(BASE / 'manager/cgroup.procs'), 'missing delegation service')


def remove(group):
    if group.exists():
        # No process migration, forced kills or reuse of a populated group.
        require('populated 0' in read(group / 'cgroup.events').splitlines(),
                'job cgroup still populated')
        group.rmdir()
    try:
        secure_state()
        (STATE / group.name).unlink()
    except FileNotFoundError:
        pass


def create(group, count, memory, devices=None, gpus=0):
    require(devices is not None or gpus == 0, 'GPU mode is disabled')
    remove(group)
    available = cpu_list(read(BASE / 'cpuset.cpus.effective'))
    for sibling in BASE.glob('job-*'):
        available -= cpu_list(read(sibling / 'cpuset.cpus'))
    require(len(available) >= count, 'insufficient unassigned CPUs')
    chosen = sorted(available)[:count]
    group.mkdir()
    try:
        for key, value in [('cpuset.mems', read(BASE / 'cpuset.mems.effective')),
                           ('cpuset.cpus', ','.join(map(str, chosen))),
                           ('cpu.max', '%d %d' % (count * PERIOD, PERIOD)),
                           ('memory.max', str(memory)), ('memory.swap.max', '0')]:
            (group / key).write_text(value)
        require(cpu_list(read(group / 'cpuset.cpus.effective')) == set(chosen),
                'effective CPU set changed')
        if devices is not None:
            assign(group, devices, gpus)
    except Exception:
        remove(group)
        raise


def attach(group, pid, count, memory):
    require(pid > 1, 'invalid task PID')
    assigned = cpu_list(read(group / 'cpuset.cpus'))
    require(read(group / 'cpu.max') == '%d %d' % (count * PERIOD, PERIOD)
            and len(assigned) == count
            and cpu_list(read(group / 'cpuset.cpus.effective')) == assigned
            and read(group / 'memory.max') == str(memory)
            and read(group / 'memory.swap.max') == '0', 'job limits changed')
    (group / 'cgroup.procs').write_text(str(pid))


def dispatch(event):
    if event.type == pbs.EXECHOST_STARTUP:
        gpu_inventory()
        return
    job = event.job
    group = leaf(job.id)
    if event.type in (pbs.EXECJOB_END, pbs.EXECJOB_ABORT):
        remove(group)
    elif event.type == pbs.EXECJOB_EPILOGUE:
        if group.exists():
            events = dict(line.split() for line in read(group / 'memory.events').splitlines())
            if int(events.get('oom_kill', 0)):
                pbs.logjobmsg(job.id, 'cgroup v2 memory limit exceeded (oom_kill)')
    elif event.type == pbs.EXECJOB_RESIZE:
        raise ValueError('resize unsupported for exclusive CPU sets')
    else:
        count, memory, gpus = allocation(job, pbs.get_local_nodename())
        devices = gpu_inventory()
        if event.type == pbs.EXECJOB_BEGIN:
            create(group, count, memory, devices, gpus)
        elif event.type in (pbs.EXECJOB_LAUNCH, pbs.EXECJOB_ATTACH):
            if devices is None:
                require(not gpus and not (STATE / group.name).exists(), 'GPU mode changed')
            else:
                ids = grant(group, devices)
                require(len(ids) == gpus, 'GPU request changed')
                if event.type == pbs.EXECJOB_LAUNCH:
                    # The MoM parses the hook's environment as a comma-separated
                    # list. Escape separators inside this one value.
                    event.env['CUDA_VISIBLE_DEVICES'] = r'\,'.join(ids)
                    event.env['CUDA_DEVICE_ORDER'] = 'PCI_BUS_ID'
            # The MoM forks the job starter before invoking the launch hook.
            pid = os.getppid() if event.type == pbs.EXECJOB_LAUNCH else int(event.pid)
            attach(group, pid, count, memory)
        else:
            raise ValueError('unsupported event')


def main():
    event = pbs.event()
    try:
        check_host()
        fd = os.open(str(BASE), os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            dispatch(event)
        finally:
            os.close(fd)
    except Exception as error:
        reason = str(error) if isinstance(error, (OSError, ValueError)) else type(error).__name__
        message = 'pbs_cgroups_v2 event %s: %.180s' % (event.type, reason)
        pbs.logmsg(pbs.EVENT_ERROR, message)
        if event.type in (pbs.EXECJOB_BEGIN, pbs.EXECJOB_LAUNCH):
            event.job.Hold_Types = pbs.hold_types("s")
            event.job.rerun()
        event.reject(message)
        return
    event.accept()


if __name__ in ('builtins', '__builtin__'):
    main()
