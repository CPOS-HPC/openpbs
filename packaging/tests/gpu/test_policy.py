"""Offline tests of the grant validator. These do not emulate CUDA."""
import unittest

from smoke import verify


class GrantPolicy(unittest.TestCase):
    devices = {'nvidia0': ('GPU-a', 195, 0), 'nvidia3': ('GPU-b', 195, 3)}
    rules = ['c 195:255 rwm', 'c 195:3 rwm', 'c 1:* rwm']
    probe = dict(opened=['nvidia3'], visible=['GPU-b'], cuda=['GPU-b'])

    def test_cpu(self):
        self.assertEqual(verify([], self.devices, ['c 1:* rwm'],
                                dict(opened=[], visible=[], cuda=[]), 0), set())

    def test_noncontiguous_grant(self):
        self.assertEqual(verify(['nvidia3'], self.devices, self.rules, self.probe, 1), {'GPU-b'})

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
