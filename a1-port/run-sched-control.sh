#!/bin/bash
# SPDX-License-Identifier: MIT
# Independent tag and continuation test. No private kernel, map or real storage.
set -euo pipefail
umask 077
ulimit -c 0
ulimit -f 2048
cd "$(dirname "$0")"
test "$#" = 0
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test "$(stat -c %u:%a .)" = 0:700
for d in . volume usb-run; do
    test ! -L "$d"
    test "$(stat -f -c %T "$d")" = tmpfs
done
case ${A1_SCHED:-1} in
    1) name=sched ;;
    origin) name=origin ;;
    wait) name=wait ;;
    *) exit 2 ;;
esac
sed '/\.map$/d' "$name.sha" | sha256sum -c - >/dev/null
out=$(mktemp -d ./tag.XXXXXX)
echo "result=$out"
unset A1_LAB_DEVICE
export HOME="$PWD/$out" TMPDIR="$PWD/$out"
rc=0
LD_LIBRARY_PATH=./usb-run timeout -k 1 2 ./volume/input-qemu \
    -machine virt,virtualization=on,gic-version=3,highmem=off \
    -cpu max -m 128M -smp 1 -accel tcg,thread=single -nodefaults -nographic \
    -no-reboot -nic none -monitor none -serial none \
    -device "loader,file=$name-control.bin,addr=0x40200000,cpu-num=0,force-raw=on" \
    -plugin "./$name.so,mode=control" </dev/null 2>"$out/report" || rc=$?
test "$rc" = 124
grep '^A1SCHED ' "$out/report" >"$out/sched"
if [ "$name" = wait ]; then
    grep '^A1WAIT ' "$out/report" >"$out/wait"
    grep '^A1WAIT end ' "$out/wait"
fi
if [ "$name" != sched ]; then
    grep '^A1ORIGIN ' "$out/report" >"$out/origin"
    grep '^A1ORIGIN end ' "$out/origin"
fi
test "$(grep -Evc '^A1(SCHED|ORIGIN|WAIT) ' "$out/report")" = 1
grep -q 'terminating on signal 15' "$out/report"
grep '^A1SCHED end ' "$out/sched"
