"""Policy and event contract shared with the v1 site hook. No privileges needed."""
import json
from pathlib import Path
import runpy
import sys
import tempfile
from types import SimpleNamespace as Row
import unittest
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ET

from test_gpu import evaluate

SRC = Path(__file__).resolve().parents[4] / 'src/hooks/cgroups'


def events(name):
    rows = (SRC / (name + '.HK')).read_text().splitlines()
    return set(dict(row.split('=', 1) for row in rows)['event'].split(','))


class Policy(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pbs = pbs = Mock()
        pbs.get_local_nodename.return_value = 'lab'
        pbs.get_pbs_conf.return_value = dict(PBS_HOME=tmp.name)
        pbs.size_to_kbytes.side_effect = lambda x: int(str(x).replace('kb', ''))
        pbs.size.side_effect = pbs.select.side_effect = str
        pbs.duration.side_effect = pbs.pbs_int.side_effect = int
        pbs.ND_OFFLINE, pbs.ND_FREE = 1, 0
        with patch.dict(sys.modules, pbs=pbs):
            self.h = runpy.run_path(str(SRC / 'pbs_cgroups_v2.PY'))['main'].__globals__
        self.capacity = self.h['capacity']
        self.h.update(ROOT=self.root.parent, BASE=self.root, SYS=self.root/'sys', STATE=self.root/'state',
                      secure_state=Mock(), capacity=lambda: dict(memory=1<<30, memsw=1<<29,
                                                                hugetlb=1<<24))
        self.group = self.h['leaf']('1.lab')
        self.job = Row(id='1.lab', resources_used={}, Resource_List={})
        self.e = Row(job=self.job, type=pbs.EXECJOB_BEGIN, vnode_list={})
        self.cfg = self.h['CFG']
        self.cg = self.cfg['cgroup']

    def put(self, **values):
        for k, v in values.items():
            path = self.root/k
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(str(v))

    def plan(self, **values):
        self.job.exec_vnode = Row(chunks=[Row(vnode_name='lab', chunk_resources=values)])
        return self.h['job_plan'](self.job, 'lab')

    def test_shipped_contract(self):
        self.assertEqual(events('pbs_cgroups'), events('pbs_cgroups_v2'))
        for name in ['pbs_cgroups', 'pbs_cgroups_v2']:
            cfg = json.loads((SRC/(name+'.CF')).read_text())
            self.h['policy'](cfg)
        for invalid in [dict(enabled='false'), dict(placement_type='bad'),
                        dict(cgroup_prefix='../x'), dict(cgroup=dict(cpu=dict(cfs_period_us=0))),
                        dict(cgroup=dict(memory=dict(swappiness=0))),
                        dict(cgroup=dict(cpuset=dict(mem_hardwall=True)))]:
            with self.assertRaises(ValueError):
                self.h['policy'](invalid)

    def test_selectors(self):
        for cfg, result in [({'run_only_on_hosts':['lab']}, True),
                            ({'run_only_on_hosts':['other']}, False),
                            ({'exclude_hosts':['lab']}, False),
                            ({'exclude_vntypes':['special']}, False),
                            ({'cgroup':{'cpu':{'exclude_hosts':['lab']}}}, True)]:
            self.put(**{'mom_priv/hooks/pbs_cgroups_v2.CF':json.dumps(cfg),
                        'mom_priv/vntype':'special'})
            self.assertEqual(self.h['configure'](self.e), result)
        self.assertFalse(self.h['enabled']('cpu'))

    def test_memory(self):
        self.cg['memory']['default'] = '256MB'
        self.cg['memsw']['enabled'] = True
        self.assertEqual(self.plan(ncpus=1)['memory'], 256 << 20)
        self.assertEqual(self.plan(ncpus=1, mem=8192, vmem=12288)['swap'], 4 << 20)
        self.assertEqual(self.plan(ncpus=1, cgswap=4096, vmem=12288)['memory'], 8 << 20)
        self.cg['memory']['soft_limit'] = True
        plan = self.plan(ncpus=1, mem=8192, vmem=12288)
        self.assertEqual((plan['memory'], plan['swap'], plan['high']), (12<<20, 0, str(8<<20)))
        for values in [dict(mem=32, vmem=16), dict(mem=32, vmem=64, cgswap=1),
                       dict(mem=1<<28), dict(mem=64, cgswap=1<<28)]:
            with self.assertRaises(ValueError):
                self.plan(ncpus=1, **values)
        self.cg['memory']['exclhost_ignore_default'] = True
        self.job.Resource_List['place'] = 'exclhost'
        self.assertEqual(self.plan(ncpus=1)['memory'], 1<<30)

    def test_fill_cgswap(self):
        self.e.type = self.pbs.QUEUEJOB
        self.job.Resource_List.update(select='2:ncpus=1:mem=1mb:vmem=2mb+1:vmem=8kb:cgswap=4kb')
        self.h['fill_cgswap'](self.e)
        self.assertEqual(self.job.Resource_List['select'],
                         '2:ncpus=1:mem=1mb:vmem=2mb:cgswap=1048576b+1:vmem=8kb:cgswap=4kb:mem=4096b')
        self.e.type = self.pbs.MODIFYJOB
        self.e.job_o = Row(Resource_List=dict(mem='1mb', vmem='4mb'))
        self.job.Resource_List = dict(mem='2mb')
        self.h['fill_cgswap'](self.e)
        self.assertEqual(self.job.Resource_List['cgswap'], '2097152b')

    def test_local_numa_chunks_and_smt(self):
        self.cfg.update(vnode_per_numa_node=True, ncpus_are_cores=True)
        self.cg['cpuset'].update(mem_fences=True, exclude_cpus=[0])
        self.put(**{'cpuset.cpus.effective':'0-3', 'cpuset.mems.effective':'0-1',
                    'sys/node/node0/cpulist':'0,2', 'sys/node/node1/cpulist':'1,3'})
        for i in range(4):
            self.put(**{'sys/cpu/cpu%d/topology/thread_siblings_list'%i:'0,2' if i%2==0 else '1,3'})
        self.job.exec_vnode = Row(chunks=[
            Row(vnode_name='other', chunk_resources=dict(ncpus=99, mem=64000)),
            Row(vnode_name='lab[1]', chunk_resources=dict(ncpus=1, mem=4096))])
        plan = self.h['job_plan'](self.job, 'lab')
        limits = self.h['settings'](self.group, plan['cpus'], plan['memory'], plan)
        self.assertEqual((limits['cpuset.cpus'], limits['cpuset.mems'], limits['cpu.max']),
                         ('1,3','1','200000 100000'))
        self.assertEqual(limits['memory.max'], str(4<<20))
        self.cfg['use_hyperthreads'] = False
        self.assertEqual(self.h['choose'](self.group, 2, None)[0], {1,2})

    def test_zero_cpu_and_huge(self):
        self.cg['cpuset']['allow_zero_cpus'] = True
        self.cg['hugetlb']['enabled'] = True
        self.h['meminfo'] = lambda: dict(Hugepagesize=2<<20)
        self.put(**{'cpuset.cpus.effective':'0-3', 'cpuset.mems.effective':'0'})
        plan = self.plan(ncpus=0, mem=8192, hpmem=2048)
        settings = self.h['settings'](self.group, 0, plan['memory'], plan)
        self.assertEqual(settings['hugetlb.2MB.max'], str(2<<20))
        self.assertEqual(settings['cpu.max'], '20000 100000')
        self.assertEqual(settings['cpu.weight'], '1')
        with self.assertRaises(ValueError):
            self.plan(ncpus=0, mem=8192, hpmem=1)

    def test_resize_and_rollback(self):
        self.put(**{'cpuset.cpus.effective':'0-2', 'cpuset.mems.effective':'0',
                    'job-1.lab/cpuset.cpus':'0', 'job-1.lab/cpuset.mems':'0',
                    'job-1.lab/cpu.weight':100, 'job-1.lab/cpu.max':'100000 100000',
                    'job-1.lab/memory.high':'max', 'job-1.lab/memory.swap.max':0,
                    'job-1.lab/memory.max':65536,'job-1.lab/memory.current':4096,
                    'job-1.lab/memory.swap.current':0,'job-2.lab/cpuset.cpus':'1'})
        self.e.type = self.pbs.EXECJOB_RESIZE
        self.h['gpu_inventory'] = Mock(return_value=None)
        self.plan(ncpus=2, mem=128)
        self.h['dispatch'](self.e)
        self.assertEqual((self.group/'cpuset.cpus').read_text(), '0,2')
        self.assertEqual((self.group/'memory.max').read_text(), '131072')
        self.plan(ncpus=1, mem=64)
        self.h['verify_limits'] = Mock(side_effect=[ValueError('readback'), None])
        with self.assertRaisesRegex(ValueError,'readback'):
            self.h['dispatch'](self.e)
        self.assertEqual((self.group/'cpuset.cpus').read_text(), '0,2')
        self.assertEqual((self.group/'memory.max').read_text(), '131072')
        self.put(**{'job-1.lab/memory.current':70000})
        with self.assertRaisesRegex(ValueError,'below current'):
            self.h['dispatch'](self.e)

    def test_accounting(self):
        self.cg['memsw']['enabled'] = True
        self.put(**{'job-1.lab/memory.current':2048, 'job-1.lab/memory.peak':4096,
                    'job-1.lab/memory.swap.current':3072, 'job-1.lab/cpu.stat':'usage_usec 2500000',
                    'job-1.lab/memory.events':'oom_kill 1'})
        self.job.resources_used.update(walltime=2, mem='3kb')
        self.h['usage'](self.job)
        data = self.job.resources_used
        self.assertEqual((data['mem'],data['vmem'],data['cput'],data['cpupercent']),
                         ('4kb','5kb',2,125))
        self.assertIn('oom_kill',json.loads(data['diag_messages'])['lab'])
        (self.group/'memory.peak').unlink()
        self.h['usage'](self.job)
        self.assertEqual(data['mem'],'4kb')

    def test_periodic(self):
        self.cfg.update(job_setup_timeout=0, periodic_resc_update=False)
        self.put(**{'mom_priv/jobs/4.lab.JB':'', 'job-1.lab/cgroup.events':'populated 0',
                    'job-2.lab/cgroup.events':'populated 1','job-3.lab/cgroup.events':'populated 0',
                    'job-4.lab/cgroup.events':'populated 0'})
        self.e.type = self.pbs.EXECHOST_PERIODIC
        self.e.job_list = {'1.lab':self.job}
        self.e.vnode_list = {'lab':Row(comment=None, state=0)}
        self.h['remove'] = Mock()
        self.h['dispatch'](self.e)
        self.h['remove'].assert_called_once_with(self.root/'job-3.lab')
        self.assertEqual(self.e.vnode_list['lab'].state, 1)
        self.e.vnode_list['lab'].comment = 'operator'
        self.cfg.update(online_offlined_nodes=True, online_nodes_min_delay=0)
        self.h['health'](self.e, False)
        self.assertEqual(self.e.vnode_list['lab'].state, 1)

    def test_device_policy(self):
        rules = self.h['extra_rules'](['c *:* rwm', 'b 8:1 r'])
        code = self.h['device_program']([[195,0]], rules, {195,506})
        for major,minor,expected in [(195,0,1),(195,1,0),(506,0,0),(10,3,1)]:
            self.assertEqual(evaluate(code,6<<16|2,major,minor),expected)
        self.assertEqual(evaluate(code,2<<16|1,8,1),1)
        self.assertEqual(evaluate(code,4<<16|1,8,1),0)
        self.assertEqual(evaluate(code,1<<16|2,195,0),0)

    def test_mig_and_mic_fixture(self):
        rows = ET.fromstring('<r><gpu><uuid>GPU-aa</uuid><mig_mode><current_mig>Enabled'
                             '</current_mig></mig_mode><mig_devices><mig_device><index>0</index>'
                             '<gpu_instance_id>2</gpu_instance_id><compute_instance_id>0'
                             '</compute_instance_id></mig_device></mig_devices></gpu></r>')
        self.h.update(read=lambda p:'gpu0/gi2/access 3\ngpu0/gi2/ci0/access 4',
                      device_number=lambda p:[508,int(p.name[-1])])
        devices = dict(cards={'GPU-aa':[195,0]}, numa={'GPU-aa':0}, mics={'mic0':[240,0]})
        self.h['mig_inventory'](devices,rows,'GPU 0: (UUID: GPU-aa)\n MIG Device 0: (UUID: MIG-bb)')
        self.assertEqual(devices['extra']['GPU-aa/gi2'],[[195,0],[508,4]])
        env = self.h['environment'](devices,['GPU-aa/gi2','mic0'])
        self.assertEqual(env['OFFLOAD_DEVICES'],'0')
        self.assertEqual(env['CUDA_VISIBLE_DEVICES'],'MIG-bb')

    def test_publish_capacity_and_reserve(self):
        self.cfg['publish_resources'] = True
        self.cg['memory'].update(reserve_amount='128MB', reserve_percent=25)
        self.h['meminfo'] = lambda: dict(MemTotal=1<<30, SwapTotal=0)
        self.h['capacity'] = self.capacity
        self.put(**{'memory.max':'max','cpuset.cpus.effective':'0-3','cpuset.mems.effective':'0'})
        self.e.type = self.pbs.EXECHOST_STARTUP
        self.e.vnode_list['lab'] = Row(resources_available={})
        self.h['gpu_inventory'] = Mock(return_value={'cards':{'GPU-a':[195,0]}})
        self.h['dispatch'](self.e)
        self.assertEqual((self.root/'memory.max').read_text(), str(640<<20))
        self.assertEqual(self.e.vnode_list['lab'].resources_available,
                         dict(ncpus=4, mem='655360kb', ngpus=1))

    def test_attach_owner_and_as_limit(self):
        import os
        import pwd
        self.job.euser = pwd.getpwuid(os.getuid()).pw_name
        with patch('os.getsid', return_value=10):
            self.assertEqual(next(self.h['session_pids'](os.getpid(), self.job)), os.getpid())
        with patch('pwd.getpwnam', return_value=Row(pw_uid=os.getuid()+1)), \
                patch('os.getsid', return_value=10):
            with self.assertRaisesRegex(ValueError, 'owner mismatch'):
                next(self.h['session_pids'](os.getpid(), self.job))
        self.cg['memsw']['enabled'] = True
        self.job.Resource_List['pvmem'] = '128mb'
        self.plan(ncpus=1,mem=32,vmem=32)
        self.h.update(gpu_inventory=Mock(return_value=None),attach=Mock())
        self.e.type = self.pbs.EXECJOB_LAUNCH
        with patch('resource.prlimit') as prlimit:
            self.h['dispatch'](self.e)
            self.assertEqual(prlimit.call_args[0][-1], (128<<20,128<<20))

    def test_cleanup_only_on_explicit_termination(self):
        self.cfg['kill_on_end'] = True
        self.put(**{'job-1.lab/cgroup.events':'populated 1'})
        self.e.type = self.pbs.EXECJOB_ABORT
        with self.assertRaisesRegex(ValueError, 'kill unavailable'):
            self.h['dispatch'](self.e)
        self.assertTrue(self.group.exists())
        self.put(**{'job-1.lab/cgroup.kill':''})
        self.h.update(counters=Mock(side_effect=[{'populated':1},{'populated':0}]), remove=Mock())
        self.h['dispatch'](self.e)
        self.assertEqual((self.group/'cgroup.kill').read_text(),'1')
        self.h['remove'].assert_called_once_with(self.group)


if __name__ == '__main__':
    unittest.main()
