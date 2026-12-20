#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p seed
cat >seed/meta-data <<'DATA'
instance-id: openpbs-offline
local-hostname: pbs-lab
DATA
printf 'version: 2\nethernets: {}\n' >seed/network-config
cat >seed/user-data <<'DATA'
#cloud-config
users: []
ssh_pwauth: false
ssh_genkeytypes: [ed25519]
write_files:
  - path: /etc/systemd/system/openpbs-lab.service
    content: |
      [Unit]
      Description=Offline PBS lab serial runner
      After=local-fs.target
      [Service]
      ExecStart=/bin/bash /root/lab-boot.sh
      [Install]
      WantedBy=multi-user.target
  - path: /root/lab-boot.sh
    permissions: '0700'
    encoding: b64
DATA
printf '    content: %s\n' "$(base64 -w0 "$here/boot.sh")" >>seed/user-data
cat >>seed/user-data <<'DATA'
runcmd:
  - [systemctl, daemon-reload]
  - [systemctl, enable, --now, openpbs-lab.service]
DATA
