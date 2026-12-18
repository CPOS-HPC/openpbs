"""Read ordered OpenPBS accounting records without updating the source."""
import collections
import json
import re
import shlex
import sys


def allocation(value):
    """Sum repeated vnodes in a static exec_vnode, retaining unknown CPU counts."""
    if not value:
        return None
    result = {}
    for chunk in value.split('+'):
        name, *attrs = chunk.strip('()').split(':')
        if not name or any(c in name for c in '()='):
            raise ValueError('invalid vnode')
        counts = [a[6:] for a in attrs if a.startswith('ncpus=')]
        if len(counts) > 1 or (counts and not counts[0].isdigit()):
            raise ValueError('invalid ncpus')
        if not counts or result.get(name, 0) is None:
            result[name] = None
        else:
            result[name] = result.get(name, 0) + int(counts[0])
    return result


def fields(payload):
    result = {}
    for word in shlex.split(payload):
        key, sep, value = word.partition('=')
        if not sep or key not in ('ctime', 'qtime', 'start', 'end', 'run_count', 'exec_vnode'):
            continue
        if key in result:
            raise ValueError('ambiguous field ' + key)
        if key != 'exec_vnode':
            if not re.fullmatch('[0-9]+', value):
                raise ValueError('invalid ' + key)
            value = int(value)
        result[key] = value
    return result


def difference(later, earlier):
    if later is None or earlier is None:
        return None
    if later < earlier:
        raise ValueError('out-of-order times')
    return later - earlier


def read_jobs(lines):
    """One chronological, non-overlapping input stream with unique full job IDs."""
    jobs = {}
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            _, event, job_id, payload = line.rstrip('\n').split(';', 3)
            if event not in ('Q', 'S', 'R', 'E'):
                continue
            attrs = fields(payload)
            job = jobs.setdefault(job_id, dict(submitted=None, queued=None,
                                               initial_wait_s=None, attempts=[]))
            runs = job['attempts']
            previous = runs[-1] if runs else None
            if previous and previous['terminal'] == 'E':
                raise ValueError('event after final end')
            if job['submitted'] is None:
                job['submitted'] = attrs.get('ctime')
            if job['queued'] is None:
                job['queued'] = attrs.get('qtime')
            if event == 'Q':
                continue
            start = attrs.get('start')
            if not start:
                raise ValueError('missing start')
            if event == 'S':
                retry = None
                if previous:
                    if start <= previous['start']:
                        raise ValueError('ambiguous or reordered start')
                    retry = difference(start, previous['end'])
                else:
                    if attrs.get('run_count', 1) <= 1:
                        job['initial_wait_s'] = difference(start, job['queued'])
                runs.append(dict(start=start, end=None, terminal=None,
                                 runtime_s=None, retry_wait_s=retry,
                                 run_count=attrs.get('run_count'),
                                 exec_vnode=attrs.get('exec_vnode'),
                                 vnodes=allocation(attrs.get('exec_vnode'))))
                continue
            if not previous or previous['terminal'] or previous['start'] != start:
                raise ValueError('unmatched terminal record')
            count = attrs.get('run_count', previous['run_count'])
            if previous['run_count'] not in (None, count):
                raise ValueError('conflicting run_count')
            if len(runs) == 1 and count and count > 1:
                # The first observed start is not the initial start.
                job['initial_wait_s'] = None
            end = attrs.get('end') or None
            previous.update(terminal=event, end=end, runtime_s=difference(end, start),
                            run_count=count)
            if previous['vnodes'] is None:
                previous['exec_vnode'] = attrs.get('exec_vnode')
                previous['vnodes'] = allocation(previous['exec_vnode'])
        except ValueError as exc:
            raise ValueError('line %d: %s' % (number, exc)) from exc
    return jobs


def summarize(jobs):
    periods = collections.defaultdict(list)
    excluded = 0
    for job in jobs.values():
        for run in job['attempts']:
            if run['end'] is None or not run['vnodes']:
                excluded += 1
                continue
            for node, cpus in run['vnodes'].items():
                periods[node].append((run['start'], run['end'], cpus))
    nodes = {}
    for node, spans in periods.items():
        end = occupied = total = cpu = 0
        for begin, finish, count in sorted(spans, key=lambda s: s[:2]):
            total += finish - begin
            occupied += max(0, finish - max(begin, end))
            end = max(finish, end)
            cpu = None if count is None or cpu is None else cpu + (finish - begin) * count
        nodes[node] = dict(occupied_s=occupied, summed_job_s=total, allocated_cpu_s=cpu)
    return dict(vnodes=nodes, excluded_attempts=excluded)


if __name__ == '__main__':
    jobs = read_jobs(sys.stdin)
    print(json.dumps(dict(jobs=jobs, **summarize(jobs)), sort_keys=True, indent=2))
