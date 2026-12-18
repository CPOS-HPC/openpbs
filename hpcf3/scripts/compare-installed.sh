#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/../../artifacts"
for role in client devel server execution; do
    name=openpbs-$role
    if ! rpm -q --quiet "$name-23.06.06-0.x86_64"; then continue; fi
    rpm -q --qf '%{NAME}-%{VERSION}-%{RELEASE}.%{ARCH} %{VENDOR}\n' "$name"
    for field in requires provides conflicts obsoletes scripts list permissions; do
        args=("--$field")
        if [[ $field == permissions ]]; then
            args=(--qf '[%{FILENAMES}|%{FILEMODES:perms}|%{FILEUSERNAME}|%{FILEGROUPNAME}|%{FILEFLAGS:fflags}|%{FILELINKTOS}\n]')
        fi
        rpm -q "${args[@]}" "$name" >"manifests/$role.old"
        rpm -qp "${args[@]}" RPMS/x86_64/"$name"-23.06.06-*.rpm >"manifests/$role.new"
        diff -u "manifests/$role.old" "manifests/$role.new" >"manifests/installed-$role-$field.diff" || [[ $? == 1 ]]
    done
    rm -f "manifests/$role.old" "manifests/$role.new"
done
