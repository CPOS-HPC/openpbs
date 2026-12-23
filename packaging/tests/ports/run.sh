#!/usr/bin/env bash
set -eu
build=${1:?provide configured build directory}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
flags=(-O1 -g -ffunction-sections -fdata-sections -Wl,--gc-sections -I"$build/src/include" -Isrc/include -Isrc/server)
libs=(-Wl,--start-group "$build"/src/lib/{Libpbs/.libs/libpbs,Libutil/libutil,Liblog/liblog}.a -Wl,--end-group -lcrypto -lpthread -lz -lm -ldl)
gcc "${flags[@]}" packaging/tests/ports/delete.c src/server/array_func.c "${libs[@]}" -o "$tmp/delete"
timeout 10 "$tmp/delete"
gcc "${flags[@]}" packaging/tests/ports/dependency.c "${libs[@]}" -o "$tmp/dependency"
timeout 10 "$tmp/dependency"
gcc "${flags[@]}" -DPBS_MOM -Isrc/resmom packaging/tests/ports/walltime.c "${libs[@]}" -o "$tmp/walltime"
timeout 10 setsid --wait "$tmp/walltime"
g++ "${flags[@]}" -Isrc/scheduler packaging/tests/ports/allocations.cpp -o "$tmp/allocations"
timeout 10 "$tmp/allocations"
gcc "${flags[@]}" -DPBS_MOM -Isrc/resmom -Isrc/resmom/linux $(python3-config --includes) \
    packaging/tests/ports/safe-stop.c src/lib/Libifl/list_link.c -o "$tmp/safe-stop"
timeout 10 "$tmp/safe-stop"
