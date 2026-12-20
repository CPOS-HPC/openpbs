"""Regression tests for the recovery benchmark reader, without a live cluster."""
import unittest

from recovery import recovery_summary


class RecoveryLog(unittest.TestCase):
    line = ('server;job_recovery rows=250007 result=250007 decode_failures=0 init_failures=0 '
            'total_us=100 db_us=40 callbacks_us=60 reconstruct_us=30 enqueue_us=20 '
            'resolver_calls=250002 resolver_failures=0 resolver_us=25')

    def test_baselines(self):
        for version in ('23.06.06', '26.12.01'):
            self.assertIsNone(recovery_summary([], version, 250001))

    def test_instrumented_versions(self):
        for version in ('26.12.02', '26.12.03', '26.12.04', '26.12.05', '26.12.06', '26.12.07',
                        '26.12.08'):
            for count in (220001, 250001):
                line = self.line.replace('250007', str(count + 6)).replace('250002', str(count + 1))
                self.assertEqual(recovery_summary([line], version, count)['rows'], count + 6)

    def test_invalid_run(self):
        for logs in ([], [self.line] * 2, ['server;job_recovery timing unavailable'],
                     [self.line.replace('250007', '220007')],
                     [self.line.replace('result=250007', 'result=250006')],
                     [self.line.replace('resolver_failures=0', 'resolver_failures=1')],
                     [self.line.split(' resolver_us')[0]]):
            with self.subTest(logs=logs), self.assertRaises(SystemExit):
                recovery_summary(logs, '26.12.03', 250001)


if __name__ == '__main__':
    unittest.main()
