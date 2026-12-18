"""Exercise both importers on the identical synthetic input."""
from pathlib import Path
import unittest

from ptl.utils.pbs_logutils import PBSAccountingLog
from attempts import allocation, read_jobs, summarize


TRACE = Path(__file__).with_name('synthetic.txt').read_bytes().splitlines(True)


class Attempts(unittest.TestCase):
    def setUp(self):
        self.jobs = read_jobs(line.decode() for line in TRACE)

    def test_legacy_input(self):
        legacy = PBSAccountingLog()
        for line in TRACE:
            self.assertIsNotNone(legacy.record_tag.match(line.decode()))
            legacy.accounting_parsing(line, None, None)
        self.assertEqual(len(legacy.queue), 3)
        self.assertEqual(legacy.wait_time, [5, 40, 3600])
        self.assertEqual(legacy.run_time, [20, 10, 30])
        self.assertEqual(legacy.job_nodes['101.example'], ['beta'])

    def test_rerun(self):
        job = self.jobs['101.example']
        self.assertEqual(job['submitted'], 1704067200)
        self.assertEqual(job['initial_wait_s'], 0)
        first, second = job['attempts']
        self.assertEqual((first['terminal'], first['runtime_s'], first['vnodes']),
                         ('R', 20, {'alpha': 2}))
        self.assertEqual((second['terminal'], second['runtime_s'], second['vnodes']),
                         ('E', 30, {'beta': 4}))
        self.assertEqual([first['run_count'], second['run_count']], [1, 2])
        self.assertEqual(second['retry_wait_s'], 3580)

    def test_shared_node_and_subjob(self):
        self.assertEqual(self.jobs['102[3].example']['initial_wait_s'], 5)
        totals = summarize(self.jobs)
        self.assertEqual(totals['excluded_attempts'], 1)
        self.assertEqual(totals['vnodes'], {
            'alpha': dict(occupied_s=30, summed_job_s=40, allocated_cpu_s=60),
            'beta': dict(occupied_s=40, summed_job_s=40, allocated_cpu_s=130)})

    def test_lost_mom(self):
        first, second = self.jobs['103.example']['attempts']
        self.assertEqual(first['vnodes'], {'gamma': 8})
        self.assertIsNone(first['end'])
        self.assertIsNone(first['runtime_s'])
        self.assertIsNone(second['retry_wait_s'])
        self.assertEqual(second['runtime_s'], 10)

    def test_partial_input_and_repeated_queue(self):
        job = read_jobs(['t;Q;7;ctime=1 qtime=2', 't;Q;7;ctime=8 qtime=9',
                         't;S;7;start=10 jobname="a b; c"',
                         't;E;7;start=10 end=12 exec_vnode=(n:mem=2gb) run_count=3'])['7']
        self.assertEqual((job['submitted'], job['queued']), (1, 2))
        self.assertIsNone(job['initial_wait_s'])
        self.assertEqual(job['attempts'][0]['vnodes'], {'n': None})
        self.assertIsNone(summarize({'7': job})['vnodes']['n']['allocated_cpu_s'])

    def test_allocation(self):
        self.assertEqual(allocation('(a:ncpus=1+b:ncpus=0)+(a:ncpus=2:mem=1gb)'),
                         {'a': 3, 'b': 0})
        self.assertIsNone(allocation(None))
        with self.assertRaises(ValueError):
            allocation('(n:ncpus=-1)')

    def test_no_silent_repair(self):
        for bad in ('t;E;1;start=6 end=10', 't;E;1;start=5 end=4',
                    't;E;1;start=5 end=7 run_count=2', 't;S;1;start=5',
                    't;S;1;start=7 start=8'):
            with self.subTest(record=bad), self.assertRaises(ValueError):
                read_jobs(['t;S;1;start=5 run_count=1', bad])


if __name__ == '__main__':
    unittest.main()
