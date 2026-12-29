#!/bin/bash
# SPDX-License-Identifier: MIT
# No HDMI frames or guest memory are read during the standalone test.
set -euo pipefail
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$#" = 0
test "$(id -u)" = 0
test "$(stat -c %u:%a:%F .)" = 0:700:directory
test "$(stat -f -c %T .)" = tmpfs
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test -c /dev/rga
test -c /dev/dma_heap/system
test -f rx-view.elf && test ! -L rx-view.elf || exit 2
test "$(sha256sum rx-view.elf | cut -d' ' -f1)" = 7332e9db152eae0639735cc8cf874bd6bf424db4dad7e01765a73a9b27acf106
test -f raster-test.elf && test ! -L raster-test.elf || exit 2
test "$(sha256sum raster-test.elf | cut -d' ' -f1)" = 3257c5a7db944f0789f88ef1867095768c405196ddb455bf40f679ccc932c7d6
test "$(sha256sum /usr/lib/librga.so.2 | cut -d' ' -f1)" = 8b8e08c123accbeaf0039d716e903e4cd70398a309d1263261fa19d4a2b7ff7f
test "$(cat /proc/sys/kernel/tainted)" = 0
for trial in 1 2; do
    echo "trial=$trial"
    timeout -k 2 15 strace -y -e trace=ioctl ./raster-test.elf 2>&1 | LC_ALL=C awk '
    /^ioctl\([0-9]+<\/dev\/rga>, / {
        if (/_IOC\(_IOC_NONE, 0x50, 0x17, 0\), / && / = 0$/) blits++
        else if (/_IOC\(_IOC_READ, 0x72, 0x[12], / && / = 1$/) query++
        else bad++
        next
    }
    /^ioctl\(/ {next}
    /^\+\+\+ exited with 0 \+\+\+$/ {finished++; next}
    /^input=[a-z0-9]+ size=[0-9]+x[0-9]+ stride=[0-9]+ output=480x[0-9]+ frames=8 pixels=[0-9]+ peak=[0-9]+ bad=0$/ {print; rows++; next}
    /^rga_api version 1\.10\.1_\[0\]$/ {api++; next}
    {bad++}
    END {
        if (rows!=4 || api!=1 || finished!=1 || blits!=32 || query!=2 || bad) exit 1
        print "rga_sync=" blits " query=" query " errors=0"
    }'
    test "$(cat /proc/sys/kernel/tainted)" = 0
done
export XDG_RUNTIME_DIR=/var/run WAYLAND_DISPLAY=wayland-0
test -S /var/run/wayland-0
test "$(cat /sys/class/drm/card0-DSI-1/enabled)" = enabled
./rx-view.elf check
rc=0
timeout -k 1 5 ./rx-view.elf probe || rc=$?
echo "probe_exit=$rc"
test "$rc" = 3 || test "$rc" = 0
for mode in test720 test1080; do timeout -k 1 8 ./rx-view.elf "$mode"; done
test "$(cat /proc/sys/kernel/tainted)" = 0
echo 'tainted=0'
