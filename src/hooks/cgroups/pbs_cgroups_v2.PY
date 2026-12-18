# SPDX-License-Identifier: AGPL-3.0-only
"""Opt-in CPU and NVIDIA GPU Linux unified hierarchy hook. See packaging/docs/CGROUPS-V2.md."""
import copy
import time
import fcntl
import json
import stat
import struct
import subprocess
import os
from pathlib import Path
import re

import pbs


ROOT = Path('/sys/fs/cgroup')
BASE = ROOT / 'system.slice/pbsjobsv2.service'
PERIOD = 100000


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def cpu_list(spec):
    values = set()
    if not spec.strip():
        return values
    for item in spec.strip().split(','):
        match = re.fullmatch(r'([0-9]+)(?:-([0-9]+))?', item)
        require(match, 'invalid CPU list')
        first = int(match[1])
        last = int(match[2] or first)
        require(first <= last and last < 2 ** 20, 'invalid CPU range')
        values.update(range(first, last + 1))
    return values


# The server distributes a single Python file. Do not import code from the
# job directory or rely on extra Python packages on the execution nodes.
SYS = Path('/sys/devices/system')
PAGE = os.sysconf('SC_PAGE_SIZE')
DEFAULTS = dict(
    enabled=True, exclude_hosts=[], exclude_vntypes=['no_cgroups'], run_only_on_hosts=[],
    periodic_resc_update=True, publish_resources=False, vnode_per_numa_node=False,
    propagate_vntype_to_server=True, online_offlined_nodes=False, online_nodes_min_delay=30,
    job_setup_timeout=30, kill_timeout=10, kill_on_end=False, use_hyperthreads=True,
    ncpus_are_cores=False, discover_gpus=False, manage_rlimit_as=True,
    placement_type='load_balanced', cgroup_prefix='pbsjobsv2',
    cgroup=dict(cpu=dict(enabled=True, cfs_period_us=PERIOD, cfs_quota_fudge_factor=1.0,
                         enforce_per_period_quota=True, zero_cpus_shares_fraction=0.002,
                         zero_cpus_quota_fraction=0.2),
                cpuacct=dict(enabled=True),
                cpuset=dict(enabled=True, exclude_cpus=[], mem_fences=False,
                            allow_zero_cpus=False, mem_hardwall=False, memory_spread_page=False),
                devices=dict(enabled=False, allow=[]),
                memory=dict(enabled=True, soft_limit=False),
                memsw=dict(enabled=False, manage_cgswap=False),
                hugetlb=dict(enabled=False)))
for key in ('memory', 'memsw', 'hugetlb'):
    DEFAULTS['cgroup'][key].update(default='0B', enforce_default=True,
                                  exclhost_ignore_default=False, reserve_percent=0,
                                  reserve_amount='0B', vnode_hidden_mb=0)
for section in DEFAULTS['cgroup'].values():
    section.update(exclude_hosts=[], exclude_vntypes=[])
CFG = copy.deepcopy(DEFAULTS)


def mom_home():
    conf = pbs.get_pbs_conf()
    return Path(conf.get('PBS_MOM_HOME') or conf['PBS_HOME'])


def size_bytes(value):
    match = re.fullmatch(r'(\d+)([kmgtp]?)(b|w)?', str(value).lower())
    require(match, 'invalid size %s' % value)
    return int(match[1]) * 1024 ** ' kmgtp'.index(match[2] or ' ') * (
        8 if match[3] == 'w' else 1)


def merge(defaults, data):
    require(isinstance(data, dict), 'expected a configuration object')
    result = copy.deepcopy(defaults)
    for key, value in data.items():
        require(key in defaults, 'unsupported v2 setting %s' % key)
        default = defaults[key]
        if isinstance(default, dict):
            result[key] = merge(default, value)
        else:
            require(type(value) is type(default) or
                    (type(default) is float and type(value) is int), 'incorrect type: ' + key)
            result[key] = value
    return result


def policy(data):
    cfg = merge(DEFAULTS, data)
    groups = cfg['cgroup']
    require(re.fullmatch('[A-Za-z0-9_]+', cfg['cgroup_prefix']), 'invalid service prefix')
    require(cfg['placement_type'] in ('load_balanced', 'job_balanced', 'load_packed'),
            'unknown placement type')
    cpu = groups['cpu']
    require(1000 <= cpu['cfs_period_us'] <= 1000000 and
            0 < cpu['cfs_quota_fudge_factor'] <= 100 and
            0 < cpu['zero_cpus_quota_fraction'] <= 1 and
            0 < cpu['zero_cpus_shares_fraction'] <= 1, 'invalid CPU policy')
    cpuset = groups['cpuset']
    require(not cpuset['memory_spread_page'] and not cpuset['mem_hardwall'],
            'legacy cpuset flags have no unified interface, use mem_fences')
    for name in ('memory', 'hugetlb', 'memsw'):
        item = groups[name]
        require(0 <= item['reserve_percent'] <= 100 and item['vnode_hidden_mb'] >= 0,
                'invalid reserve for ' + name)
        size_bytes(item['reserve_amount'])
        size_bytes(item['default'])
    for key in ('job_setup_timeout', 'kill_timeout', 'online_nodes_min_delay'):
        require(cfg[key] >= 0, 'negative timeout')
    require(cfg['kill_timeout'] < 25, 'kill timeout must leave time for cleanup')
    return cfg


def configure(event):
    global CFG, BASE, STATE
    name = os.environ.get('PBS_HOOK_CONFIG_FILE')
    path = mom_home() / 'mom_priv/hooks/pbs_cgroups_v2.CF'
    if name:
        path = Path(name)
    CFG = policy(json.loads(read(path)) if name or path.is_file() else {})
    prefix = CFG['cgroup_prefix']
    BASE = ROOT / 'system.slice' / (prefix + '.service')
    STATE = Path('/run') / (prefix + '-grants')
    host = pbs.get_local_nodename()
    vntype = mom_home() / 'mom_priv/vntype'
    kind = read(vntype) if vntype.is_file() else ''
    vnodes = getattr(event, 'vnode_list', None)
    if vnodes and host in vnodes:
        res = vnodes[host].resources_available
        if 'vntype' in res and res['vntype']:
            kind = str(res['vntype'])

    def excluded(section):
        return host in section['exclude_hosts'] or (kind and kind in section['exclude_vntypes'])

    if not CFG['enabled'] or excluded(CFG) or (
            CFG['run_only_on_hosts'] and host not in CFG['run_only_on_hosts']):
        return False
    for section in CFG['cgroup'].values():
        if excluded(section):
            section['enabled'] = False
    if CFG['vnode_per_numa_node']:
        require(enabled('cpuset'), 'NUMA vnodes require cpuset')
    return any(section['enabled'] for section in CFG['cgroup'].values())


def enabled(key):
    return CFG['cgroup'][key]['enabled']


def round_page(value):
    return (value + PAGE - 1) // PAGE * PAGE


def meminfo(path=Path('/proc/meminfo')):
    # Node-specific meminfo prefixes each key with "Node N".
    return {key: int(value) * (1024 if unit else 1) for key, value, unit in
            re.findall(r'(\w+):\s*(\d+)([ \t]+kB)?', read(path))}


def huge_size():
    size = meminfo()['Hugepagesize']
    for n, suffix in ((30, 'GB'), (20, 'MB'), (10, 'KB')):
        if size >= 1 << n and size % (1 << n) == 0:
            return str(size >> n) + suffix
    raise ValueError('invalid hugepage size')


def capacity():
    info = meminfo()
    totals = dict(memory=info['MemTotal'], memsw=info.get('SwapTotal', 0),
                  hugetlb=info.get('HugePages_Total', 0) * info.get('Hugepagesize', 0))
    for key, filename in [('memory', 'memory.max'), ('memsw', 'memory.swap.max'),
                          ('hugetlb', 'hugetlb.%s.max' % huge_size() if enabled('hugetlb') else '')]:
        if not enabled(key):
            continue
        total = totals[key]
        if not total and key != 'memory':
            continue
        item = CFG['cgroup'][key]
        total -= total * item['reserve_percent'] // 100 + size_bytes(item['reserve_amount'])
        require(total > 0, 'insufficient ' + key + ' after reserve')
        for parent in (BASE, BASE.parent):
            if (parent / filename).is_file():
                limit = read(parent / filename)
                if limit != 'max':
                    total = min(total, int(limit))
        totals[key] = total // PAGE * PAGE
    return totals


def reserve_capacity():
    # Apply reserves to the entire delegated subtree. Reconfiguration must
    # happen on a drained node. Never raise a systemd/administrator cap.
    caps = capacity()
    for name, key in [('memory', 'memory.max'), ('memsw', 'memory.swap.max'),
                      ('hugetlb', 'hugetlb.%s.max' % huge_size() if enabled('hugetlb') else '')]:
        item = CFG['cgroup'][name]
        if not enabled(name) or not (item['reserve_percent'] or size_bytes(item['reserve_amount'])):
            continue
        target = BASE / key
        value = caps[name]
        if name == 'hugetlb':
            page = meminfo()['Hugepagesize']
            value = value // page * page
        if read(target) != str(value):
            require(not any(BASE.glob('job-*')), 'drain before changing reserves')
            target.write_text(str(value))
            require(int(read(target)) == value, 'reserve readback failed')


def default_limit(section, job, available):
    item = CFG['cgroup'][section]
    resources = getattr(job, 'Resource_List', {})
    if not item['enforce_default'] or (item['exclhost_ignore_default'] and
            'place' in resources and 'exclhost' in str(resources['place'])):
        return available
    return size_bytes(item['default'])


def complete_memory(values):
    # Two independent quantities determine the third.
    result = dict(values)
    if 'mem' in result and 'vmem' in result:
        swap = result['vmem'] - result['mem']
        require(swap >= 0 and result.get('cgswap', swap) == swap, 'inconsistent vmem or cgswap')
        result['cgswap'] = swap
    elif 'cgswap' in result:
        if 'mem' in result:
            result['vmem'] = result['mem'] + result['cgswap']
        elif 'vmem' in result:
            result['mem'] = result['vmem'] - result['cgswap']
            require(result['mem'] > 0, 'no physical memory requested')
    return result


def fill_cgswap(event):
    resources = event.job.Resource_List
    keys = ('mem', 'vmem', 'cgswap')
    if 'select' in resources and resources['select']:
        result = []
        for chunk in str(resources['select']).split('+'):
            values = {}
            for piece in chunk.split(':'):
                key, sep, value = piece.partition('=')
                if sep and key in keys:
                    require(key not in values, 'duplicate ' + key)
                    values[key] = size_bytes(value)
            require(len(values) < 3, 'overconstrained select')
            for key, amount in complete_memory(values).items():
                if key not in values:
                    chunk += ':%s=%db' % (key, amount)
            result.append(chunk)
        resources['select'] = pbs.select('+'.join(result))
        if 'cgswap' in resources:
            resources['cgswap'] = None
    else:
        values = {k: size_bytes(resources[k]) for k in keys if k in resources and resources[k] is not None}
        require(len(values) < 3, 'overconstrained request')
        if event.type == pbs.MODIFYJOB and len(values) == 1:
            old = event.job_o.Resource_List
            for key in keys:
                if key not in values and key in old and old[key] is not None:
                    values[key] = size_bytes(old[key])
                    break
        for key, amount in complete_memory(values).items():
            if key not in values:
                resources[key] = pbs.size('%db' % amount)


def local_request(job, host):
    requests = {}
    for chunk in job.exec_vnode.chunks:
        name = chunk.vnode_name
        node = None
        if name != host:
            match = re.fullmatch(re.escape(host) + r'\[(\d+)\]', name)
            if not match:
                continue
            require(CFG['vnode_per_numa_node'], 'unexpected NUMA vnode')
            node = int(match[1])
        part = requests.setdefault(node, {})
        chunk_values = {}
        for key in chunk.chunk_resources.keys():
            if key not in ('ncpus', 'mem', 'vmem', 'cgswap', 'hpmem', 'ngpus', 'nmics'):
                continue
            value = chunk.chunk_resources[key]
            amount = (int(value) if key in ('ncpus', 'ngpus', 'nmics')
                      else int(pbs.size_to_kbytes(value)) * 1024)
            require(amount >= 0, 'negative ' + key)
            chunk_values[key] = amount
        if enabled('memsw'):
            chunk_values = complete_memory(chunk_values)
            # Aggregate swap deltas, not partial vmem totals. A second
            # chunk may have requested only physical memory.
            if 'mem' in chunk_values:
                chunk_values.pop('vmem', None)
        for key, value in chunk_values.items():
            part[key] = part.get(key, 0) + value
    require(requests and (len(requests) == 1 or None not in requests),
            'missing or ambiguous local vnode allocation')
    totals = {}
    for part in requests.values():
        for key, amount in part.items():
            totals[key] = totals.get(key, 0) + amount
    return totals, requests


def job_plan(job, host):
    values, nodes = local_request(job, host)
    cpus = values.get('ncpus', 0)
    require(cpus > 0 or not enabled('cpuset') or
            (CFG['cgroup']['cpuset']['allow_zero_cpus'] and enabled('cpu')),
            'requires positive ncpus')
    caps = capacity()
    if not enabled('memory') and enabled('memsw') and 'vmem' in values:
        values['mem'] = min(caps['memory'], values['vmem'])
    memory = round_page(values.get('mem', default_limit('memory', job, caps['memory'])))
    if enabled('memory') or enabled('memsw'):
        require(0 < memory <= caps['memory'], 'missing or excessive mem')
    swap = 0
    high = 'max'
    if enabled('memsw'):
        request = complete_memory(dict(values, mem=values.get('mem', memory)))
        swap = round_page(request.get('cgswap', min(default_limit('memsw', job, caps['memsw']),
                                                   caps['memsw'])))
        require(swap <= caps['memsw'], 'insufficient swap')
        if enabled('memory') and CFG['cgroup']['memory']['soft_limit']:
            high = str(memory)
            hard = min(memory + swap, caps['memory'])
            swap -= hard - memory
            memory = hard
    elif enabled('memory') and CFG['cgroup']['memory']['soft_limit']:
        high = str(memory)
        memory = caps['memory']
    if not enabled('memsw') and values.get('cgswap'):
        raise ValueError('cgswap requires memsw')
    huge = 0
    if enabled('hugetlb'):
        huge = values.get('hpmem', default_limit('hugetlb', job, caps['hugetlb']))
        require(huge <= caps['hugetlb'] and huge % meminfo()['Hugepagesize'] == 0,
                'invalid hugepage request')
    else:
        require(not values.get('hpmem'), 'hpmem requires hugetlb')
    return dict(cpus=cpus, memory=memory, swap=swap, high=high, huge=huge,
                gpus=values.get('ngpus', 0), mics=values.get('nmics', 0), nodes=nodes)


def allocation(job, host):
    plan = job_plan(job, host)
    return plan['cpus'], plan['memory'], plan['gpus']


def numa_cpus():
    allowed = cpu_list(read(BASE / 'cpuset.cpus.effective'))
    for spec in CFG['cgroup']['cpuset']['exclude_cpus']:
        allowed -= cpu_list(str(spec))
    nodes = {}
    for index in sorted(cpu_list(read(BASE / 'cpuset.mems.effective'))):
        path = SYS / ('node/node%d/cpulist' % index)
        if path.is_file():
            nodes[index] = cpu_list(read(path)) & allowed
    if not nodes:
        nodes[0] = allowed
    return nodes


def units(cpus):
    result = []
    for cpu in sorted(cpus):
        if CFG['use_hyperthreads'] and not CFG['ncpus_are_cores']:
            result.append({cpu})
            continue
        siblings = cpu_list(read(SYS / ('cpu/cpu%d/topology/thread_siblings_list' % cpu)))
        present = cpus & siblings
        if cpu == min(present):
            result.append(present if CFG['use_hyperthreads'] else {cpu})
    return result


def choose(group, count, requests):
    nodes = numa_cpus()
    choices = {n: units(cpus) for n, cpus in nodes.items()}
    occupied = set()
    jobs = {n: 0 for n in choices}
    for other in BASE.glob('job-*'):
        if other == group:
            continue
        assigned = cpu_list(read(other / 'cpuset.cpus'))
        occupied.update(assigned)
        for n, cpus in nodes.items():
            jobs[n] += bool(cpus & assigned)
    previous = cpu_list(read(group / 'cpuset.cpus')) if (group / 'cpuset.cpus').exists() else set()
    for n in choices:
        choices[n] = sorted((u for u in choices[n] if not u & occupied),
                            key=lambda u: (not bool(previous & u), min(u)))
    def rank(n):
        policy = CFG['placement_type']
        load = {'job_balanced': jobs[n], 'load_balanced': -len(choices[n]),
                'load_packed': len(choices[n])}[policy]
        return not bool(nodes[n] & previous), load, n

    chosen, mems = set(), set()
    if requests and None not in requests:
        for n, part in requests.items():
            wanted = part.get('ncpus', 0)
            require(n in choices and len(choices[n]) >= wanted, 'NUMA resources unavailable')
            for unit in choices[n][:wanted]:
                chosen.update(unit)
            mems.add(n)
    else:
        free = [(n, u) for n in sorted(choices, key=rank) for u in choices[n]]
        require(len(free) >= count, 'insufficient unassigned CPUs')
        for n, unit in free[:count]:
            chosen.update(unit)
            mems.add(n)
    if not mems or not CFG['cgroup']['cpuset']['mem_fences']:
        mems = cpu_list(read(BASE / 'cpuset.mems.effective'))
    return chosen, mems


def cpu_limits(count, threads):
    cfg = CFG['cgroup']['cpu']
    period = cfg['cfs_period_us']
    weight = 100 * (threads or count or cfg['zero_cpus_shares_fraction'])
    quota = 'max'
    if cfg['enforce_per_period_quota'] or not count:
        value = (threads or count or cfg['zero_cpus_quota_fraction'])
        quota = max(1000, int(period * value * cfg['cfs_quota_fudge_factor']))
        path = BASE / 'cpu.max'
        if path.is_file():
            parent, window = read(path).split()
            if parent != 'max':
                quota = min(quota, int(parent) * period // int(window))
                require(quota >= 1000, 'parent CPU quota too small')
    return {'cpu.max': '%s %d' % (quota, period), 'cpu.weight': str(max(1, min(10000, int(weight))))}


def settings(group, count, memory, plan=None, existing=False):
    plan = plan or {}
    limits = {}
    threads = 0
    if enabled('cpuset'):
        if existing:
            cpus = cpu_list(read(group / 'cpuset.cpus'))
            mems = cpu_list(read(group / 'cpuset.mems'))
            require(len(units(cpus)) == count, 'CPU count changed')
            nodes = numa_cpus()
            require(cpus <= set().union(*nodes.values()), 'CPU no longer available')
            if CFG['cgroup']['cpuset']['mem_fences'] and cpus:
                require(all(not ids.intersection(cpus) or n in mems for n, ids in nodes.items()),
                        'wrong memory fence')
            if plan.get('nodes') and None not in plan['nodes']:
                for node, part in plan['nodes'].items():
                    require(len(units(cpus & nodes[node])) == part.get('ncpus', 0),
                            'NUMA placement changed')
        else:
            cpus, mems = choose(group, count, plan.get('nodes'))
        limits['cpuset.mems'] = ','.join(map(str, sorted(mems)))
        limits['cpuset.cpus'] = ','.join(map(str, sorted(cpus)))
        threads = len(cpus)
    if enabled('cpu'):
        limits.update(cpu_limits(count, threads))
    if enabled('memory') or enabled('memsw'):
        limits['memory.max'] = str(memory)
        limits['memory.swap.max'] = str(plan.get('swap', 0))
        limits['memory.high'] = plan.get('high', 'max')
    if enabled('hugetlb'):
        limits['hugetlb.%s.max' % huge_size()] = str(plan['huge'])
    return limits


def verify_limits(group, limits):
    for key, expected in limits.items():
        actual = read(group / key)
        if key.startswith('cpuset.'):
            require(cpu_list(actual) == cpu_list(expected), key + ' changed')
            if expected and (group / (key + '.effective')).exists():
                require(cpu_list(read(group / (key + '.effective'))) == cpu_list(expected),
                        key + ' effective mask changed')
        else:
            require(actual == expected, key + ' changed')


def apply_limits(group, limits, resize=False):
    old = {}
    if resize:
        old = {key: read(group / key) for key in limits}
        for key, value in limits.items():
            if key.endswith('.max') and key != 'cpu.max' and value != 'max':
                current = group / (key[:-3] + 'current')
                require(int(read(current)) <= int(value), 'resize below current usage')
    written = []
    try:
        for key, value in limits.items():
            if old.get(key) == value:
                continue
            (group / key).write_text(value or '\n')
            written.append(key)
        verify_limits(group, limits)
    except Exception:
        if resize:
            for key in reversed(written):
                (group / key).write_text(old[key] or '\n')
            verify_limits(group, old)
        raise


JOB_ID = r'[0-9]+(?:\[[0-9]+\])?\.[A-Za-z0-9_.-]+'


def leaf(jobid):
    require(re.fullmatch(JOB_ID, jobid),
            'invalid PBS job ID')
    return BASE / ('job-' + jobid)


def read(path):
    return path.read_text().strip()


# The MoM distributes one Python hook. Keep the small x86_64 bpf(2)
# binding here so compute nodes need neither a compiler nor bpftool.
GPU_CONFIG = Path('/etc/pbs-cgroups-v2-gpus.json')
STATE = Path('/run/pbsjobsv2-grants')
BPF_PROG_LOAD, BPF_PROG_ATTACH = 5, 8
BPF_OBJ_GET_INFO_BY_FD, BPF_PROG_QUERY = 15, 16
BPF_PROG_TYPE_CGROUP_DEVICE, BPF_CGROUP_DEVICE = 15, 6
BPF_F_ALLOW_MULTI = 2


def device_number(path):
    node = path.stat()
    require(stat.S_ISCHR(node.st_mode), 'expected a character device')
    return [os.major(node.st_rdev), os.minor(node.st_rdev)]


def inventory(uuids, xml, dev=Path('/dev'), allow_mig=False):
    import xml.etree.ElementTree as ET
    require(isinstance(uuids, list) and 0 < len(uuids) <= 64
            and len(set(uuids)) == len(uuids), 'invalid GPU inventory')
    cards = {}
    for gpu in ET.fromstring(xml).findall('gpu'):
        uid = gpu.findtext('uuid')
        require(uid in uuids and uid not in cards and re.fullmatch(
            r'GPU-[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', uid),
            'unlisted or duplicate GPU')
        require(gpu.findtext('mig_mode/current_mig') in (('Disabled', 'N/A', 'Enabled') if allow_mig else ('Disabled', 'N/A')),
                'MIG or unknown MIG status')
        minor = int(gpu.findtext('minor_number'))
        require(0 <= minor < 254, 'invalid NVIDIA minor')
        node = device_number(dev / ('nvidia%d' % minor))
        require(node == [195, minor] and node not in cards.values(), 'GPU device mismatch')
        cards[uid] = node
    require(set(cards) == set(uuids), 'GPU inventory changed')
    control = device_number(dev / 'nvidiactl')
    uvm = device_number(dev / 'nvidia-uvm')
    require(control == [195, 255] and uvm[0] != 195 and uvm[1] == 0,
            'invalid NVIDIA shared devices')
    return dict(cards=cards, shared=[control, uvm])


def extra_rules(items):
    rules = []
    for item in items:
        if isinstance(item, list):
            require(len(item) in (2, 3) and re.fullmatch(r'[\w./-]+', item[0]),
                    'invalid device tuple')
            path = Path('/dev') / item[0]
            require(Path('/dev') in path.resolve().parents, 'invalid device path')
            dev = path.stat()
            require(stat.S_ISCHR(dev.st_mode) or stat.S_ISBLK(dev.st_mode), 'not a device')
            item = '%s %d:%s %s' % ('c' if stat.S_ISCHR(dev.st_mode) else 'b',
                                     os.major(dev.st_rdev), item[2] if len(item) == 3
                                     else os.minor(dev.st_rdev), item[1])
        match = re.fullmatch(r'([bc])\s+(\*|\d+):(\*|\d+)\s+([rwm]{1,3})', item)
        require(match, 'invalid device rule')
        kind, major, minor, access = match.groups()
        require(all(n == '*' or int(n) < 2 ** 20 for n in (major, minor)), 'bad device number')
        rules.append([kind, major, minor, access])
    return rules


def gpu_inventory():
    import xml.etree.ElementTree as ET
    require(not Path('/dev/kfd').exists(), 'unsupported accelerator')
    auto = enabled('devices') and CFG['discover_gpus']
    config = None
    if GPU_CONFIG.exists():
        info = GPU_CONFIG.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022,
                'unsafe GPU config ownership or mode')
        config = json.loads(read(GPU_CONFIG))
        require(set(config) == {'uuids'}, 'invalid GPU configuration')
    devices = dict(cards={}, shared=[])
    if config or (auto and list(Path('/dev').glob('nvidia[0-9]*'))):
        def smi(*args):
            return subprocess.check_output(['/usr/bin/nvidia-smi'] + list(args),
                                           env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'},
                                           cwd='/', timeout=8, stderr=subprocess.DEVNULL)
        xml = smi('-q', '-x')
        rows = ET.fromstring(xml).findall('gpu')
        ids = [row.findtext('uuid') for row in rows]
        devices = inventory(config['uuids'] if config else ids, xml, allow_mig=auto)
        devices['numa'] = {uid: device_node(number) for uid, number in devices['cards'].items()}
        for row in rows:
            bus = row.findtext('pci/pci_bus_id')
            if bus and re.fullmatch(r'[0-9a-fA-F]{4,8}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.\d', bus):
                path = Path('/sys/bus/pci/devices') / bus[-12:].lower() / 'numa_node'
                if path.is_file():
                    devices['numa'][row.findtext('uuid')] = max(0, int(read(path)))
        if any(row.findtext('mig_mode/current_mig') == 'Enabled' for row in rows):
            mig_inventory(devices, rows, smi('-L').decode())
    else:
        require(not any(Path('/dev').glob('nvidia*')) and
                not any(Path('/dev/dri').glob('renderD*')), 'requires a CPU-only host')
    mics = {node.name: device_number(node) for node in Path('/dev').glob('mic*')
            if re.fullmatch(r'mic\d+', node.name)}
    if mics:
        require(enabled('devices'), 'MICs require device filtering')
        devices['mics'] = mics
        devices.setdefault('numa', {}).update({k: device_node(v) for k, v in mics.items()})
    if enabled('devices'):
        devices['rules'] = extra_rules(CFG['cgroup']['devices']['allow'])
    return devices if enabled('devices') or config else None


def device_node(number):
    path = Path('/sys/dev/char/%d:%d/device/numa_node' % tuple(number))
    for parent in [path] + [p / 'numa_node' for p in path.parent.resolve().parents]:
        if parent.is_file():
            return max(0, int(read(parent)))
    return 0


def mig_inventory(devices, rows, listing):
    # Each GPU instance is one resource. All its compute instances share
    # the GI's resources. Resolve live UUIDs by physical UUID and MIG index.
    names = {}
    parent = None
    for line in listing.splitlines():
        match = re.search(r'\(UUID: (GPU-[\da-fA-F-]+)\)', line)
        if match:
            parent = match[1]
        match = re.search(r'Device\s+(\d+):\s*\(UUID: (MIG-[\w/-]+)\)', line)
        if match:
            require(parent and (parent, int(match[1])) not in names, 'ambiguous MIG inventory')
            names[parent, int(match[1])] = match[2]
    minors = dict(line.split() for line in read(Path('/proc/driver/nvidia-caps/mig-minors')).splitlines())
    def cap(name):
        minor = int(minors[name + '/access'])
        number = device_number(Path('/dev/nvidia-caps/nvidia-cap%d' % minor))
        require(number[1] == minor and number[0] not in (1, 5, 136, 195), 'invalid capability')
        return number

    devices.update(extra={}, visible={})
    for row in rows:
        if row.findtext('mig_mode/current_mig') != 'Enabled':
            continue
        uid = row.findtext('uuid')
        physical = devices['cards'].pop(uid)
        children = row.findall('mig_devices/mig_device')
        require(children, 'MIG enabled without instances')
        for child in children:
            gi = int(child.findtext('gpu_instance_id'))
            ci = int(child.findtext('compute_instance_id'))
            index = int(child.findtext('index'))
            name = 'gpu%d/gi%d' % (physical[1], gi)
            key = uid + '/gi%d' % gi
            devices['cards'][key] = cap(name)
            devices['numa'][key] = devices['numa'][uid]
            devices['extra'].setdefault(key, [physical]).append(cap(name + '/ci%d' % ci))
            devices['visible'].setdefault(key, []).append(names.pop((uid, index)))
    unique = [tuple(v) for v in devices['cards'].values()]
    unique.extend(tuple(v) for extra in devices['extra'].values() for v in extra[1:])
    visible = [uid for group in devices['visible'].values() for uid in group]
    require(not names and len(set(unique)) == len(unique) and len(set(visible)) == len(visible),
            'MIG inventory mismatch')


def environment(devices, ids):
    visible = []
    for uid in ids:
        if uid in devices['cards']:
            visible.extend(devices.get('visible', {}).get(uid, [uid]))
    env = {'CUDA_VISIBLE_DEVICES': ','.join(visible), 'CUDA_DEVICE_ORDER': 'PCI_BUS_ID'}
    if 'mics' in devices:
        env['OFFLOAD_DEVICES'] = ','.join(uid[3:] for uid in ids if uid in devices['mics'])
    return env


def device_program(numbers, rules=(), reserved=()):
    # linux/bpf.h bpf_cgroup_dev_ctx has access_type, major and minor.
    # Standard character devices and explicit grants precede extra site rules.
    insns = []

    def emit(code, dst, src=0, offset=0, imm=0):
        insns.append(struct.pack('<BBhi', code, dst | (src << 4), offset, imm))

    emit(0x61, 3, 1, 4)                    # major
    emit(0x61, 4, 1, 8)                    # minor
    emit(0xb7, 0, imm=1)
    # Type and access bits not granted by the rule must match exactly.
    def rule(kind, major, minor, rights, allow):
        missing = sum(bit for bit, key in [(1, 'm'), (2, 'r'), (4, 'w')] if key not in rights)
        matches = [(5, 2 if kind == 'c' else 1)]
        if major != '*':
            matches.append((3, int(major)))
        if minor != '*':
            matches.append((4, int(minor)))
        emit(0x61, 5, 1)
        emit(0x57, 5, imm=(missing << 16) | 65535)
        for pos, (reg, value) in enumerate(matches):
            emit(0x55, reg, offset=len(matches) - pos + int(not allow), imm=value)
        if not allow:
            emit(0xb7, 0, imm=0)
        emit(0x95, 0)

    rule('c', 136, '*', 'rw', True)
    for major, minor in [(1, m) for m in (3, 5, 7, 8, 9)] + [(5, 0), (5, 2)] + numbers:
        rule('c', major, minor, 'rw', True)
    # Even a legacy "c *:* rwm" rule cannot bypass job-specific grants.
    for major in sorted(reserved):
        rule('c', major, '*', 'rwm', False)
    for item in rules:
        rule(*item, allow=True)
    emit(0xb7, 0, imm=0)
    emit(0x95, 0)
    require(len(insns) <= 4096, 'device program too large')
    return b''.join(insns)


def bpf(command, data):
    import ctypes
    require(os.uname().machine == 'x86_64' and ctypes.sizeof(ctypes.c_void_p) == 8,
            'GPU mode requires x86_64')
    libc = ctypes.CDLL(None, use_errno=True)
    result = libc.syscall(321, command, ctypes.byref(data), ctypes.sizeof(data))
    if result < 0:
        error = ctypes.get_errno()
        raise OSError(error, 'bpf(%d) %s' % (command, os.strerror(error)))
    return result


def program_id(group):
    import ctypes as ct
    fd = os.open(str(group), os.O_RDONLY | os.O_DIRECTORY)
    try:
        prog = ct.c_uint32()
        data = ct.create_string_buffer(struct.pack('<IIIIQI', fd, BPF_CGROUP_DEVICE,
                                                  0, 0, ct.addressof(prog), 1), 32)
        bpf(BPF_PROG_QUERY, data)
        require(struct.unpack_from('<I', data, 24)[0] == 1 and prog.value,
                'missing device filter')
        return prog.value
    finally:
        os.close(fd)


def apply_filter(group, numbers, rules=(), reserved=()):
    import ctypes as ct
    code = device_program(numbers, rules, reserved)
    instructions = ct.create_string_buffer(code)
    license_name = ct.create_string_buffer(b'AGPL-3.0-only')
    # EL8 rejects a nonzero expected_attach_type for this program type.
    # Set BPF_CGROUP_DEVICE at attach time only.
    data = ct.create_string_buffer(struct.pack(
        '<IIQQ', BPF_PROG_TYPE_CGROUP_DEVICE, len(code) // 8,
        ct.addressof(instructions), ct.addressof(license_name)), 72)
    prog = bpf(BPF_PROG_LOAD, data)
    try:
        info = ct.create_string_buffer(8)
        bpf(BPF_OBJ_GET_INFO_BY_FD, ct.create_string_buffer(
            struct.pack('<IIQ', prog, 8, ct.addressof(info)), 16))
        fd = os.open(str(group), os.O_RDONLY | os.O_DIRECTORY)
        try:
            bpf(BPF_PROG_ATTACH, ct.create_string_buffer(struct.pack(
                '<IIII', fd, prog, BPF_CGROUP_DEVICE, BPF_F_ALLOW_MULTI), 16))
        finally:
            os.close(fd)
        ident = struct.unpack_from('<I', info, 4)[0]
        require(program_id(group) == ident, 'device filter mismatch')
        return ident
    finally:
        os.close(prog)


def secure_state():
    info = STATE.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o077,
            'unsafe grant directory')


def grant(group, devices):
    # Only root owns these records. Never trust job-supplied environment
    # variables or a stale file from another instance of the same job.
    secure_state()
    record = json.loads(read(STATE / group.name))
    require(record['inode'] == group.stat().st_ino and record['devices'] == devices
            and record['program'] == program_id(group), 'GPU grant or filter changed')
    ids = record['uuids']
    require(len(set(ids)) == len(ids) and set(ids) <= set(devices['cards']) | set(devices.get('mics', {})),
            'invalid GPU grant')
    return ids


def assign(group, devices, count, mics=0, requests=None):
    STATE.mkdir(mode=0o700, exist_ok=True)
    secure_state()
    cards = devices['cards']
    coprocessors = devices.get('mics', {})
    available = set(cards) | set(coprocessors)
    for other in BASE.glob('job-*'):
        if other != group:
            available.difference_update(grant(other, devices))
    ids = []
    for node, part in (requests or {None: dict(ngpus=count, nmics=mics)}).items():
        for inventory_map, key in ((cards, 'ngpus'), (coprocessors, 'nmics')):
            candidates = [uid for uid in inventory_map if uid in available and (
                node is None or devices.get('numa', {}).get(uid, 0) == node)]
            need = part.get(key, 0)
            require(0 <= need <= len(candidates), 'insufficient unassigned ' + key)
            preferred = set()
            if node is None and (group / 'cpuset.cpus').is_file() and (BASE / 'cpuset.cpus.effective').is_file():
                mask = cpu_list(read(group / 'cpuset.cpus'))
                preferred = {n for n, cpus in numa_cpus().items() if mask & cpus}
            def rank(uid):
                return (devices.get('numa', {}).get(uid, 0) not in preferred, inventory_map[uid])
            ids.extend(sorted(candidates, key=rank)[:need])
    require(len(ids) == count + mics, 'inconsistent accelerator request')
    numbers = [cards[uid] if uid in cards else coprocessors[uid] for uid in ids]
    if count:
        numbers.extend(devices['shared'])
    for uid in ids:
        numbers.extend(devices.get('extra', {}).get(uid, []))
    rules = devices.get('rules', [])
    if rules:
        reserved = {num[0] for num in list(cards.values()) + list(coprocessors.values())
                    + devices['shared'] + sum(devices.get('extra', {}).values(), [])}
        ident = apply_filter(group, numbers, rules, reserved)
    else:
        ident = apply_filter(group, numbers)
    record = dict(inode=group.stat().st_ino, devices=devices, program=ident, uuids=ids)
    with (STATE / group.name).open('x') as stream:
        json.dump(record, stream)
    return ids


def check_host():
    conf = pbs.get_pbs_conf()
    home = conf.get('PBS_MOM_HOME') or conf['PBS_HOME']
    legacy = Path(home) / 'mom_priv/hooks/pbs_cgroups.HK'
    # MoM omits the enabled key for an enabled site hook.
    if legacy.exists():
        require('enabled=false' in read(legacy).lower().splitlines(),
                'disable the legacy cgroups hook before enabling v2')
    require(any(row.split()[1:3] == [str(ROOT), 'cgroup2']
                for row in Path('/proc/mounts').read_text().splitlines()),
            'requires a unified cgroup2 mount')
    controllers = {k for k in ('cpu', 'cpuset', 'memory', 'hugetlb') if enabled(k)}
    if enabled('memsw'):
        controllers.add('memory')
    require(controllers <= set(read(BASE / 'cgroup.subtree_control').split()),
            'missing delegated controllers')
    require(read(BASE / 'manager/cgroup.procs'), 'missing delegation service')


def remove(group):
    if group.exists():
        # No process migration, forced kills or reuse of a populated group.
        require('populated 0' in read(group / 'cgroup.events').splitlines(),
                'job cgroup still populated')
        group.rmdir()
    try:
        secure_state()
        (STATE / group.name).unlink()
    except FileNotFoundError:
        pass


def read_count(path):
    return int(read(path)) if path.is_file() else 0


def counters(path):
    return {key: int(value) for key, value in (line.split() for line in
            read(path).splitlines())} if path.exists() else {}


def usage(job, final=False):
    group = leaf(job.id)
    if not group.exists():
        return
    used = job.resources_used

    def previous(key):
        return used[key] if key in used and used[key] is not None else 0

    def report(key, amount):
        kb = max((amount + 1023) // 1024, int(pbs.size_to_kbytes(previous(key)))
                 if previous(key) else 0)
        used[key] = pbs.size('%dkb' % kb)

    if enabled('cpuacct'):
        usec = counters(group / 'cpu.stat').get('usage_usec', 0)
        used['cput'] = pbs.duration(max(int(previous('cput')), usec // 1000000))
        wall = int(previous('walltime'))
        if wall > 0:
            used['cpupercent'] = pbs.pbs_int(usec // (10000 * wall))
    messages = []
    if enabled('memory') or enabled('memsw'):
        memory = read_count(group / 'memory.current')
        peak = max(memory, read_count(group / 'memory.peak'))
        if enabled('memory'):
            report('mem', peak)
        events = counters(group / 'memory.events')
        if events.get('oom_kill', 0):
            messages.append('cgroup v2 memory limit exceeded (oom_kill)')
        elif events.get('oom', 0) or events.get('max', 0):
            messages.append('cgroup v2 memory limit reached')
        if enabled('memsw'):
            # Adding independent peaks would overstate simultaneous use.
            report('vmem', max(peak, memory + read_count(group / 'memory.swap.current')))
            if any(counters(group / 'memory.swap.events').get(k) for k in ('max', 'fail')):
                messages.append('cgroup v2 swap limit reached')
    if enabled('hugetlb'):
        name = 'hugetlb.' + huge_size()
        report('hpmem', max(read_count(group / (name + '.current')),
                            read_count(group / (name + '.peak'))))
        if counters(group / (name + '.events')).get('max'):
            messages.append('cgroup v2 hugepage limit reached')
    if messages:
        text = ', '.join(messages)
        pbs.logjobmsg(job.id, text)
        try:
            info = json.loads(str(previous('diag_messages') or '{}'))
            host = pbs.get_local_nodename()
            existing = info.get(host, '')
            info[host] = ', '.join([existing] * bool(existing) +
                                   [m for m in messages if m not in existing])
            used['diag_messages'] = json.dumps(info)
        except (KeyError, AttributeError, TypeError, ValueError):
            pbs.logjobmsg(job.id, 'Could not update diag_messages')
        if final and job.in_ms_mom():
            # Never follow a job-controlled symlink or open a FIFO as root.
            name = job.stdout_file() if str(job.Join_Path) == 'oe' else job.stderr_file()
            if name and Path(name).parent == mom_home() / 'spool':
                try:
                    fd = os.open(name, os.O_APPEND | os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                    try:
                        if stat.S_ISREG(os.fstat(fd).st_mode):
                            os.write(fd, (text + '\n').encode())
                    finally:
                        os.close(fd)
                except OSError as exc:
                    pbs.logjobmsg(job.id, str(exc))


def publish(event, devices):
    host = pbs.get_local_nodename()
    totals = capacity()
    nodes = numa_cpus() if enabled('cpuset') else {0: set(os.sched_getaffinity(0))}
    per_node = CFG['vnode_per_numa_node']
    mem = {}
    for n in nodes:
        path = SYS / ('node/node%d/meminfo' % n)
        mem[n] = meminfo(path)['MemTotal'] if per_node else 1
    total = sum(mem.values())
    require(total > 0, 'missing node memory')
    kind = mom_home() / 'mom_priv/vntype'
    for n in ([None] + sorted(nodes) if per_node else [None]):
        name = host if n is None else '%s[%d]' % (host, n)
        if name not in event.vnode_list:
            event.vnode_list[name] = pbs.vnode(name)
        resources = event.vnode_list[name].resources_available
        if CFG['propagate_vntype_to_server'] and kind.is_file():
            resources['vntype'] = read(kind)
        weight = (0 if per_node else total) if n is None else mem[n]
        cpus = nodes[n] if n is not None else (set() if per_node else set().union(*nodes.values()))
        resources['ncpus'] = pbs.pbs_int(len(units(cpus)))

        def share(section):
            amount = totals[section] * weight // total
            return max(0, amount - CFG['cgroup'][section]['vnode_hidden_mb'] * 1024 ** 2) // 1024

        if enabled('memory'):
            resources['mem'] = pbs.size('%dkb' % share('memory'))
        if enabled('memsw'):
            resources['vmem'] = pbs.size('%dkb' % (share('memory') + share('memsw')))
            if CFG['cgroup']['memsw']['manage_cgswap']:
                resources['cgswap'] = pbs.size('%dkb' % share('memsw'))
        if enabled('hugetlb'):
            resources['hpmem'] = pbs.size('%dkb' % share('hugetlb'))
        if devices:
            for kind_name, key in [('cards', 'ngpus'), ('mics', 'nmics')]:
                if kind_name in devices:
                    count = sum(not per_node or devices.get('numa', {}).get(uid, 0) == n
                                for uid in devices[kind_name])
                    resources[key] = pbs.pbs_int(count)


def job_env(jobid, devices=None, ids=()):
    path = mom_home() / 'aux' / (jobid + '.env')
    if devices is None:
        if path.exists():
            path.unlink()
        return
    env = environment(devices, ids)
    path.parent.mkdir(mode=0o755, exist_ok=True)
    import tempfile
    with tempfile.NamedTemporaryFile(mode='w', dir=str(path.parent), delete=False) as stream:
        stream.write('\n'.join('%s=%s' % item for item in env.items()))
    try:
        os.chmod(stream.name, 0o644)
        os.replace(stream.name, str(path))
    finally:
        if os.path.exists(stream.name):
            os.unlink(stream.name)


def health(event, busy):
    # Only undo an offline action bearing the exact marker we wrote.
    host = pbs.get_local_nodename()
    marker = 'pbs_cgroups_v2 busy orphan '
    for name, vnode in event.vnode_list.items():
        if not re.fullmatch(re.escape(host) + r'(?:\[\d+\])?', name):
            continue
        comment = str(vnode.comment or '')
        if busy and not comment and not int(vnode.state) & pbs.ND_OFFLINE:
            vnode.state = pbs.ND_OFFLINE
            vnode.comment = marker + str(int(time.time()))
        elif not busy and CFG['online_offlined_nodes'] and re.fullmatch(marker + r'\d+', comment):
            if time.time() - int(comment.split()[-1]) >= CFG['online_nodes_min_delay']:
                current = pbs.server().vnode(name)
                if current and str(current.comment) == comment and int(current.state) == pbs.ND_OFFLINE:
                    vnode.state = pbs.ND_FREE
                    vnode.comment = None


def periodic(event):
    # A periodic event can carry a stale job_list across a concurrent begin.
    live = set(event.job_list.keys())
    pending = mom_home() / 'mom_priv/jobs'
    require(pending.is_dir(), 'cannot establish local MoM jobs')
    now = time.time()
    busy = False
    candidates = set(BASE.glob('job-*'))
    if STATE.exists():
        secure_state()
        candidates.update(BASE / path.name for path in STATE.glob('job-*'))
    for group in sorted(candidates):
        jobid = group.name[4:]
        if not re.fullmatch(JOB_ID, jobid):
            continue
        if jobid in live:
            if CFG['periodic_resc_update']:
                try:
                    usage(event.job_list[jobid])
                except Exception as error:
                    pbs.logjobmsg(jobid, 'periodic usage failed: %s' % error)
            continue
        if (pending / (jobid + '.JB')).exists():
            continue
        target = group if group.exists() else STATE / group.name
        if now - target.stat().st_ctime < CFG['job_setup_timeout']:
            continue
        if group.exists() and counters(group / 'cgroup.events').get('populated') != 0:
            pbs.logjobmsg(jobid, 'preserving populated orphan')
            busy = True
            continue
        had_grant = (STATE / group.name).exists()
        remove(group)
        if had_grant:
            job_env(jobid)
    health(event, busy)


def create(group, count, memory, devices=None, gpus=0, plan=None):
    plan = plan or {}
    mics = plan.get('mics', 0)
    require(devices is not None or not (gpus or mics), 'GPU or MIC mode is disabled')
    remove(group)
    limits = settings(group, count, memory, plan)
    group.mkdir()
    try:
        apply_limits(group, limits)
        if devices is not None:
            return assign(group, devices, gpus, mics, plan.get('nodes'))
    except Exception:
        remove(group)
        raise


def attach(group, pid, count, memory, plan=None):
    require(pid > 1, 'invalid task PID')
    verify_limits(group, settings(group, count, memory, plan, existing=True))
    (group / 'cgroup.procs').write_text(str(pid))


def finish(group):
    # Only explicit PBS end/abort events may terminate residual processes.
    # Never kill from a periodic job_list snapshot, or by recycled PID.
    if group.exists() and CFG['kill_on_end'] and counters(group / 'cgroup.events').get('populated'):
        target = group / 'cgroup.kill'
        require(target.is_file(), 'cgroup.kill unavailable for busy job')
        target.write_text('1')
        until = time.monotonic() + CFG['kill_timeout']
        while counters(group / 'cgroup.events').get('populated'):
            require(time.monotonic() < until, 'timed out waiting for empty cgroup')
            time.sleep(0.1)
    had_grant = (STATE / group.name).exists()
    remove(group)
    if had_grant:
        job_env(group.name[4:])


def session_pids(pid, job):
    import pwd
    uid = pwd.getpwnam(job.euser).pw_uid
    sid = os.getsid(pid)
    require(sid > 1, 'invalid session')
    def eligible(proc):
        if proc.stat().st_uid != uid:
            return False
        current = read(proc / 'cgroup').splitlines()
        subtree = '0::/' + str(BASE.relative_to(ROOT)) + '/job-'
        return not any(row.startswith(subtree) and row != subtree + job.id for row in current)

    require(pid > 1 and eligible(Path('/proc') / str(pid)), 'attach process owner mismatch')
    yield pid
    for proc in Path('/proc').glob('[0-9]*'):
        target = int(proc.name)
        if target == pid:
            continue
        try:
            if target > 1 and os.getsid(target) == sid and eligible(proc):
                yield target
        except (FileNotFoundError, ProcessLookupError):
            continue


def validate_grant(group, devices, plan):
    if devices is None:
        require(not plan['gpus'] and not plan['mics'] and not (STATE / group.name).exists(),
                'GPU mode changed')
        return []
    ids = grant(group, devices)
    require(len(set(ids) & set(devices['cards'])) == plan['gpus'] and
            len(ids) == plan['gpus'] + plan['mics'], 'accelerator request changed')
    for node, part in plan['nodes'].items():
        if node is not None:
            for kind, key in [('cards', 'ngpus'), ('mics', 'nmics')]:
                require(sum(uid in devices.get(kind, {}) and devices['numa'][uid] == node
                            for uid in ids) == part.get(key, 0), 'device locality changed')
    return ids


def dispatch(event):
    if event.type == pbs.EXECHOST_STARTUP:
        devices = gpu_inventory()
        reserve_capacity()
        if CFG['publish_resources'] or CFG['vnode_per_numa_node']:
            publish(event, devices)
        return
    if event.type == pbs.EXECHOST_PERIODIC:
        periodic(event)
        return
    job = event.job
    group = leaf(job.id)
    if event.type in (pbs.EXECJOB_END, pbs.EXECJOB_ABORT):
        finish(group)
    elif event.type == pbs.EXECJOB_EPILOGUE:
        usage(job, True)
    elif event.type == pbs.EXECJOB_POSTSUSPEND:
        # PBS has already signalled the session. Keep all reservations.
        return
    else:
        if event.type == pbs.EXECJOB_RESIZE:
            require(group.is_dir(), 'missing resize target')
        plan = job_plan(job, pbs.get_local_nodename())
        count, memory = plan['cpus'], plan['memory']
        devices = gpu_inventory()
        replace_empty = (event.type == pbs.EXECJOB_RESIZE and devices is not None
                         and counters(group / 'cgroup.events').get('populated') == 0)
        if event.type == pbs.EXECJOB_BEGIN or replace_empty:
            if replace_empty:
                # Rebuild the BPF grant only when no old task can still hold
                # the device open. Check the old policy before replacing it.
                grant(group, devices)
                finish(group)
            ids = create(group, count, memory, devices, plan['gpus'], plan)
            if devices is not None:
                try:
                    job_env(job.id, devices, ids)
                except Exception:
                    remove(group)
                    raise
        elif event.type in (pbs.EXECJOB_LAUNCH, pbs.EXECJOB_ATTACH, pbs.EXECJOB_RESIZE,
                            pbs.EXECJOB_PRERESUME):
            ids = validate_grant(group, devices, plan)
            if event.type == pbs.EXECJOB_RESIZE:
                apply_limits(group, settings(group, count, memory, plan), resize=True)
            elif event.type == pbs.EXECJOB_PRERESUME:
                verify_limits(group, settings(group, count, memory, plan, existing=True))
            elif event.type == pbs.EXECJOB_LAUNCH:
                if devices is not None:
                    for key, val in environment(devices, ids).items():
                        event.env[key] = val.replace(',', r'\,')
                pid = os.getppid()
                attach(group, pid, count, memory, plan)
                if enabled('memsw') and CFG['manage_rlimit_as']:
                    import resource
                    resources = job.Resource_List
                    limit = (size_bytes(resources['pvmem']) if 'pvmem' in resources
                             and resources['pvmem'] else resource.RLIM_INFINITY)
                    resource.prlimit(pid, resource.RLIMIT_AS, (limit, limit))
            else:
                for pid in session_pids(int(event.pid), job):
                    attach(group, pid, count, memory, plan)
        else:
            raise ValueError('unsupported event')


def main():
    event = pbs.event()
    try:
        if event.type in (pbs.QUEUEJOB, pbs.MODIFYJOB):
            fill_cgswap(event)
            event.accept()
            return
        if not configure(event):
            event.accept()
            return
        check_host()
        fd = os.open(str(BASE), os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            dispatch(event)
        finally:
            os.close(fd)
    except Exception as error:
        reason = str(error) if isinstance(error, (OSError, ValueError)) else type(error).__name__
        message = 'pbs_cgroups_v2 event %s: %.180s' % (event.type, reason)
        pbs.logmsg(pbs.EVENT_ERROR, message)
        if event.type in (pbs.EXECJOB_BEGIN, pbs.EXECJOB_LAUNCH):
            event.job.Hold_Types = pbs.hold_types("s")
            event.job.rerun()
        event.reject(message)
        return
    event.accept()


if __name__ in ('builtins', '__builtin__'):
    main()
