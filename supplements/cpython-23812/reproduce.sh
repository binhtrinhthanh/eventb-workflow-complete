#!/usr/bin/env bash
set -euo pipefail
if [[ "$#" -ne 2 ]]; then
    echo "Usage: bash reproduce.sh /path/to/workflow-repo /path/to/work-directory" >&2
    exit 2
fi
repository=$(realpath "$1")
work=$(realpath -m "$2")
scripts=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$work"
before=40c0ce472e560ba9514300e800e4be020931a45f
after=22506d24ee1a82fc9e5d268645113d1256114072
compiler_flags='-O0 -Wno-error=incompatible-pointer-types -Wno-error=implicit-function-declaration -Wno-error=int-conversion'
for revision in "$before" "$after"; do
    tree="$work/cpython-$revision"
    if [[ ! -x "$tree/python" ]]; then
        archive="$work/$revision.tar.gz"
        curl -fsSL --retry 2 "https://codeload.github.com/python/cpython/tar.gz/$revision" -o "$archive"
        tar -xzf "$archive" -C "$work"
        (
            cd "$tree"
            sed -i 's/\bsinpi\b/cpython35_internal_sinpi/g' Modules/mathmodule.c
            ./configure --without-ensurepip > "$work/configure-$revision.log" 2>&1
            make -j4 CFLAGS="$compiler_flags" > "$work/build-$revision.log" 2>&1
        )
    fi
done
python3 "$scripts/compare.py" "$repository" \
    "$work/cpython-$before/python" "$work/cpython-$after/python" \
    --output "$work/results"
