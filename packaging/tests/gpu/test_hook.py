"""Run the shipped hook method with synthetic PBS events and device grants."""
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import Mock, patch


class HookEnvironment(unittest.TestCase):
    def setUp(self):
        self.pbs = Mock()
        self.env = {'PRIVATE_TEST_KEY': 'synthetic-marker', 'CUDA_VISIBLE_DEVICES': 'stale'}
        self.pbs.event.return_value.env = self.env
        source = Path(__file__).resolve().parents[3] / 'src/hooks/cgroups/pbs_cgroups.PY'
        with patch.dict(sys.modules, pbs=self.pbs):
            hook = runpy.run_path(str(source))
        cls = hook['CgroupUtils']
        self.group = cls.__new__(cls)
        self.group.subsystems = ['devices']
        self.devices = {'nvidia0': {'uuid': 'GPU-a'}, 'nvidia3': {'uuid': 'GPU-b'}}

    def test_only_granted_devices(self):
        for names, expected in [([], ''), (['nvidia3'], 'GPU-b'),
                                (['nvidia3', 'nvidia0'], r'GPU-b\,GPU-a')]:
            with self.subTest(names=names):
                self.group.assigned_resources = {'device_names': names}
                self.group.setup_job_devices_env(self.devices)
                self.assertEqual(self.env['CUDA_VISIBLE_DEVICES'], expected)
                self.assertEqual(self.env['PRIVATE_TEST_KEY'], 'synthetic-marker')
                logged = str(self.pbs.logmsg.call_args_list)
                self.assertFalse('PRIVATE_TEST_KEY' in logged or 'synthetic-marker' in logged,
                                 'Job environment reached a hook log call')

    def test_no_assignment(self):
        self.group.assigned_resources = {}
        self.group.setup_job_devices_env(self.devices)
        self.assertEqual(self.env['CUDA_VISIBLE_DEVICES'], '')

    def test_disabled_controller(self):
        self.group.subsystems = []
        self.group.assigned_resources = {}
        self.group.setup_job_devices_env(self.devices)
        self.assertEqual(self.env['CUDA_VISIBLE_DEVICES'], 'stale')


if __name__ == '__main__':
    unittest.main()
