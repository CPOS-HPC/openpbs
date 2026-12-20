#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
[[ ! -e lab.iso && ! -e seed.iso ]]
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p seed media
cp -r "$here/v2" media/
cp "$here/../../examples/cgroups-v2/pbsjobsv2.service" media/v2/
cp "$here"/{provision.sh,boot.sh,db.sh,offline.sh,history-count.sh,cgroups.sh,memory.py,faults.py,recovery.py,ptl_history.py,ptl_restart.py,live-jobs.sh,restore-controller.sh,datastore.sql,history.sql,scenario.sh,mixed.sh,client.sh,verify.sh} media/
git -C "$here/../../.." archive HEAD:test/fw ptl | tar -xf - -C media
bash "$here/seed.sh"
export PYTHONPATH=$PWD/py
python3.12 py/bin/pycdlib-genisoimage -quiet -R -J -V cidata -o seed.iso seed
python3.12 py/bin/pycdlib-genisoimage -quiet -R -iso-level 3 -V OPENPBSLAB -o lab.iso media
