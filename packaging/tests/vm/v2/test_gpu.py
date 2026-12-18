"""No GPU, root privilege, live PBS service or bpf syscall required."""
from pathlib import Path
import json
import runpy
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

SOURCE = Path(__file__).resolve().parents[4] / 'src/hooks/cgroups/pbs_cgroups_v2.PY'
A, B = ['GPU-00000000-0000-0000-0000-%012d' % n for n in (1, 2)]
DEVICES = dict(cards={A: [195, 0], B: [195, 1]}, shared=[[195, 255], [506, 0]])


def evaluate(code, access, major, minor):
    """Interpret only the tiny instruction subset emitted by device_program."""
    registers = {}
    context = [access, major, minor]
    pc = 0
    while pc < len(code):
        op, regs, offset, imm = struct.unpack_from('<BBhi', code, pc)
        dst = regs & 15
        pc += 8
        if op == 0xb7:
            registers[dst] = imm
        elif op == 0x61 and regs >> 4 == 1:
            registers[dst] = context[offset // 4]
        elif op == 0x57:
            registers[dst] &= imm
        elif op in (0x15, 0x55):
            if (registers[dst] == imm) == (op == 0x15):
                pc += 8 * offset
        elif op == 0x95:
            return registers[0]
        else:
            raise AssertionError(op)
    raise AssertionError('Missing exit')


class Gpu(unittest.TestCase):
    def setUp(self):
        self.pbs = Mock()
        self.pbs.get_local_nodename.return_value = 'host'
        self.pbs.size_to_kbytes.side_effect = int
        with patch.dict(sys.modules, pbs=self.pbs):
            self.h = runpy.run_path(str(SOURCE))['main'].__globals__
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.real_inventory = self.h['gpu_inventory']
        self.h.update(BASE=self.root, STATE=self.root / 'grants',
                      program_id=Mock(return_value=11), apply_filter=Mock(return_value=11),
                      secure_state=Mock(),
                      gpu_inventory=Mock(return_value=DEVICES))

    def test_instructions(self):
        for ids in ([], [A], [B], [A, B]):
            rules = [DEVICES['cards'][uid] for uid in ids]
            if ids:
                rules += DEVICES['shared']
            code = self.h['device_program'](rules)
            for major, minor in [(195, 0), (195, 1), (195, 2), (195, 255),
                                 (506, 0), (506, 1), (226, 128), (1, 3), (136, 5)]:
                expected = [major, minor] in rules or major in (1, 136)
                for flags in (2, 4, 6):
                    self.assertEqual(evaluate(code, flags << 16 | 2, major, minor), expected)
                for access in (1 << 16 | 2, 2 << 16 | 1):
                    self.assertEqual(evaluate(code, access, major, minor), 0)

    def test_discovery(self):
        def xml(uid, minor, mode='N/A'):
            return ('<gpu><uuid>%s</uuid><minor_number>%s</minor_number>'
                    '<mig_mode><current_mig>%s</current_mig></mig_mode></gpu>' % (uid, minor, mode))
        nodes = {'nvidia0': [195, 0], 'nvidia1': [195, 1],
                 'nvidiactl': [195, 255], 'nvidia-uvm': [506, 0]}
        self.h['device_number'] = lambda node: nodes[node.name]
        def inspect(body):
            return self.h['inventory']([A, B], '<root>' + body + '</root>')
        self.assertEqual(inspect(xml(B, 1) + xml(A, 0, 'Disabled')), DEVICES)
        for extra in ('', xml(A, 1), xml(B, 0), xml(B, 1, 'Enabled'), xml(B, 1, 'unknown')):
            with self.assertRaises(ValueError):
                inspect(xml(A, 0) + extra)
        nodes['nvidia1'] = [195, 3]
        with self.assertRaises(ValueError):
            inspect(xml(A, 0) + xml(B, 1))

    def reserve(self, job, count):
        leaf = self.h['leaf'](job)
        leaf.mkdir()
        # The temporary test directory belongs to the invoking test user.
        self.h['assign'](leaf, DEVICES, count)
        return leaf

    def test_allocation_and_reuse(self):
        left = self.reserve('1.host', 1)
        right = self.reserve('2.host', 1)
        self.assertEqual(self.h['grant'](left, DEVICES), [A])
        self.assertEqual(self.h['grant'](right, DEVICES), [B])
        with self.assertRaisesRegex(ValueError, 'insufficient'):
            self.reserve('3.host', 1)
        self.h['leaf']('3.host').rmdir()
        with patch.object(Path, 'read_text', return_value='populated 0'):
            self.h['remove'](left)
        self.assertFalse((self.h['STATE'] / left.name).exists())
        self.assertEqual(self.h['grant'](self.reserve('4.host', 1), DEVICES), [A])

    def test_fail_closed(self):
        group = self.reserve('1.host', 1)
        self.h['program_id'].return_value = 22
        with self.assertRaises(ValueError):
            self.h['grant'](group, DEVICES)
        self.h['program_id'].return_value = 11
        with self.assertRaises(ValueError):
            self.h['grant'](group, dict(DEVICES, shared=[]))
        state = self.h['STATE'] / group.name
        state.write_text(json.dumps(dict(json.loads(state.read_text()), inode=0)))
        with self.assertRaises(ValueError):
            self.h['grant'](group, DEVICES)
        state.unlink()
        with self.assertRaises(FileNotFoundError):
            self.h['grant'](group, DEVICES)

    def test_zero_opt_in_and_shortage(self):
        group = self.h['leaf']('1.host')
        with self.assertRaisesRegex(ValueError, 'disabled'):
            self.h['create'](group, 1, 4096, None, 1)
        self.assertFalse(group.exists())
        group.mkdir()
        with self.assertRaisesRegex(ValueError, 'insufficient'):
            self.h['assign'](group, DEVICES, 3)
        self.h['apply_filter'].assert_not_called()

    def test_filter_error_never_publishes_a_grant(self):
        self.h['apply_filter'].side_effect = PermissionError('denied')
        group = self.h['leaf']('1.host')
        group.mkdir()
        with self.assertRaises(PermissionError):
            self.h['assign'](group, DEVICES, 1)
        self.assertFalse((self.h['STATE'] / group.name).exists())

    def test_unsafe_configuration(self):
        config = self.root / 'gpu.json'
        self.h['GPU_CONFIG'] = config
        config.write_text(json.dumps({'uuids': [A, B]}))
        config.chmod(0o666)
        with patch('subprocess.check_output') as smi:
            with self.assertRaisesRegex(ValueError, 'unsafe GPU config'):
                self.real_inventory()
            smi.assert_not_called()

    def test_launch(self):
        for count in (0, 2):
            name = '%d.host' % count
            self.reserve(name, count)
            chunk = SimpleNamespace(vnode_name='host', chunk_resources=dict(
                ncpus=1, mem=64, ngpus=count))
            job = SimpleNamespace(id=name, exec_vnode=SimpleNamespace(chunks=[chunk]))
            event = SimpleNamespace(type=self.pbs.EXECJOB_LAUNCH, job=job,
                                    env={'CUDA_VISIBLE_DEVICES': 'untrusted'})
            self.h['attach'] = Mock()
            self.h['dispatch'](event)
            self.assertEqual(event.env['CUDA_VISIBLE_DEVICES'], A + r'\,' + B if count else '')
            self.assertEqual(event.env['CUDA_DEVICE_ORDER'], 'PCI_BUS_ID')
            self.h['attach'].assert_called_once()
            self.h['attach'].reset_mock()
            event.type = self.pbs.EXECJOB_ATTACH
            self.h['program_id'].return_value = 99
            with self.assertRaises(ValueError):
                self.h['dispatch'](event)
            self.h['attach'].assert_not_called()
            self.h['program_id'].return_value = 11


if __name__ == '__main__':
    unittest.main()
