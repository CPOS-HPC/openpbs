#!/usr/bin/env bash
# Isolated parser checks. Run from the repository root.
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/source" "$work/build"
git archive HEAD | tar -x -C "$work/source"
cd "$work/source"
./autogen.sh
src=$PWD
cd "$work/build"
cc=${CC:-gcc}
flags=(-O1 -g -fno-omit-frame-pointer -ffunction-sections -fdata-sections)
if [[ ${SANITIZE:-1} == 1 ]]; then
    flags+=(-fsanitize=address,undefined -fno-sanitize-recover=all)
fi
"$cc" --version
echo "${flags[@]}"
CC="$cc" "$src/configure" --disable-shared
make -C src/include
for lib in Libpbs Liblog Libutil; do
    make -j2 -C src/lib/"$lib" CFLAGS="${flags[*]}"
done
"$cc" "${flags[@]}" -I"$src/src/include" -Isrc/include \
    "$src/packaging/tests/parsers/selftest.c" "$src"/src/server/{dis_read,process_request}.c \
    -Wl,--wrap=malloc -Wl,--gc-sections -Wl,--start-group src/lib/{Libpbs/.libs/libpbs,Libutil/libutil,Liblog/liblog}.a \
    -Wl,--end-group -lcrypto -lpthread -lz -lm -o selftest
timeout 30 ./selftest
