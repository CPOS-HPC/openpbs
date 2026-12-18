"""One-shot helper for the terminal operator. Run via run.py only."""
import ctypes
import hashlib
import os
from pathlib import Path
import re
import signal
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import time
import types

# Pin the exact 26.12.05 hook tested in this experiment.
HOOK_SHA256 = 'bedea340febdd723ff8a52bf36fa9e803e1452fb269617b275ec21064166a5b2'
V1 = Path('/sys/fs/cgroup/devices/pbs_jobs.service/jobid')
ROLES = ('deny', 'left', 'right', 'both', 'reuse')
CLEAN = {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LC_ALL': 'C'}


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def cmd(*args):
    return subprocess.check_output(args, cwd='/', env=CLEAN, timeout=10,
                                   universal_newlines=True).strip()


def stop(*args):
    raise RuntimeError('Operator interrupted test or helper timed out')


def hook_api():
    source = sys.stdin.buffer.read(65536)
    check(hashlib.sha256(source).hexdigest() == HOOK_SHA256, 'Unexpected hook digest')
    sys.modules['pbs'] = types.ModuleType('pbs')
    api = {'__name__': 'hybrid_policy'}
    exec(compile(source, 'verified-device-policy', 'exec'), api)
    return api


def peer(conn, owner, job, expected=None):
    pid, uid, _ = struct.unpack('3i', conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    check(uid == owner and pid > 1, 'Unexpected client credentials')
    proc = Path('/proc') / str(pid)
    status = (proc / 'status').read_text().splitlines()
    check(next(x for x in status if x.startswith('Uid:')).split()[1:] == [str(owner)] * 4,
          'Worker changed identity')
    membership = (proc / 'cgroup').read_text().splitlines()
    legacy = [line for line in membership if not line.startswith('0::')]
    check(any(line.split(':', 2)[1:] == ['devices', '/pbs_jobs.service/jobid/' + job]
              for line in legacy), 'Expected the reserved PBS devices leaf')
    if expected is not None:
        check('0::' + expected in membership, 'Unexpected v2 membership')
    return pid, (proc / 'stat').read_text().rsplit(')', 1)[1].split()[19], legacy


def inventory(api, vm):
    if vm:
        check(cmd('/usr/bin/systemd-detect-virt', '--vm') == 'qemu'
              and Path('/run/openpbs-disposable-vm').is_file()
              and os.listdir('/sys/class/net') == ['lo']
              and not list(Path('/dev').glob('nvidia*')), 'VM fixture guard')
        return [[4, 66], [4, 67]], []
    cards = [api['device_number'](Path('/dev/nvidia%d' % i)) for i in range(2)]
    shared = [api['device_number'](Path('/dev/' + node)) for node in ('nvidiactl', 'nvidia-uvm')]
    check(cards == [[195, 0], [195, 1]] and shared[0] == [195, 255]
          and shared[1][0] != 195 and shared[1][1] == 0, 'Unexpected NVIDIA device numbers')
    return cards, shared


def private_mount(path):
    # Clone just this helper's mount namespace. Do not change host propagation.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.unshare(0x00020000):  # CLONE_NEWNS
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))
    check(os.readlink('/proc/self/ns/mnt') != os.readlink('/proc/1/ns/mnt'),
          'Mount namespace was not isolated')
    cmd('/usr/bin/mount', '-n', '--make-rprivate', '/')
    cmd('/usr/bin/mount', '-n', '-t', 'cgroup2', '-o', 'nosuid,nodev,noexec', 'none', str(path))


def cleanup(leaves):
    until = time.monotonic() + 35
    for group in reversed(leaves):
        while 'populated 1' in (group / 'cgroup.events').read_text().splitlines():
            check(time.monotonic() < until, 'Busy test leaf retained: ' + group.name)
            time.sleep(0.2)
        group.rmdir()  # releases its BPF attachment, never remove an ancestor


def serve(job, nonce, vm, host):
    check(sys.flags.isolated and sys.flags.no_site and os.geteuid() == 0,
          'Requires isolated root Python')
    os.chdir('/')
    os.umask(0o077)
    owner = int(os.environ['SUDO_UID'])
    check(owner > 0 and os.uname().nodename.split('.')[0] ==
          ('pbs-lab' if vm else host), 'Wrong node or caller')
    check(re.fullmatch(r'[0-9]+\.[A-Za-z0-9_.-]+', job) and
          re.fullmatch('[0-9a-f]{32}', nonce), 'Bad job or session')
    check((V1 / job / 'devices.list').is_file(), 'Missing PBS v1 group')
    check(' - cgroup2 ' not in Path('/proc/self/mountinfo').read_text(), 'Existing v2 mount')
    api = hook_api()
    cards, shared = inventory(api, vm)
    grants = [[], cards[:1] + shared, cards[1:] + shared, cards + shared, cards[:1] + shared]
    for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT, signal.SIGALRM):
        signal.signal(sig, stop)
    signal.alarm(135)
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as listener:
        listener.bind('\0pbs-hybrid-' + nonce)
        listener.listen(6)
        listener.settimeout(40)
        parent = Path(tempfile.mkdtemp(prefix='pbs-hybrid-', dir='/run'))
        leaves = []
        try:
            for role, numbers in zip(ROLES, grants):
                with listener.accept()[0] as conn:
                    conn.settimeout(5)
                    before = peer(conn, owner, job)
                    check(conn.recv(64) == role.encode(), 'Unexpected test order')
                    if not leaves:
                        private_mount(parent)
                        check(' - cgroup2 ' not in Path('/proc/1/mountinfo').read_text(),
                              'Unexpected host mount')
                        check(not any(parent.glob('*/cgroup.procs')), 'v2 hierarchy in use')
                    group = parent / ('pbs-test-' + nonce + '-' + role)
                    group.mkdir()
                    leaves.append(group)
                    prog = api['apply_filter'](group, numbers)
                    check(peer(conn, owner, job, '/') == before, 'Peer changed before migration')
                    check(conn.recv(16) == b'blocked', 'Missing worker handshake')
                    (group / 'cgroup.procs').write_text(str(before[0]))
                    check(peer(conn, owner, job, '/' + group.name) == before,
                          'Worker or v1 group changed')
                    check(api['program_id'](group) == prog, 'BPF program changed')
                    print(role, 'program', prog, 'v1 unchanged', flush=True)
                    conn.sendall(str(prog).encode())
        finally:
            signal.alarm(0)
            for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
                signal.signal(sig, signal.SIG_IGN)
            try:
                cleanup(leaves)
            finally:
                if os.path.ismount(str(parent)):
                    cmd('/usr/bin/umount', '-n', str(parent))
                parent.rmdir()
        print('PASS private v2 leaves removed and mount released', flush=True)


if __name__ == '__main__':
    check(len(sys.argv) == 5 and sys.argv[3] in ('live', 'vm'), 'Invalid mode')
    serve(sys.argv[1], sys.argv[2], sys.argv[3] == 'vm', sys.argv[4])
