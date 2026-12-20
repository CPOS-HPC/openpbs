"""Negative checks for the post-signing evidence gate."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from vm_report import check_log, select_attempt, version


class EvidenceTests(unittest.TestCase):
    fingerprint = "A" * 40
    hashes = {"SHA256SUMS": "b" * 64, "candidate.zip": "c" * 64}
    boot = "reboot: Power down"

    def setUp(self):
        self.serial = "\n".join([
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
        ])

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

    def test_attempts_are_bound_to_signed_artifact_and_target(self):
        with tempfile.TemporaryDirectory() as name:
            directory = Path(name)
            for attempt in ("9", "10"):
                (directory / ("vm-111-8-compat-" + attempt)).mkdir()
            self.assertEqual(select_attempt(directory, "111", "8", "compat").name, "vm-111-8-compat-10")
            for args in [("112", "8", "compat"), ("111", "9", "compat"), ("111", "8", "hardened")]:
                with self.assertRaises(ValueError):
                    select_attempt(directory, *args)


if __name__ == "__main__":
    unittest.main()
