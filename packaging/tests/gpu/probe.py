"""Run inside a job as its owner. Emit only device identifiers and access results."""
import ctypes
import errno
import json
import os
from pathlib import Path
import re
import uuid


def cuda_devices():
    driver = ctypes.CDLL('libcuda.so.1')

    def check(code):
        if code:
            raise RuntimeError('CUDA driver error %d' % code)

    status = driver.cuInit(0)
    if status == 100:  # CUDA_ERROR_NO_DEVICE
        return []
    check(status)
    count = ctypes.c_int()
    check(driver.cuDeviceGetCount(ctypes.byref(count)))
    devices = []
    for i in range(count.value):
        device = ctypes.c_int()
        check(driver.cuDeviceGet(ctypes.byref(device), i))
        raw = (ctypes.c_ubyte * 16)()
        check(driver.cuDeviceGetUuid(ctypes.byref(raw), device))
        devices.append('GPU-' + str(uuid.UUID(bytes=bytes(raw))))
    return devices


def collect():
    visible = os.environ['CUDA_VISIBLE_DEVICES'].split(',')
    if visible == ['']:
        visible = []
    if not all(re.fullmatch('GPU-[0-9a-fA-F-]{36}', value) for value in visible):
        raise RuntimeError('Unexpected physical GPU identifier format')
    opened = []
    for path in Path('/dev').glob('nvidia[0-9]*'):
        if not re.fullmatch('nvidia[0-9]+', path.name):
            continue
        try:
            fd = os.open(str(path), os.O_RDWR)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EPERM):
                raise
        else:
            os.close(fd)
            opened.append(path.name)
    return dict(visible=visible, cuda=cuda_devices(), opened=opened)


if __name__ == '__main__':
    print(json.dumps(collect()))
