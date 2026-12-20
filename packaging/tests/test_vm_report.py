"""Negative checks for the post-signing evidence gate."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from release import digest
from versioning import root, version
from vm_report import COMMON, V1, V2, check_log, check_server, select_attempt


class EvidenceTests(unittest.TestCase):
    fingerprint = "A" * 40
    boot = "reboot: Power down"

    def setUp(self):
        self.hashes = {"SHA256SUMS": "b" * 64, "candidate.zip": "c" * 64}
        self.serial = "\n".join(
            [
                "LAB_BOOT Rocky Linux release 8.10 (Green Obsidian) kernel Enforcing",
                "lo  UNKNOWN 192.0.2.40/32",
                "PASS native root and no chroot",
                "PASS signed release and all 10 RPM signatures",
                "[GNUPG:] VALIDSIG signing-key " + self.fingerprint,
                *["Header V4 RSA/SHA256 Signature, key ID abcd1234: OK"] * 10,
                *[value + "  " + name for name, value in self.hashes.items()],
                "pbs_version = " + version,
                "PASS standalone client install",
                "PASS guest client",
                "LAB_RC=0",
            ]
        )

    def test_require_all_checks(self):
        def verify(log):
            return check_log(log, self.boot, "8", "client", self.fingerprint, self.hashes)

        self.assertEqual(verify(self.serial), ("8.10", "kernel", 0))
        for line in self.serial.splitlines():
            with self.subTest(line=line), self.assertRaises(ValueError):
                verify(self.serial.replace(line, "", 1))
        for marker in ("LAB_RC=1", "FAIL", "scriptlet failed"):
            with self.assertRaises(ValueError):
                verify(self.serial + "\n" + marker)

    def test_reject_wrong_inputs(self):
        for el, role, key, boot in [
            ("9", "client", self.fingerprint, self.boot),
            ("8", "execution", self.fingerprint, self.boot),
            ("8", "client", "B" * 40, self.boot),
            ("8", "client", self.fingerprint, "Kernel panic"),
        ]:
            with self.assertRaises(ValueError):
                check_log(self.serial, boot, el, role, key, self.hashes)

    def test_both_hierarchies_require_matching_kernel_and_job_evidence(self):
        for case, markers, fs, hook, leaf in [
            ("v1", V1, "tmpfs", "pbs_cgroups.PY", "/pbs_jobs.service/jobid/3.pbs-lab"),
            (
                "v2",
                V2,
                "cgroup2fs",
                "pbs_cgroups_v2.PY",
                "/system.slice/pbsjobsv2.service/job-5.pbs-lab",
            ),
        ]:
            checksum = digest((root / "src/hooks/cgroups" / hook).read_bytes())
            serial = "\n".join(
                [
                    *COMMON,
                    *markers,
                    f"PASS {hook[:-3]} control synchronized enabled",
                    f"PASS {hook[:-3]} control synchronized disabled",
                    fs,
                    "libpython3.6m.so libpq.so.5",
                    *[f"Ran {n} tests\nOK" for n in (30, 8, 3)],
                    checksum + "  /var/spool/pbs/mom_priv/hooks/" + hook,
                    "exit 0 memory event False",
                    "exit 137 memory event True",
                    "exit 0 memory event False",
                ]
            )
            boot = f"oom_memcg={leaf},\nMemory cgroup out of memory: Killed process"
            self.assertEqual(check_server(serial, boot, case, "8"), 41)
            for bad in (fs, "exit 137", markers[-1], checksum, "PASS PBS stopped"):
                with self.subTest(case=case, missing=bad), self.assertRaises(ValueError):
                    check_server(serial.replace(bad, ""), boot, case, "8")
            for bad in ("", boot * 2, boot.replace(leaf, "/unrelated")):
                with self.assertRaises(ValueError):
                    check_server(serial, bad, case, "8")

    def test_attempts_are_bound_to_signed_artifact_and_target(self):
        with tempfile.TemporaryDirectory() as name:
            directory = Path(name)
            for attempt in ("9", "10"):
                (directory / ("vm-111-8-compat-" + attempt)).mkdir()
            self.assertEqual(
                select_attempt(directory, "111", "8", "compat").name, "vm-111-8-compat-10"
            )
            for args in [("112", "8", "compat"), ("111", "9", "compat"), ("111", "8", "hardened")]:
                with self.assertRaises(ValueError):
                    select_attempt(directory, *args)


if __name__ == "__main__":
    unittest.main()
