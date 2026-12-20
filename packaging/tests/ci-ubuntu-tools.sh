#!/usr/bin/env bash
# Keep unrelated third-party repositories on the hosted runner out of the release path.
set -Eeuo pipefail
source_list=/etc/apt/sources.list.d/ubuntu.sources
if [[ ! -s $source_list ]]; then source_list=/etc/apt/sources.list; fi
test -s "$source_list"
options=(-o "Dir::Etc::sourcelist=$source_list" -o Dir::Etc::sourceparts=- -o Acquire::Retries=3)
sudo apt-get "${options[@]}" update
sudo apt-get "${options[@]}" install -y "$@"
