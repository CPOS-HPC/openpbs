#!/usr/bin/env bash
# Run only in a fresh checkout on a disposable x86_64 Docker runner.
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
export ENGINE=docker
export ROCKY_VERSION=${ROCKY_VERSION:-8.10}
case ${PROFILE:?select hardened or compat} in
    hardened) out=artifacts ;;
    compat) out=artifacts/compat ;;
    *) exit 2 ;;
esac
[[ ! -e artifacts && $(uname -m) == x86_64 ]]
[[ $(git rev-parse HEAD) == "${GITHUB_SHA:-$(git rev-parse HEAD)}" ]]
# The attach test resolves the checkout owner's UID and rejects PID 1.
BUILDER_UID=$(id -u)
export BUILDER_UID
make -C packaging builddeps
packaging/scripts/builddeps.sh test
builder() {
    docker run --rm --init --network=none --user "$BUILDER_UID:$(id -g)" \
        -v "$PWD:/src" -w /src -e HOME=/tmp -e PROFILE \
        "localhost/openpbs-builder:$ROCKY_VERSION" "$@"
}
[[ $(builder rpm --eval '%{?dist}') == ".el${ROCKY_VERSION%%.*}" ]]
# Keep sanitizer packages and flags out of both RPM build environments.
if [[ $ROCKY_VERSION == 8.10 && $PROFILE == hardened ]]; then
    docker build -t localhost/openpbs-parsers - <<'EOF'
FROM localhost/openpbs-builder:8.10
USER root
RUN dnf -y install clang compiler-rt
USER builder
EOF
    timeout 600 docker run --rm --init --network=none --user "$BUILDER_UID:$(id -g)" \
        -v "$PWD:/src:ro" -w /src -e HOME=/tmp -e CC=clang \
        localhost/openpbs-parsers bash packaging/tests/parsers/run.sh
fi
builder python3 -B packaging/tests/vendor-profile.py
builder env PYTHONPATH=test/fw python3 -B packaging/tests/gpu/test_policy.py
builder python3 -B packaging/tests/gpu/test_hook.py
builder python3 -B packaging/tests/vm/test_recovery.py
builder python3 -B -m unittest discover -s packaging/tests/vm/v2
builder env PYTHONPATH=test/fw python3 -B packaging/examples/accounting/test_attempts.py
builder make -C packaging check all JOBS=2
mkdir -p "$out/manifests"
for image in builder test; do
    docker image inspect --format '{{.Id}}' "localhost/openpbs-$image:$ROCKY_VERSION" >"$out/manifests/$image.image"
done
builder rpm -qa --qf '%{NEVRA}\n' | LC_ALL=C sort >"$out/manifests/builder-packages.txt"
# A new container receives the SRPM and runs the existing clean rebuild gate.
builder make -C packaging rebuild bundle JOBS=2
(cd "$out" && sha256sum -c checksums/SHA256SUMS && sha256sum -c ./*.zip.sha256)
(cd "$out/rebuild" && sha256sum -c checksums/SHA256SUMS)
bash packaging/tests/smoke-roles.sh
