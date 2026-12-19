#!/usr/bin/env bash
# Keep the original Rocky 8.10 entry point for local release checks.
export ROCKY_VERSION=8.10
exec bash "$(dirname "$0")/ci-rocky.sh"
