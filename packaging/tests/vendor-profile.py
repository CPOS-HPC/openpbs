"""Exercise the vendor gate using copies of the pinned metadata."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import vendor


class VendorGate(unittest.TestCase):
    def setUp(self):
        self.ref = json.loads(vendor.reference.read_text())
        self.candidate = deepcopy(self.ref)

    def test_reference(self):
        vendor.compare(self.ref, self.candidate)

    def test_drift(self):
        for field in ['flags', 'paths', 'producers', 'libs']:
            with self.subTest(field=field):
                observed = deepcopy(self.ref)
                observed['elf']['/opt/pbs/sbin/pbs_server.bin'][field] = 'changed'
                with self.assertRaisesRegex(SystemExit, field):
                    vendor.compare(self.ref, observed)

    def test_wrong_home_or_db_user(self):
        self.candidate['scriptlets']['server'] = 'changed'
        with self.assertRaisesRegex(SystemExit, 'scriptlets'):
            vendor.compare(self.ref, self.candidate)

    def test_missing_json(self):
        with self.assertRaisesRegex(SystemExit, 'Missing JSON'):
            vendor.compare(self.ref, self.candidate, downstream=True)

    def test_missing_role_file(self):
        self.candidate['roles']['client'].pop()
        with self.assertRaisesRegex(SystemExit, 'roles'):
            vendor.compare(self.ref, self.candidate)


if __name__ == '__main__':
    unittest.main()
