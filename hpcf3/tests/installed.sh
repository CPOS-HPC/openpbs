#!/usr/bin/env bash
set -Eeuo pipefail
# Read-only checks. Installation is performed by the container entry point.
for tool in qstat qsub; do
    result=$("/opt/pbs/bin/$tool" --version 2>&1)
    echo "$tool $result"
    [[ $result == "pbs_version = ${1:?expected version}" ]]
done
[[ $(stat -c %a:%u:%g /opt/pbs/sbin/pbs_iff) == 4755:0:0 ]]
count=0
while IFS= read -r -d '' f; do
    if readelf -h "$f" 2>/dev/null | grep -E 'Type:.*(EXEC|DYN)' >/dev/null; then
        libs=$(ldd "$f")
        echo "$f" "$libs"
        [[ $libs != *'not found'* ]]
        ((count+=1))
    fi
done < <(find /opt/pbs -type f -print0)
((count > 0))
echo "Resolved $count ELF files"
