"""Validate raw serial and kernel logs against the immutable signed release artifact."""

import argparse
import os
import re
from pathlib import Path

from release import (
    PROFILES,
    ROLES,
    TAG,
    TARGETS,
    bundle_name,
    digest,
    read_bundle,
    require,
)
from versioning import root, version

CASES = ("v1", "v2", "client", "execution")
V1 = [
    "PASS cgroups configure",
    "PASS memory reserve 512 MiB",
    "PASS memory limits and cleanup",
    "PASS insufficient inventory select=1:ncpus=1:ngpus=1",
    "PASS insufficient inventory ngpus=1",
    "PASS device setup failure, system hold",
    "PASS cgroups reset",
    "PASS v1 main",
    "PASS v1 cpu, cpuacct, cpuset",
    "PASS v1 attach",
    "PASS v1 suspend and resume",
    "PASS v1 rerun and cleanup",
    "PASS v1 serial read-only",
    "PASS extended old",
]
V2 = [
    "PASS unified CPU",
    "PASS concurrent jobs",
    "PASS rerun, attempt count",
    "PASS deletion and cleanup",
    "PASS incomplete request held",
    "PASS custom memory default",
    "PASS pbs_attach as owner",
    "PASS suspend/resume",
    "PASS periodic orphan",
    "PASS busy resize",
    "PASS ngpus definition synchronized",
    "PASS GPU request held",
    "PASS count 0",
    "PASS count 2",
    "PASS concurrent, rerun and neighbor",
    "PASS device cleanup",
    "PASS server restart",
    "PASS v2 main",
    "PASS publish mem and vmem",
    "PASS memory, custom rules",
    "PASS extended host",
    "PASS NUMA vnode",
    "PASS extended numa",
]
COMMON = [
    "PASS live single-host MoM restart",
    "PASS hooks disabled and groups clean",
    "PASS post-disable ordinary job",
    "PASS PBS stopped",
    "PASS native root and no chroot",
    "PASS native PBS daemons",
    "PASS install new",
    "PASS installed hook code/config and opt-in defaults",
    "PASS jobs",
    "PASS baseline",
    "PASS isolated pbs_python",
    "PASS hook unit suites",
    "PASS node ready before first job",
]


def select_attempt(directory, artifact, el, profile):
    prefix = f"vm-{artifact}-{el}-{profile}-"
    attempts = {}
    for item in directory.glob(prefix + "*"):
        suffix = item.name[len(prefix) :]
        require(re.fullmatch("[1-9][0-9]*", suffix) and item.is_dir(), "Invalid attempt")
        attempts[int(suffix)] = item
    require(attempts, "Missing evidence for " + prefix)
    return attempts[max(attempts)]


def check_server(serial, boot, case, el):
    hook_name = "pbs_cgroups" if case == "v1" else "pbs_cgroups_v2"
    checks = COMMON + (V1 if case == "v1" else V2)
    checks += [f"PASS {hook_name} control synchronized {state}" for state in ("enabled", "disabled")]
    for marker in checks:
        require(any(line.startswith(marker) for line in serial.splitlines()), "Missing " + marker)
    hierarchy = "tmpfs" if case == "v1" else "cgroup2fs"
    require(hierarchy in serial.splitlines(), "Wrong cgroup hierarchy")
    if case == "v1" and el != "8":
        require(
            "SYSTEMD_CGROUP_ENABLE_LEGACY_FORCE=1" in serial
            and "systemd.unified_cgroup_hierarchy=0" in serial,
            "Missing legacy boot flags",
        )
    lib = {"8": "3.6m", "9": "3.9", "10": "3.12"}[el]
    require("libpython" + lib + ".so" in serial and "libpq.so.5" in serial, "Native linkage")
    counts = [int(n) for n in re.findall(r"Ran (\d+) tests?", serial)]
    require(
        len(counts) == 3
        and all(a >= b for a, b in zip(counts, [30, 8, 3]))
        and serial.splitlines().count("OK") >= 3,
        "Incomplete hook tests",
    )
    hook = hook_name + ".PY"
    checksum = digest((root / "src/hooks/cgroups" / hook).read_bytes())
    require(checksum + "  /var/spool/pbs/mom_priv/hooks/" + hook in serial, "Wrong MoM hook")
    events = re.findall(r"exit (\d+) (?:oom_kill|memory event) (\w+)", serial)
    require(events == [("0", "False"), ("137", "True"), ("0", "False")], "Unexpected OOM sequence")
    leaf = (
        "/pbs_jobs.service/jobid/3.pbs-lab"
        if case == "v1"
        else "/system.slice/pbsjobsv2.service/job-5.pbs-lab"
    )
    require(
        boot.count("oom_memcg=") == 1
        and boot.count("oom_memcg=" + leaf + ",") == 1
        and boot.count("Memory cgroup out of memory: Killed process") == 1,
        "Kernel OOM mismatch",
    )
    return sum(counts)


def check_log(serial, boot, el, case, fingerprint, hashes):
    require(
        not re.search(
            r"^(FAIL|Traceback|LAB_RC=[1-9])|scriptlet failed|FAILED \(", serial, re.MULTILINE
        ),
        "Guest error",
    )
    require(
        "reboot: Power down" in boot
        and not re.search("soft lockup|Kernel panic|Oops:|BUG: ", boot),
        "Kernel error or unclean shutdown",
    )
    system = re.search(
        r"^LAB_BOOT Rocky Linux release (\d+\.\d+) .* (\S+) Enforcing$", serial, re.MULTILINE
    )
    require(
        system and system[1].split(".")[0] == el and (el != "8" or system[1] == "8.10"),
        "Unexpected Rocky guest or SELinux mode",
    )
    lines = serial.splitlines()
    for marker in [
        "PASS native root and no chroot",
        "PASS signed release and all 10 RPM signatures",
        "PASS guest " + case,
        "LAB_RC=0",
        "pbs_version = " + version,
    ]:
        require(marker in lines, "Missing " + marker)
    require(
        "192.0.2.40/32" in serial and re.search("^lo +", serial, re.MULTILINE), "Missing loopback"
    )
    require(
        re.findall(r"^\[GNUPG:\] VALIDSIG .* ([0-9A-F]{40})$", serial, re.MULTILINE)
        == [fingerprint],
        "Unexpected primary key",
    )
    require(
        len(
            re.findall(
                r"Header V4 RSA/SHA256 Signature, key ID [a-f0-9]+: OK", serial, re.IGNORECASE
            )
        )
        == 10,
        "Missing verified RPM signatures",
    )
    for name, sha in hashes.items():
        require(sha + "  " + name in lines, "Untested bytes for " + name)
    count = 0
    if case in ("v1", "v2"):
        count = check_server(serial, boot, case, el)
    else:
        require(f"PASS standalone {case} install" in lines, "Missing role test")
        require("oom_memcg=" not in boot, "Unexpected OOM")
    return system[1], system[2], count


def validate(directory, assets, el, profile, sha, fingerprint):
    name = bundle_name(el, profile)
    entries, info = read_bundle(assets / name, sha, el, profile)
    require(info["rpm_signing_fingerprint"] == fingerprint, "Wrong manifest fingerprint")
    hashes = {f: digest((assets / f).read_bytes()) for f in (name, "SHA256SUMS")}
    for role in ROLES:
        rpm = f"openpbs-{role}-{TAG}.{profile}.el{el}.x86_64.rpm"
        require(
            entries["RPMS/x86_64/" + rpm] == (assets / rpm).read_bytes(), "Role mismatch " + rpm
        )
    systems = set()
    counts = []
    for case in CASES:
        print("Checking", directory, el, profile, case, flush=True)
        serial = (directory / (case + ".log")).read_text()
        boot = (directory / (case + ".boot")).read_text(errors="replace")
        disks = (directory / (case + ".disks")).read_text()
        parent = "base-v1" if case == "v1" else "base-v2"
        require(
            re.findall(r"^image: (.*)$", disks, re.MULTILINE)
            == [case + ".qcow2", parent + ".qcow2", "cloud.qcow2"],
            "Wrong disk chain",
        )
        os_version, kernel, count = check_log(serial, boot, el, case, fingerprint, hashes)
        systems.add((os_version, kernel))
        if count:
            counts.append(count)
    require(len(systems) == 1 and counts[0] == counts[1], "Inconsistent guest systems or suites")
    os_version, kernel = systems.pop()
    return (
        f"| {os_version} | {profile} | {kernel} | PASS | PASS | PASS | PASS | {counts[0]} |",
        f"- `{name}`  `{hashes[name]}`",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cell", nargs=2, metavar=("EL", "PROFILE"))
    args = parser.parse_args()
    assets = Path("signed/assets")
    evidence = Path("evidence")
    env = os.environ
    sha, fingerprint, artifact = env["GITHUB_SHA"], env["FINGERPRINT"], env["SIGNED_ID"]
    require(
        re.fullmatch("[A-F0-9]{40}", fingerprint) and artifact.isdigit(), "Missing signing identity"
    )
    if args.cell:
        validate(evidence, assets, *args.cell, sha, fingerprint)
        return
    rows, hashes = [], []
    for el in TARGETS:
        for profile in PROFILES:
            directory = select_attempt(evidence, artifact, el, profile)
            row, checksum = validate(directory, assets, el, profile, sha, fingerprint)
            rows.append(row)
            hashes.append(checksum)
    run = f"https://github.com/{env['GITHUB_REPOSITORY']}/actions/runs/{env['GITHUB_RUN_ID']}"
    report = [
        f"# OpenPBS {TAG} signed RPM regression results",
        "",
        f"**{env['SIGNING_MODE'].upper()}** · 24/24 isolated installations passed · [Actions run]({run})",
        "",
        f"- Commit `{sha}`",
        f"- Signed artifact `{artifact}`",
        f"- GPG primary fingerprint `{fingerprint}`",
        f"- SHA-256 of the signed checksum list `{digest((assets / 'SHA256SUMS').read_bytes())}`",
        "",
        "| Rocky | Profile | Kernel | Server + devel v1 | Server + devel v2 | Client | Execution | Hook tests per server |",
        "|---|---|---|---|---|---|---|---|",
        *rows,
        "",
        (
            "Each guest used a fresh QEMU disk, loopback only and SELinux enforcing. Each checked the "
            "detached signature, ZIP and inner checksums, ten RPM signatures and four role hashes."
        ),
        "",
        (
            "- Both hierarchies passed fresh install, disabled defaults, job accounting, CPU affinity, "
            "memory control, attach, suspend/resume, rerun, live MoM restart, cleanup and a job after disabling hooks."
        ),
        "- Each server observed exits 0, 137, 0 and one kernel OOM kill in the expected job cgroup.",
        "- v1 passed controller membership, reservation, device restrictions and failure handling.",
        (
            "- v2 passed delegation, quota, cpuset, swap, NUMA, resize events, resource publication, "
            "device access, orphan cleanup and server restart."
        ),
        "",
        (
            "Device tests used virtual serial devices and synthetic GPU inventory. Physical GPU isolation "
            "and multi-host execution are outside this suite. Client and execution checks cover installation and version."
        ),
        "",
        "## Tested ZIP SHA-256 values",
        "",
        *hashes,
    ]
    Path("VM-REPORT.md").write_text("\n".join(report) + "\n")


if __name__ == "__main__":
    main()
