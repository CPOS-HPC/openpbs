"""Boot independent offline Rocky guests with two null serial device fixtures."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess as sp
import sys
import time


def boot(name, parent):
    print("Starting", name, "from", parent, flush=True)
    disk = name + ".qcow2"
    sp.run(
        [
            "qemu-img",
            "create",
            "-q",
            "-f",
            "qcow2",
            "-F",
            "qcow2",
            "-b",
            parent + ".qcow2",
            disk,
            "30G",
        ],
        check=True,
    )
    prefix = evidence / name
    with prefix.with_suffix(".disks").open("w") as disks:
        sp.run(["qemu-img", "info", "--backing-chain", disk], stdout=disks, check=True)
    console = prefix.with_suffix(".log")
    kernel = prefix.with_suffix(".boot")
    errors = prefix.with_suffix(".err")
    cmd = [
        "qemu-system-x86_64",
        "-nodefaults",
        "-no-user-config",
        "-machine",
        "pc",
        "-accel",
        accelerator,
        "-cpu",
        cpu,
        "-smp",
        "2",
        "-m",
        "4096",
        "-device",
        "virtio-rng-pci",
        "-display",
        "none",
        "-monitor",
        "none",
        "-nic",
        "none",
        "-no-reboot",
        "-drive",
        f"file={disk},if=virtio,format=qcow2",
        "-drive",
        "file=seed.iso,format=raw,media=cdrom,readonly=on,index=2",
        "-drive",
        "file=lab.iso,format=raw,media=cdrom,readonly=on,index=3",
        "-serial",
        f"file:{kernel}",
        "-serial",
        "stdio",
        "-serial",
        "null",
        "-serial",
        "null",
    ]
    if os.environ["EL"] != "8":
        cmd.extend(["-device", "VGA"])
    with console.open("wb") as out, errors.open("wb") as err:
        proc = sp.Popen(cmd, stdin=sp.PIPE, stdout=out, stderr=err)
        try:
            for _ in range(480):
                if proc.poll() is not None:
                    raise RuntimeError(f"{name} exited before initialization")
                if b"LAB_READY" in console.read_bytes():
                    break
                time.sleep(1)
            else:
                raise TimeoutError(f"{name} failed to boot")
            # Always power off after the test. Require a zero status before accepting logs.
            proc.stdin.write(
                (
                    f"bash /lab/packaging/tests/vm/release/guest.sh {name}\n"
                    "sync; systemctl poweroff\n"
                ).encode()
            )
            proc.stdin.flush()
            if proc.wait(timeout=2400) or console.read_text().splitlines().count("LAB_RC=0") < 1:
                raise RuntimeError(f"Guest failed: {name}")
            lines = console.read_text().splitlines()
            if f"PASS guest {name}" not in lines or any(
                line.startswith(("FAIL", "LAB_RC=")) and line != "LAB_RC=0" for line in lines
            ):
                raise RuntimeError(f"Missing successful completion: {name}")
            if "reboot: Power down" not in kernel.read_text(errors="replace"):
                raise RuntimeError(f"Unclean shutdown: {name}")
        except BaseException:
            proc.kill()
            proc.wait()
            for path in (console, errors, kernel):
                if path.exists():
                    print(path.name, path.read_text(errors="replace")[-1800:], flush=True)
            raise
        finally:
            proc.stdin.close()
    Path(disk).chmod(0o400)
    print("Passed", name, flush=True)


if __name__ == "__main__":
    evidence = Path(sys.argv[1])
    accelerator, cpu = "kvm", "host"
    if not os.access("/dev/kvm", os.R_OK | os.W_OK):
        accelerator = "tcg,thread=multi"
        cpu = "max,-adx" if os.environ["EL"] == "10" else "Nehalem"
    print("QEMU", accelerator, cpu, flush=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        for pair in (("base-v1", "base-v2"), ("v1", "v2"), ("client", "execution")):
            results = [
                pool.submit(
                    boot,
                    case,
                    "cloud"
                    if case.startswith("base-")
                    else "base-v1"
                    if case == "v1"
                    else "base-v2",
                )
                for case in pair
            ]
            for result in results:
                result.result()
