#!/usr/bin/env bash
set -Eeuo pipefail
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
cd "$tmp"
cat >input <<'INPUT'
pbs.event().hook_name=proto
pbs.event().hook_type=site
pbs.event().type=queuejob
pbs.event().requestor=user1
pbs.event().requestor_host=host1
pbs.event().job.id=72
pbs.event().job.Job_Name=job1
pbs.event().job.Resource_List[ncpus]=5
INPUT
cat >hook.py <<'PY'
import pbs
import sys
if not sys.flags.isolated or not sys.flags.ignore_environment:
    pbs.event().reject('Python isolation disabled')
if str(pbs.event().job.Job_Name) != 'job1':
    pbs.event().reject('Unexpected job name '+repr(pbs.event().job.Job_Name))
pbs.event().job.Job_Name = 'hook_pass'
pbs.event().accept()
PY
/opt/pbs/bin/pbs_python --hook -i "$tmp/input" -o "$tmp/out" -L "$tmp" "$tmp/hook.py"
cat out
grep -q 'hook_pass' out
