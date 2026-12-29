#!/bin/sh
# SPDX-License-Identifier: MIT
# Optional instrumented QEMU build. Keep input-qemu and the original sources.
set -eu
umask 077
test "$#" = 1
cd "$1"
src=qemu-11.1.4/accel/tcg/plugin-gen.c
test ! -L "$src" && test -f "$src" || exit 2
test ! -e index-qemu && test ! -L index-qemu || exit 2
test ! -e index.sha && test ! -L index.sha || exit 2
echo "f3c7a5e0f64ead3308d7fbb749e8642dbf1538d49365e4d839b06e5e30de4b53  $src" | sha256sum -c -
echo '32094b40d9559af33f78990099960d3958917a3e6f84895cc89f1d01ec5458e0  input-qemu' | sha256sum -c -
. ./env.sh
export PYTHONHASHSEED=0
save=$(mktemp ./.core-index.XXXXXX)
cp -p "$src" "$save"
restore() {
    if ! cmp -s "$save" "$src"; then
        cp -p "$save" "$src"
        touch "$src"
    fi
    cmp "$save" "$src"
    rm "$save"
}
trap restore EXIT
trap 'exit 130' HUP INT TERM
# Use the existing dynamic CPU index load for system emulation, even with
# round-robin TCG. A translated block can be shared by more than one vCPU.
python3 -B - "$src" <<'PY'
from pathlib import Path
import sys
src = Path(sys.argv[1])
s = src.read_bytes()
start = s.index(b'    /*', s.index(b'static TCGv_i32 gen_cpu_index(void)'))
end = s.index(b'    TCGv_i32 cpu_index =', start)
if s[start:end].count(b'current_cpu->cpu_index') != 1:
    raise ValueError('unexpected compiler source')
src.write_bytes(s[:start] + b'#ifdef CONFIG_USER_ONLY\n' +
                s[start:end] + b'#endif\n' + s[end:])
PY
ninja -C build-a1 -j6 qemu-system-aarch64
"$cross"strip --strip-unneeded -o index-qemu build-a1/qemu-system-aarch64
sha256sum index-qemu > index.sha
cat index.sha
