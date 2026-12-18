"""Non-root test job. No credentials, control-plane commands or host configuration."""
import ctypes as ct
import errno
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess as sp
import sys
import time
import uuid
import xml.etree.ElementTree as ET

PYTHON = ['/usr/bin/python3', '-ISB', str(Path(__file__).resolve())]
ROLES = {'baseline': [0, 1], 'deny': [], 'left': [0], 'right': [1],
         'both': [0, 1], 'reuse': [0], 'control': [0, 1]}


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def legacy():
    rows = Path('/proc/self/cgroup').read_text().splitlines()
    check(any(x.split(':', 2)[1:] == ['devices', '/pbs_jobs.service/jobid/' +
              os.environ['PBS_JOBID']] for x in rows), 'Outside expected PBS cgroup')
    return sorted(x for x in rows if not x.startswith('0::'))


def cuda(pulse=None):
    # Always exec a fresh interpreter so CUDA cannot cache an earlier mask.
    lib = ct.CDLL('libcuda.so.1')
    def call(fn, *args):
        result = getattr(lib, fn)(*args)
        check(result == 0, '%s failed (%d)' % (fn, result))
    rc = lib.cuInit(0)
    if rc == 100:
        return []
    check(rc == 0, 'cuInit failed (%d)' % rc)
    count = ct.c_int()
    call('cuDeviceGetCount', ct.byref(count))
    ids = []
    for i in range(count.value):
        dev = ct.c_int()
        raw = (ct.c_ubyte * 16)()
        call('cuDeviceGet', ct.byref(dev), i)
        call('cuDeviceGetUuid', ct.byref(raw), dev)
        uid = 'GPU-' + str(uuid.UUID(bytes=bytes(raw)))
        check(uid in json.loads(os.environ['EXPECTED']), 'CUDA exposed an unassigned device')
        ids.append(uid)
        ctx = ct.c_void_p()
        call('cuDevicePrimaryCtxRetain', ct.byref(ctx), dev)
        call('cuCtxSetCurrent', ctx)
        ptr, result = ct.c_uint64(), ct.c_uint32(41)
        call('cuMemAlloc_v2', ct.byref(ptr), ct.c_size_t(4096))
        call('cuMemcpyHtoD_v2', ptr, ct.byref(result), ct.c_size_t(4))
        module, fn = ct.c_void_p(), ct.c_void_p()
        ptx = b""".version 7.0
.target sm_70
.address_size 64
.visible .entry plusone(.param .u64 p) {
.reg .b64 %a;
.reg .b32 %v;
ld.param.u64 %a,[p];
ld.global.u32 %v,[%a];
add.u32 %v,%v,1;
st.global.u32 [%a],%v;
ret;
}
"""
        call('cuModuleLoadData', ct.byref(module), ct.c_char_p(ptx))
        call('cuModuleGetFunction', ct.byref(fn), module, b'plusone')
        params = (ct.c_void_p * 1)(ct.addressof(ptr))
        expected = 41
        while True:
            call('cuLaunchKernel', fn, 1, 1, 1, 1, 1, 1, 0, None, params, None)
            call('cuCtxSynchronize')
            call('cuMemcpyDtoH_v2', ct.byref(result), ptr, ct.c_size_t(4))
            expected += 1
            check(result.value == expected, 'Wrong CUDA result')
            if pulse is None or not pulse(expected):
                break
        if os.getenv('OVERLAP'):
            barrier(os.environ['OVERLAP'])
        call('cuMemFree_v2', ptr)
        call('cuModuleUnload', module)
        call('cuDevicePrimaryCtxRelease_v2', dev)
    return ids


def barrier(role):
    # Both workers have live CUDA contexts (or open serial fds in the VM).
    Path(role + '.live').touch(exist_ok=False)
    other = 'right' if role == 'left' else 'left'
    for _ in range(150):
        if Path(other + '.live').exists():
            time.sleep(0.3)
            return
        time.sleep(0.1)
    raise RuntimeError('Neighbor failed to start')


def join(role, nonce):
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as sock:
        sock.settimeout(12)
        until = time.monotonic() + (155 if role == 'deny' else 20)
        while True:
            try:
                sock.connect('\0pbs-hybrid-' + nonce)
                break
            except ConnectionRefusedError:
                check(time.monotonic() < until, 'Operator helper did not start')
                time.sleep(0.25)
        check(struct.unpack('3i', sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1] == 0,
              'Expected root helper')
        sock.sendall(role.encode())
        sock.sendall(b'blocked')
        ident = int(sock.recv(32))
        check(ident > 0 and '0::/pbs-test-' + nonce + '-' + role in
              Path('/proc/self/cgroup').read_text().splitlines(), 'Wrong v2 group')
        return ident


def worker(role, nonce, vm):
    before = legacy()
    ident = None
    if role not in ('baseline', 'control'):
        ident = join(role, nonce)
        check(legacy() == before, 'v1 controller changed')
    exercise(ROLES[role], role, vm)
    check(legacy() == before, 'v1 changed during test')
    print('PASS', role, 'grants', ROLES[role], 'program', ident, flush=True)


def exercise(allowed, role, vm):
    held = []
    for i in range(2):
        path = '/dev/ttyS%d' % (2 + i) if vm else '/dev/nvidia%d' % i
        for mode in (os.O_RDONLY, os.O_WRONLY, os.O_RDWR):
            try:
                fd = os.open(path, mode | os.O_NONBLOCK | os.O_NOCTTY)
            except OSError as exc:
                check(i not in allowed and exc.errno == errno.EPERM,
                      'Unexpected open failure on device %d (%s)' % (i, exc))
            else:
                check(i in allowed, 'Unexpected access to device %d' % i)
                held.append(fd)
    if vm and role in ('left', 'right'):
        barrier(role)
    for fd in held:
        os.close(fd)
    if not vm:
        cards = json.loads(os.environ['CARDS'])
        grants = [cards[i] for i in allowed]
        masks = [('unset', None), ('assigned', ','.join(grants))]
        if len(grants) < 2:
            masks += [('foreign', ','.join(x for x in cards if x not in grants)),
                      ('forced', ','.join(cards)), ('reverse', ','.join(reversed(cards)))]
        for mode, mask in masks:
            env = dict(os.environ, EXPECTED=json.dumps(grants), CUDA_CACHE_DISABLE='1')
            env.pop('OVERLAP', None)
            if role in ('left', 'right') and mode == 'unset':
                env['OVERLAP'] = role
            if mask is None:
                env.pop('CUDA_VISIBLE_DEVICES', None)
            else:
                env['CUDA_VISIBLE_DEVICES'] = mask
            ids = json.loads(sp.check_output(PYTHON + ['cuda'], env=env, timeout=30).decode())
            check(set(ids) <= set(grants), 'Unauthorized CUDA UUID')
            if mode in ('assigned', 'unset'):
                check(sorted(ids) == sorted(grants), 'Assigned CUDA UUIDs missing')
            if mode == 'foreign':
                check(not ids, 'Foreign UUID visible')


def run(nonce, vm):
    check(os.uname().nodename.split('.')[0] == ('pbs-lab' if vm else os.environ['TEST_HOST']),
          'Unexpected execution host')
    check(re.fullmatch('R[0-9]+', os.environ['PBS_QUEUE']), 'Reservation required')
    legacy()
    if not vm:
        xml = ET.fromstring(sp.check_output(['/usr/bin/nvidia-smi', '-q', '-x'], timeout=10))
        gpus = xml.findall('gpu')
        check(len(gpus) == 2 and all(x.findtext('product_name') == 'NVIDIA L40' for x in gpus),
              'Expected two L40 cards')
        by_minor = {int(g.findtext('minor_number')): g.findtext('uuid') for g in gpus}
        cards = [by_minor[0], by_minor[1]]
        check(len(set(cards)) == 2 and sorted(cards) ==
              sorted(os.environ['CUDA_VISIBLE_DEVICES'].split(',')), 'Expected two PBS UUIDs')
        os.environ['CARDS'] = json.dumps(cards)
    def start(role):
        return sp.Popen(PYTHON + [role, nonce, 'vm' if vm else 'live'])
    def wait(process, timeout=60):
        try:
            check(process.wait(timeout=timeout) == 0, 'Worker failed')
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
    wait(start('baseline'))
    Path('ready').touch(exist_ok=False)
    wait(start('deny'), 195)
    left, right = start('left'), None
    try:
        for _ in range(150):
            if Path('left.live').exists() or left.poll() is not None:
                break
            time.sleep(0.05)
        check(Path('left.live').exists(), 'First worker did not acquire GPU')
        right = start('right')
        wait(left)
        wait(right)
    finally:
        for proc in (left, right):
            if proc and proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=5)
    for role in ('both', 'reuse', 'control'):
        wait(start(role))
    print('PASS hybrid matrix', 'VM serial' if vm else 'physical L40', flush=True)


if __name__ == '__main__':
    check(os.getuid() != 0, 'Run probes as the PBS job owner')
    if sys.argv[1] == 'cuda':
        print(json.dumps(cuda()))
    elif sys.argv[1] == 'run':
        run(sys.argv[2], sys.argv[3] == 'vm')
    else:
        worker(sys.argv[1], sys.argv[2], sys.argv[3] == 'vm')
