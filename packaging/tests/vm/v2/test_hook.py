"""Offline checks of the shipped hook. The VM gate covers kernel writes."""
from pathlib import Path
import runpy
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

SOURCE = Path(__file__).resolve().parents[4] / 'src/hooks/cgroups'


class V2(unittest.TestCase):
    def setUp(self):
        self.pbs = Mock()
        self.pbs.size_to_kbytes.side_effect = int
        with patch.dict(sys.modules, pbs=self.pbs):
            self.hook = runpy.run_path(str(SOURCE / 'pbs_cgroups_v2.PY'))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.hook['leaf'].__globals__['BASE'] = self.root

    def test_opt_in(self):
        for name in ('pbs_cgroups', 'pbs_cgroups_v2'):
            self.assertIn('enabled=false', (SOURCE / (name + '.HK')).read_text().splitlines())

    def test_names(self):
        for name in ('1.server', '2[3].node.local'):
            self.assertEqual(self.hook['leaf'](name), self.root / ('job-' + name))
        for name in ('../bad', '3.server/../manager', 'manager', '2[].server', '3.'):
            with self.assertRaises(ValueError):
                self.hook['leaf'](name)

    def test_chunks(self):
        chunk = SimpleNamespace(vnode_name='host', chunk_resources=dict(ncpus=1, mem=32768))
        job = SimpleNamespace(exec_vnode=SimpleNamespace(chunks=[chunk, chunk]))
        self.assertEqual(self.hook['allocation'](job, 'host'), (2, 67108864))
        with self.assertRaises(ValueError):
            self.hook['allocation'](job, 'other')
        for resources in (dict(ncpus=1), dict(mem=64), dict(ncpus=1, mem=64, ngpus=1)):
            chunk.chunk_resources = resources
            with self.assertRaises(ValueError):
                self.hook['allocation'](job, 'host')

    def test_disjoint_cpus(self):
        (self.root / 'cpuset.cpus.effective').write_text('0-2,4,8')
        (self.root / 'cpuset.mems.effective').write_text('0-1')
        other = self.hook['leaf']('1.server')
        other.mkdir()
        (other / 'cpuset.cpus').write_text('1-2,4')
        group = self.hook['leaf']('2.server')
        with self.assertRaises(ValueError):
            self.hook['create'](group, 3, 67108864)
        self.assertFalse(group.exists())
        with patch.object(Path, 'mkdir', autospec=True, side_effect=self._make_leaf):
            self.hook['create'](group, 2, 67108864)
        self.assertEqual((group / 'cpuset.cpus').read_text(), '0,8')
        self.assertEqual((group / 'cpu.max').read_text(), '200000 100000')
        self.hook['attach'](group, 1000, 2, 67108864)
        self.assertEqual((group / 'cgroup.procs').read_text(), '1000')
        (group / 'memory.swap.max').write_text('max')
        with self.assertRaises(ValueError):
            self.hook['attach'](group, 2000, 2, 67108864)
        self.assertEqual((group / 'cgroup.procs').read_text(), '1000')

    @staticmethod
    def _make_leaf(path):
        import os
        os.mkdir(str(path))
        (path / 'cpuset.cpus.effective').write_text('0,8')

    def test_busy_leaf(self):
        group = self.hook['leaf']('2.server')
        group.mkdir()
        (group / 'cgroup.events').write_text('populated 1\nfrozen 0\n')
        with self.assertRaises(ValueError):
            self.hook['remove'](group)
        self.assertTrue(group.exists())

    def test_v1_conflict(self):
        self.pbs.get_pbs_conf.return_value = {'PBS_HOME': str(self.root)}
        legacy = self.root / 'mom_priv/hooks/pbs_cgroups.HK'
        legacy.parent.mkdir(parents=True)
        legacy.write_text('hook_name=pbs_cgroups\n')
        with self.assertRaisesRegex(ValueError, 'legacy'):
            self.hook['check_host']()


if __name__ == '__main__':
    unittest.main()
