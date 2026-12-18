#!/usr/bin/env bash
# Run only in a fresh checkout on a disposable x86_64 Docker runner.
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
export ENGINE=docker
case ${PROFILE:?select hardened or compat} in
    hardened) out=artifacts ;;
    compat) out=artifacts/compat ;;
    *) exit 2 ;;
esac
[[ ! -e artifacts && $(uname -m) == x86_64 ]]
[[ $(git rev-parse HEAD) == "${GITHUB_SHA:-$(git rev-parse HEAD)}" ]]
make -C packaging builddeps
packaging/scripts/builddeps.sh test
builder() {
    docker run --rm --network=none --user "$(id -u):$(id -g)" \
        -v "$PWD:/src" -w /src -e HOME=/tmp -e PROFILE \
        localhost/openpbs-builder:8.10 "$@"
}
builder env PYTHONPATH=test/fw python3 -B packaging/tests/gpu/test_policy.py
builder python3 -B packaging/tests/gpu/test_hook.py
builder python3 -B packaging/tests/vm/test_recovery.py
builder python3 -B packaging/tests/vm/v2/test_hook.py
builder python3 -B packaging/tests/vm/v2/test_gpu.py
builder env PYTHONPATH=test/fw python3 -B packaging/examples/accounting/test_attempts.py
builder make -C packaging check all JOBS=2
mkdir -p "$out/manifests"
for image in builder test; do
    docker image inspect --format '{{.Id}}' "localhost/openpbs-$image:8.10" >"$out/manifests/$image.image"
done
builder rpm -qa --qf '%{NEVRA}\n' | LC_ALL=C sort >"$out/manifests/builder-packages.txt"
# A new container receives the SRPM and runs the existing clean rebuild gate.
builder make -C packaging rebuild bundle JOBS=2
(cd "$out" && sha256sum -c checksums/SHA256SUMS && sha256sum -c ./*.zip.sha256)
(cd "$out/rebuild" && sha256sum -c checksums/SHA256SUMS)
bash packaging/tests/smoke-roles.sh
