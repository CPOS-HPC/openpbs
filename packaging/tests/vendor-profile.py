"""Exercise the vendor gate using copies of the pinned metadata."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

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

    def test_native_elf_policy(self):
        extra = '/opt/pbs/lib/libpbsjson.so.0.0.0'
        self.candidate['elf'][extra] = deepcopy(self.ref['elf']['/opt/pbs/lib/libpbs.so.0.0.0'])
        for role in vendor.roles:
            self.candidate['roles'][role].append(extra)
        vendor.compare_native(self.ref, self.candidate, 'el9')
        with patch.object(vendor, 'linker_path_tag', return_value='RPATH'):
            vendor.compare_native(self.ref, self.candidate, 'el10')
        for item in self.candidate['elf'].values():
            item['paths'] = [p.replace('RPATH=', 'RUNPATH=') for p in item['paths']]
        with patch.object(vendor, 'linker_path_tag', return_value='RUNPATH'):
            vendor.compare_native(self.ref, self.candidate, 'el10')
            binary = self.candidate['elf']['/opt/pbs/bin/pbs_attach']
            for path in ['RUNPATH=/tmp', 'RPATH=/opt/pbs/lib']:
                binary['paths'] = [path]
                with self.assertRaisesRegex(SystemExit, 'Library path mismatch'):
                    vendor.compare_native(self.ref, self.candidate, 'el10')

    def test_native_linker_probe(self):
        self.assertIn(vendor.linker_path_tag(), ('RPATH', 'RUNPATH'))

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
