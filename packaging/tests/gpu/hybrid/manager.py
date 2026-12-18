"""One-shot operator helper for two independent PBS allocations.

The isolated launcher supplies the digest-checked privileged.py namespace.
"""
import ctypes
import errno
import xml.etree.ElementTree as ET
import os
from pathlib import Path
import re
import signal
import socket
import struct
import sys
import tempfile
import time

check = common['check']
v1 = common['V1']


def allowed(job, cards):
    rules = (v1 / job / 'devices.list').read_text().splitlines()
    indices = []
    for index, (major, minor) in enumerate(cards):
        rights = set()
        for row in rules:
            kind, pair, modes = row.split()
            ma, mi = pair.split(':')
            if kind in ('a', 'c') and ma in ('*', str(major)) and mi in ('*', str(minor)):
                rights.update(modes)
        if rights.intersection('rw'):
            check(set('rw') <= rights, 'Partial GPU access')
            indices.append(index)
    check(len(indices) == 1, 'Expected exactly one v1 card')
    return indices[0]


def released(api, programs):
    # BPF_PROG_GET_FD_BY_ID. Only inspect IDs created in this invocation.
    deadline = time.monotonic() + 12
    for ident in programs:
        while True:
            try:
                fd = api['bpf'](13, ctypes.create_string_buffer(struct.pack('<III', ident, 0, 0), 12))
            except OSError as error:
                if error.errno != errno.ENOENT:
                    raise
                break
            os.close(fd)
            check(time.monotonic() < deadline, 'BPF program still referenced')
            time.sleep(0.2)
    print('PASS released BPF IDs', *programs, flush=True)


def empty(group):
    return 'populated 0' in (group / 'cgroup.events').read_text().splitlines()


def manage(api, owner, jobs, ids, cards, devices, nonce, listener, groups, programs):
    base = api['BASE']
    active = {}
    first = sorted('AB', key=lambda tag: allowed(jobs[tag], cards))
    check([allowed(jobs[t], cards) for t in first] == [0, 1], 'Overlapping v1 cards')
    initial = {tag: allowed(jobs[tag], cards) for tag in first}
    initial.update(A2=initial['A'], C=initial['A'])
    order = ['deny-' + first[0], first[0], 'deny-' + first[1], first[1], 'A2', 'C']
    finished = []
    listener.settimeout(0.2)
    print('READY', *first, flush=True)
    while active or order:
        for name, (group, conn, prog, uid) in list(active.items()):
            check(api['program_id'](group) == prog, 'Program changed')
            if uid:
                check(api['grant'](group, devices) == [uid], 'Wrong live grant')
            if not empty(group):
                continue
            conn.close()
            api['remove'](group)
            check(not group.exists() and not (api['STATE'] / group.name).exists(),
                  'Residual cgroup or grant')
            groups.remove(group)
            del active[name]
            if uid:
                finished.append(name)
            print('REMOVED', name, prog, flush=True)
        if not order:
            time.sleep(0.1)
            continue
        try:
            conn, _ = listener.accept()
        except socket.timeout:
            continue
        conn.settimeout(5)
        name = order.pop(0)
        check(conn.recv(32).decode() == name, 'Unexpected worker')
        deny = name.startswith('deny-')
        tag = name.split('-')[-1]
        job = jobs[tag[0]]
        before = common['peer'](conn, owner, job, '/')
        index = allowed(job, cards)
        check(index == initial[tag], 'PBS card changed')
        if tag in ('A2', 'C'):
            check('B' in active and 'A' in finished and (tag == 'A2' or 'A2' in finished),
                  'Unexpected restart or reuse')
        group = base / name if deny else api['leaf'](job)
        group.mkdir()
        groups.append(group)
        if deny:
            prog = api['apply_filter'](group, [])
        else:
            api['assign'](group, devices, 1)
            check(api['grant'](group, devices) == [ids[index]], 'v2 and PBS disagree')
            prog = api['program_id'](group)
        check(prog not in programs, 'Reused BPF program')
        programs.append(prog)
        check(conn.recv(32) == b'blocked' and
              common['peer'](conn, owner, job, '/') == before, 'Worker changed')
        (group / 'cgroup.procs').write_text(str(before[0]))
        path = '/' + base.name + '/' + group.name
        check(common['peer'](conn, owner, job, path) == before, 'Worker or v1 changed')
        check(not empty(group), 'Worker missing')
        try:
            api['remove'](group)
        except ValueError as e:
            check(str(e) == 'job cgroup still populated', 'Unexpected removal error')
        else:
            raise RuntimeError('Busy leaf removed')
        active[name] = (group, conn, prog, None if deny else ids[index])
        print('ATTACHED', name, 'v1', index, 'v2', 'none' if deny else index,
              'program', prog, 'inode', group.stat().st_ino, 'busy protected', flush=True)
        conn.sendall(str(prog).encode())
    check(finished == ['A', 'A2', 'C', 'B'], 'Wrong completion order')


def main():
    check(sys.flags.isolated and sys.flags.no_site and os.geteuid() == 0, 'Isolated root required')
    os.umask(0o077)
    os.chdir('/')
    owner = int(os.environ['SUDO_UID'])
    mode, host, nonce, *values = sys.argv[1:]
    vm = mode == 'vm'
    check(mode in ('live', 'vm') and owner > 0 and re.fullmatch('[0-9a-f]{32}', nonce)
          and os.uname().nodename.split('.')[0] == ('pbs-lab' if vm else host), 'Wrong target')
    check(len(values) == len(set(values)) == 3 and all(
        re.fullmatch(r'[0-9]+\.[A-Za-z0-9_.-]+', v) for v in values), 'Invalid job IDs')
    jobs = dict(zip('ABC', values))
    api = common['hook_api']()
    cards, shared = common['inventory'](api, vm)
    if vm:
        ids = ['serial2', 'serial3']
    else:
        xml = ET.fromstring(common['cmd']('/usr/bin/nvidia-smi', '-q', '-x'))
        pairs = {gpu.findtext('minor_number'): gpu.findtext('uuid') for gpu in xml.findall('gpu')}
        ids = [pairs['0'], pairs['1']]
        check(len(pairs) == len(set(ids)) == 2 and all(
            re.fullmatch('GPU-[0-9a-fA-F-]{36}', uid) for uid in ids), 'Bad inventory')
    devices = dict(cards=dict(zip(ids, cards)), shared=shared)
    check(' - cgroup2 ' not in Path('/proc/self/mountinfo').read_text(), 'Existing v2 mount')
    for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT, signal.SIGALRM):
        signal.signal(sig, common['stop'])
    signal.alarm(270)
    groups, programs = [], []
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as listener:
        listener.bind('\0pbs-lifecycle-' + nonce)
        listener.listen(4)
        root = Path(tempfile.mkdtemp(prefix='pbs-hybrid-', dir='/run'))
        mount = root / 'v2'
        mount.mkdir()
        base = mount / ('pbs-life-' + nonce)
        state = root / 'grants'
        api.update(BASE=base, STATE=state)
        created = False
        try:
            common['private_mount'](mount)
            check(' - cgroup2 ' not in Path('/proc/1/mountinfo').read_text()
                  and not any(mount.glob('*/cgroup.procs')), 'Unexpected v2 use')
            base.mkdir()
            created = True
            manage(api, owner, jobs, ids, cards, devices, nonce, listener, groups, programs)
        finally:
            signal.alarm(0)
            for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
                signal.signal(sig, signal.SIG_IGN)
            try:
                until = time.monotonic() + 40
                for group in reversed(groups):
                    while group.exists() and not empty(group):
                        check(time.monotonic() < until, 'Busy leaf retained')
                        time.sleep(0.2)
                    api['remove'](group)
                if created:
                    base.rmdir()
                if state.exists():
                    state.rmdir()
            finally:
                if os.path.ismount(str(mount)):
                    common['cmd']('/usr/bin/umount', '-n', str(mount))
                mount.rmdir()
                root.rmdir()
    released(api, programs)
    print('PASS lifecycle cleanup', flush=True)


main()
