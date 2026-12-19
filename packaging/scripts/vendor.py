"""Compare RPM build evidence without installing or running the payloads."""
import hashlib
import json
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile

reference = Path(__file__).resolve().parents[1] / 'rpm/rocky88.json'
roles = ['server', 'execution', 'client']
packages = roles + ['devel', 'debugsource', 'debuginfo'] + [r+'-debuginfo' for r in roles]


def check(ok, msg):
    if not ok:
        raise SystemExit(msg)


def output(*args):
    return sp.check_output(list(map(str, args)), universal_newlines=True)


def unpack(package, tmp):
    with sp.Popen(['rpm2cpio', str(package)], stdout=sp.PIPE) as proc:
        sp.check_call(['cpio', '-idm', '--quiet', '--no-absolute-filenames'], cwd=str(tmp), stdin=proc.stdout)
        check(proc.wait() == 0, 'Cannot unpack '+package.name)


def producers(debug):
    result = set()
    with sp.Popen(['eu-readelf', '--debug-dump=info', str(debug)], stdout=sp.PIPE,
                  universal_newlines=True, errors='replace') as proc:
        for line in proc.stdout:
            if line.lstrip().startswith('producer '):
                match = re.search(r'"(GNU C[^"]+?) \(Red Hat \d+\.\d+\.\d+-[\d.]+\) (.+)"', line)
                check(match, 'Unknown DWARF producer '+line)
                result.add(match[1]+' '+match[2])
        check(proc.wait() == 0 and result, 'No compiler evidence for '+str(debug))
    return sorted(result)


def library_paths(elf):
    return re.findall(r'\((RPATH|RUNPATH)\).*?\[(.*?)\]', elf)


def linker_path_tag():
    """Probe the native GCC driver independently of the candidate RPMs."""
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / 'probe'
        sp.run(['gcc', '-g', '-O2', '-x', 'c', '-', '-Wl,-rpath,/opt/pbs/lib', '-o', str(probe)],
               input=b'int main(void) { return 0; }\n', check=True)
        paths = library_paths(output('readelf', '-Wd', probe))
    check(len(paths) == 1 and paths[0][1] == '/opt/pbs/lib', 'Unexpected linker probe paths: '+repr(paths))
    return paths[0][0]


def binary(path, debug):
    elf = output('readelf', '-Whld', path)
    kind = re.search(r'Type:\s+(\w+)', elf)[1]
    flags = [kind, 'RELRO' if 'GNU_RELRO' in elf else 'no-RELRO',
             'now' if 'BIND_NOW' in elf or re.search(r'Flags:.*\bNOW\b', elf) else 'lazy']
    libs = sorted(re.findall(r'\(NEEDED\).*?\[(.*?)\]', elf))
    paths = library_paths(elf)
    return dict(flags=' '.join(flags), paths=['='.join(p) for p in paths],
                libs=libs, producers=producers(debug))


def inspect(directory, evr):
    files = {r: directory / ('openpbs-'+r+'-'+evr+'.x86_64.rpm') for r in packages}
    result = dict(roles={}, elf={}, scriptlets={})
    for role, package in files.items():
        check(package.is_file(), 'Missing '+str(package))
        sp.check_call(['rpm', '-K', str(package)], stdout=sp.DEVNULL)
        fmt = '%{NEVRA}.rpm\n%{RPMVERSION} %{PREFIXES} %{PAYLOADCOMPRESSOR} %{PAYLOADFLAGS}\n%{OPTFLAGS}'
        name, header, opts = output('rpm', '-qp', '--qf', fmt, package).splitlines()
        check(name == package.name, name)
        if role in roles + ['devel']:
            scripts = output('rpm', '-qp', '--scripts', package).replace(evr.split('-')[0], '@VERSION@')
            result['scriptlets'][role] = hashlib.sha256(scripts.encode()).hexdigest()
        for key, value in [('header', header), ('optflags', opts)]:
            check(result.setdefault(key, value) == value, 'Inconsistent '+key+' for '+name)
    with tempfile.TemporaryDirectory() as tmp:
        for role in roles:
            base = Path(tmp) / role
            base.mkdir()
            unpack(files['debuginfo'], base)
            unpack(files[role], base)
            unpack(files[role+'-debuginfo'], base)
            names = []
            for name in output('rpm', '-qpl', files[role]).splitlines():
                if not name.startswith('/opt/pbs/'):
                    continue
                path = base / name[1:]
                if path.is_symlink() or not path.is_file():
                    continue
                with path.open('rb') as f:
                    if f.read(4) != b'\x7fELF':
                        continue
                debug = base / ('usr/lib/debug'+name+'-'+evr+'.x86_64.debug')
                item = binary(path, debug)
                check(result['elf'].setdefault(name, item) == item, 'Role mismatch '+name)
                names.append(name)
            check(names, 'No ELF files in '+role)
            result['roles'][role] = sorted(names)
    return result


def compare(expected, actual, downstream=False):
    # The new upstream JSON library is the only allowed link expansion.
    lib = '/opt/pbs/lib/libpbsjson.so.0.0.0'
    if downstream:
        check(lib in actual['elf'], 'Missing JSON library')
    if lib in actual['elf']:
        data = actual['elf'].pop(lib)
        model = expected['elf']['/opt/pbs/lib/libpbs.so.0.0.0']
        for key in ['flags', 'producers']:
            check(data[key] == model[key], 'JSON library differs in '+key)
        check(data['paths'] == [] and data['libs'] == sorted([
            'libcjson.so.1', 'libdl.so.2', 'libcrypt.so.1', 'libc.so.6']), 'Unexpected JSON library linkage')
        for names in actual['roles'].values():
            check(lib in names, 'Missing JSON library')
            names.remove(lib)
        for cmd in ['qstat', 'pbsnodes']:
            deps = actual['elf']['/opt/pbs/bin/'+cmd]['libs']
            for dep in ['libcjson.so.1', 'libpbsjson.so.0']:
                check(dep in deps, 'Missing '+dep+' for '+cmd)
                deps.remove(dep)
    for k in ['header', 'optflags', 'scriptlets', 'roles']:
        check(actual[k] == expected[k], 'Vendor mismatch in '+k)
    check(set(actual['elf']) == set(expected['elf']), 'Vendor ELF set mismatch')
    for name, data in expected['elf'].items():
        for key, value in data.items():
            got = actual['elf'][name][key]
            check(got == value, '%s %s expected %s got %s' % (name, key, value, got))
    print('Vendor profile passed for', len(expected['elf']), 'common ELF paths and nine RPM headers')


def compare_native(expected, actual, dist):
    """EL9/10 use their own ABI, RPM headers and compiler. Check the vendor ELF policy."""
    tag = linker_path_tag() if dist == 'el10' else 'RPATH'
    extra = '/opt/pbs/lib/libpbsjson.so.0.0.0'
    for role in roles:
        check(set(actual['roles'][role]) == set(expected['roles'][role]) | {extra},
              'Unexpected native ELF files in '+role)
    for name, data in actual['elf'].items():
        ref = '/opt/pbs/lib/libpbs.so.0.0.0' if name == extra else name
        check(data['flags'] == expected['elf'][ref]['flags'], 'ELF flags mismatch '+name)
        paths = [p.replace('RPATH=', tag+'=', 1) for p in expected['elf'][ref]['paths']]
        check(data['paths'] == paths, 'Library path mismatch %s expected %s got %s' %
              (name, paths, data['paths']))
    print('Native compat ELF policy passed for', len(actual['elf']), 'paths using', tag)


if __name__ == '__main__':
    directory, evr, report = sys.argv[1:]
    expected = json.loads(reference.read_text())
    if evr == '23.06.06-0':
        for name, digest in expected['rpm_sha256'].items():
            check(hashlib.sha256((Path(directory) / name).read_bytes()).hexdigest() == digest,
                  'Unexpected reference RPM '+name)
    observed = inspect(Path(directory), evr)
    Path(report).write_text(json.dumps(observed, sort_keys=True, indent=2)+'\n')
    if evr.endswith(('.el9', '.el10')):
        compare_native(expected, observed, evr.rsplit('.', 1)[1])
    else:
        compare(expected, observed, evr != '23.06.06-0')
