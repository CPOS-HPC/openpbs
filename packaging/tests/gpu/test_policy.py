"""Offline tests of the grant validator. These do not emulate CUDA."""
import os
import unittest
from unittest.mock import patch

from smoke import inventory, main, verify


class GrantPolicy(unittest.TestCase):
    devices = {'nvidia0': ('GPU-a', 195, 0), 'nvidia3': ('GPU-b', 195, 3)}
    rules = ['c 195:255 rwm', 'c 195:3 rwm', 'c 1:* rwm']
    probe = dict(opened=['nvidia3'], visible=['GPU-b'], cuda=['GPU-b'])

    def test_cpu(self):
        self.assertEqual(verify([], self.devices, ['c 1:* rwm'],
                                dict(opened=[], visible=[], cuda=[]), 0), set())

    def test_noncontiguous_grant(self):
        self.assertEqual(verify(['nvidia3'], self.devices, self.rules, self.probe, 1), {'GPU-b'})

    def test_duplicate_grant(self):
        with self.assertRaises(RuntimeError):
            verify(['nvidia3', 'nvidia3'], self.devices, self.rules, self.probe, 1)

    def test_local_only(self):
        for name in ('PBS_DEFAULT', 'PBS_CONF_FILE', 'PBS_SERVER', 'PBS_PRIMARY', 'PBS_SECONDARY'):
            with self.subTest(name=name), patch.dict(os.environ, {'OPENPBS_GPU_LAB': 'lab',
                                                                  name: 'other'}, clear=True), \
                    patch('smoke.socket.gethostname', return_value='lab'), \
                    patch('smoke.os.geteuid', return_value=0), \
                    patch('smoke.Path.is_dir', return_value=True), patch('smoke.output') as command:
                with self.assertRaisesRegex(RuntimeError, 'routing overrides'):
                    main()
                command.assert_not_called()

    def test_inventory(self):
        xml = ('<gpu><minor_number>{}</minor_number><uuid>{}</uuid>'
               '<mig_mode><current_mig>{}</current_mig></mig_mode></gpu>')
        a = 'GPU-aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'
        b = 'GPU-bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb'
        first = xml.format(0, a, 'Disabled')
        for minor, uuid, mode in [(3, b, 'Disabled'), (3, b, 'Enabled'), (3, a, 'Disabled'),
                                  (0, b, 'Disabled'), (3, '', 'Disabled')]:
            report = '<root>' + first + xml.format(minor, uuid, mode) + '</root>'
            with self.subTest(report=report), patch('smoke.output', return_value=report):
                if (minor, uuid, mode) == (3, b, 'Disabled'):
                    self.assertEqual(inventory(), {'nvidia0': a, 'nvidia3': b})
                else:
                    with self.assertRaises(RuntimeError):
                        inventory()

    def test_multi(self):
        pair = ['GPU-b', 'GPU-a']
        names = ['nvidia3', 'nvidia0']
        self.assertEqual(verify(names, self.devices, self.rules + ['c 195:0 rw'],
                                dict(opened=names, visible=pair, cuda=pair), 2), set(pair))

    def test_deny_extra_permissions(self):
        for rule in ('a *:* rwm', 'c 195:* r', 'c *:0 w', 'c 195:0 rw'):
            with self.subTest(rule=rule), self.assertRaises(RuntimeError):
                verify(['nvidia3'], self.devices, self.rules + [rule], self.probe, 1)

    def test_wrong_device_and_empty_job_view(self):
        for key in self.probe:
            for value in ([], ['GPU-a'], self.probe[key] * 2):
                with self.subTest(key=key, value=value), self.assertRaises(RuntimeError):
                    verify(['nvidia3'], self.devices, self.rules, dict(self.probe, **{key: value}), 1)


if __name__ == '__main__':
    unittest.main()
