"""Two independent QEMU guests connected only by an anonymous socketpair."""
import socket
import sys
import subprocess
from pathlib import Path

launch = str(Path(__file__).resolve().with_name('launch.sh'))
parent = sys.argv[1] if len(sys.argv) > 1 else "golden"
left, right = socket.socketpair()
guests = []
for name, end in [('controller', left), ('peer', right)]:
    fd = end.fileno()
    guests.append(subprocess.Popen([launch, name, parent, str(fd)], pass_fds=(fd,)))
    end.close()
results = [guest.wait() for guest in guests]
if any(results):
    raise SystemExit(str(results))
