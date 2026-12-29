#!/bin/bash
# SPDX-License-Identifier: MIT
# QEMU virt only. No Apple image, NIC, host block device or user input.
set -euo pipefail
umask 077
ulimit -c 0
ulimit -f 4096
cd "$(dirname "$0")"
test "$#" = 0
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test "$(stat -c %u:%a:%F .)" = 0:700:directory
for d in . volume usb-run; do
    test ! -L "$d"
    test "$(stat -f -c %T "$d")" = tmpfs
done
for f in pages.sha pages.bin user-pages.bin volume/input-qemu; do
    test -f "$f" && test ! -L "$f" || exit 2
done
test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -gt 3145728
sha256sum -c pages.sha >/dev/null
out=$(mktemp -d ./pages.XXXXXX)
echo "result=$out"
unset A1_LAB_DEVICE
export HOME="$PWD/$out" TMPDIR="$PWD/$out"
(
    rc=0
    LD_LIBRARY_PATH=./usb-run timeout -k 2 40 ./volume/input-qemu \
        -machine virt,virtualization=on,gic-version=3,highmem=off \
        -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
        -m 1792M -smp 1 -accel tcg,thread=single -nodefaults -nographic \
        -no-reboot -nic none -monitor none -serial "file:$out/serial" \
        -device loader,file=pages.bin,addr=0x40200000,cpu-num=0,force-raw=on \
        -device loader,file=user-pages.bin,addr=0x41000000,force-raw=on \
        -d int </dev/null >/dev/null || rc=$?
    echo "$rc" >"$out/status"
) 2>&1 | LC_ALL=C awk '
/^Exception return from AArch64 EL2 to AArch64 EL1 PC / {boot++}
/^Exception return from AArch64 EL1 to AArch64 EL1 PC / {kernel++}
/^Exception return from AArch64 EL1 to AArch64 EL0 PC / {user++}
/^Taking exception / {svc=($0 ~ /\[SVC\]/); data=($0 ~ /\[Data Abort\]/); code=($0 ~ /\[Prefetch Abort\]/)}
/^\.\.\.from EL0 to EL1/ {back++; calls+=svc; reads+=data; jumps+=code}
END {printf "boot=%d kernel=%d user=%d back=%d svc=%d data=%d code=%d\n",
     boot,kernel,user,back,calls,reads,jumps}' >"$out/counts"
cat "$out/serial" "$out/counts"
test "$(cat "$out/status")" = 0
grep -qx "PAGES done=16" "$out/serial"
sha256sum -c pages.sha >/dev/null
echo verified >"$out/integrity"
