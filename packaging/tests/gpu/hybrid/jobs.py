"""One unprivileged PBS payload per job. The rerun reuses the same script."""
import json
import os
from pathlib import Path
import re
import runpy
import select
import socket
import struct
import subprocess
import sys
import time

probe = runpy.run_path(str(Path(__file__).with_name('probe.py')))
check = probe['check']


def member(expected):
    check('0::' + expected in Path('/proc/self/cgroup').read_text().splitlines(),
          'Wrong v2 membership')


def wait_for(path, seconds):
    until = time.monotonic() + seconds
    while not path.is_file():
        check(time.monotonic() < until and not Path('stop').exists(), 'Controller timed out')
        time.sleep(0.2)


def join(sock, tag, group):
    nonce = os.environ['TOKEN']
    sock.settimeout(20)
    sock.connect('\0pbs-lifecycle-' + nonce)
    check(struct.unpack('3i', sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1] == 0,
          'Expected privileged helper')
    sock.sendall(tag.encode())
    sock.sendall(b'blocked')
    program = int(sock.recv(32))
    check(program > 0, 'No program ID')
    expected = '/pbs-life-' + nonce + '/' + group
    member(expected)
    print('JOIN', tag, program, flush=True)
    return expected


def run(tag, index, vm, deny):
    old = probe['legacy']()
    job = os.environ['PBS_JOBID']
    cards = json.loads(os.environ['CARDS'])
    if not deny:
        probe['exercise']([index], tag, vm)
        check(old == probe['legacy'](), 'v1 baseline changed')
        Path(tag + '.ready').write_text(str(index))
        print('PASS', tag, 'baseline, minor', index, flush=True)
        wait_for(Path(tag + '.go'), 330)
        if tag in ('A', 'B'):
            subprocess.check_call([sys.executable, '-ISB', __file__, 'deny'], timeout=50)
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as sock:
        name = 'deny-' + tag if deny else tag
        group = name if deny else 'job-' + job
        path = join(sock, name, group)
        check(old == probe['legacy'](), 'v1 changed during join')
        probe['exercise']([] if deny else [index], name, vm)
        # All opens, including EPERM checks, run again in a fresh descendant.
        env = dict(os.environ, GROUP=path)
        subprocess.check_call([sys.executable, '-ISB', __file__, 'child'] +
                              (['deny'] if deny else []), env=env, timeout=35)
        check(old == probe['legacy'](), 'v1 changed during checks')
        print('PASS', name, 'opens, masks, inheritance', flush=True)
        if deny:
            return
        deadline = time.monotonic() + 300

        def pulse(value):
            check(time.monotonic() < deadline and not Path('stop').exists(), 'Worker timeout')
            check(not select.select([sock], [], [], 0)[0], 'Helper disconnected')
            member(path)
            check(old == probe['legacy'](), 'Unexpected v1 migration')
            with open(tag + '.ticks', 'a') as stream:
                print(time.monotonic(), os.getpid(), value, file=stream)
            if tag == 'C' and Path('C.fail').exists():
                print('Expected exit 33 with active context', flush=True)
                os._exit(33)
            time.sleep(0.25)
            return not (tag == 'B' and Path('B.end').exists())

        if vm:
            with open('/dev/ttyS%d' % (index + 2), 'rb', buffering=0):
                count = 42
                while pulse(count):
                    count += 1
        else:
            os.environ.pop('CUDA_VISIBLE_DEVICES', None)
            os.environ.pop('OVERLAP', None)
            os.environ.update(EXPECTED=json.dumps([cards[index]]), CUDA_CACHE_DISABLE='1')
            check(probe['cuda'](pulse) == [cards[index]], 'Unexpected live CUDA UUID')
        check(tag == 'B', 'Unexpected normal exit')
        print('PASS B normal exit', flush=True)


def main():
    vm = os.environ['MODE'] == 'vm'
    check(os.getuid() != 0 and os.uname().nodename.split('.')[0] == os.environ['TEST_HOST']
          and re.fullmatch('R[0-9]+', os.environ['PBS_QUEUE']), 'Expected a reserved job')
    tag = os.environ['LABEL']
    if tag == 'A' and Path('rerun').exists():
        tag = 'A2'
    cards = json.loads(Path('cards.json').read_text())
    os.environ['CARDS'] = json.dumps(cards)
    index = cards.index(os.environ['CUDA_VISIBLE_DEVICES'])
    if sys.argv[1] == 'child':
        member(os.environ['GROUP'])
        probe['legacy']()
        probe['exercise']([] if 'deny' in sys.argv else [index], tag, vm)
    else:
        run(tag, index, vm, sys.argv[1] == 'deny')


if __name__ == '__main__':
    main()
