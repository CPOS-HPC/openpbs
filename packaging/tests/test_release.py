"""Exercise the tag gate and the six native RPM bundle contracts offline."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import release


SHA = 'a' * 40


class Release(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dist = self.root / 'dist'
        for el in ('8', '9', '10'):
            for profile in ('hardened', 'compat'):
                self.bundle(el, profile)

    def bundle(self, el='9', profile='compat', attempt=1, **overrides):
        path = self.root / ('rocky%s-%s-%s-%s' % (el, profile, SHA, attempt))
        if profile == 'compat':
            path /= 'compat'
        evr = release.TAG + '.' + profile + '.el' + el
        entries = {'SRPMS/openpbs-' + evr + '.src.rpm': b'source RPM'}
        for role in release.ROLES + release.DEBUG:
            name = 'openpbs-%s-%s.x86_64.rpm' % (role, evr)
            entries['RPMS/x86_64/' + name] = name.encode()
        for key, data in entries.items():
            (path / key).parent.mkdir(parents=True, exist_ok=True)
            (path / key).write_bytes(data)
        info = dict(version=release.values['VERSION'], downstream_release=evr.split('-')[1],
                    downstream_commit=SHA, driver_commit=SHA, upstream_commit=release.upstream,
                    downstream_dirty=False, profile=profile, architecture='x86_64',
                    build_result='success', verification_result='passed', source_sha256='b' * 64,
                    artifact_sha256={k: release.digest(v) for k, v in entries.items()})
        info.update(overrides)
        entries['manifests/build-info.json'] = json.dumps(info).encode()
        entries.update(COPYRIGHT=b'copyright', LICENSE=b'license')
        if profile == 'compat':
            entries['manifests/vendor.json'] = b'{}'
        sums = ''.join(release.digest(v) + '  ' + k + '\n' for k, v in entries.items())
        bundle = path / ('openpbs-' + evr + '.x86_64.zip')
        with ZipFile(bundle, 'w') as z:
            for key, data in entries.items():
                z.writestr(key, data)
            z.writestr('SHA256SUMS', sums)
        Path(str(bundle) + '.sha256').write_text(release.digest(bundle.read_bytes()) + '  ' + bundle.name)
        return bundle

    def prepare(self):
        release.prepare(self.root, self.dist, SHA)

    def test_tag(self):
        release.check_tag(release.TAG)
        for invalid in ('v' + release.TAG, release.TAG + '0', release.TAG + '/test', 'latest'):
            with self.assertRaises(ValueError):
                release.check_tag(invalid)

    def test_complete_matrix(self):
        self.prepare()
        self.assertEqual(len(list(self.dist.iterdir())), 6)
        for bundle in self.dist.iterdir():
            original, = self.root.glob('rocky*/**/' + bundle.name)
            self.assertEqual(bundle.read_bytes(), original.read_bytes())

    def test_signed_docs(self):
        assets = self.dist / 'assets'
        assets.mkdir(parents=True)
        release.render_docs(self.dist, SHA, 'example/openpbs', '123', 'A' * 40)
        for doc in (assets / 'INSTALL.md', self.dist / 'notes.md'):
            text = doc.read_text()
            self.assertIn('/example/openpbs/releases/download/' + release.TAG + '/', text)
            self.assertIn('/actions/runs/123', text)
            self.assertIn('A' * 40, text)
            self.assertIn('SHA256SUMS.asc', text)
            self.assertNotRegex(text, '@[A-Z]+@')

    def test_missing_target(self):
        item = next(self.root.glob('rocky10-compat-*'))
        item.rename(self.root / 'wrong-target')
        with self.assertRaisesRegex(ValueError, 'Missing CI artifact'):
            self.prepare()

    def test_latest_retry_must_pass(self):
        self.bundle(attempt=2)
        self.bundle(attempt=10, verification_result='failed')
        with self.assertRaisesRegex(ValueError, 'verification_result'):
            self.prepare()

    def test_wrong_commit(self):
        self.bundle(downstream_commit='c' * 40)
        with self.assertRaisesRegex(ValueError, 'downstream_commit'):
            self.prepare()

    def test_different_sources(self):
        self.bundle(source_sha256='c' * 64)
        with self.assertRaisesRegex(ValueError, 'source digests'):
            self.prepare()

    def test_corrupt_bundle(self):
        self.bundle().write_bytes(b'broken')
        with self.assertRaisesRegex(ValueError, 'Bundle checksum'):
            self.prepare()

    def test_wrong_role_payload(self):
        path = self.bundle().parent
        next(path.glob('RPMS/x86_64/openpbs-server-[0-9]*')).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'Unverified RPM'):
            self.prepare()


if __name__ == '__main__':
    unittest.main()
