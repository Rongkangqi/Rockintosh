#!/bin/sh
# SPDX-License-Identifier: MIT
# Template for the stock A1 rcS/rcK. The shutdown pass must never consume it.
[ "${1-}" = start ] || exit 0
[ "$0" = /etc/init.d/S99rockintosh-once ] || exit 2
PATH=/usr/bin:/bin:/usr/sbin:/sbin
export PATH
umask 077
ulimit -c 0
# Disarm synchronously, even if /userdata or Weston is unavailable.
rm "$0" && [ ! -e "$0" ] || exit 1
sync
echo A1-ONCE-DISARMED
stage='@STAGE@'
previous='@PREVIOUS@'
manifest='@MANIFEST@'
base='@BASE@'
run_pair() {
    test "$(wc -c </proc/sys/kernel/random/boot_id)" -eq 37
    test "$(sha256sum /proc/sys/kernel/random/boot_id | cut -d' ' -f1)" != "$previous"
    test "$entry" -lt 120
    echo "init=removed boot=changed entry=$entry"
    test "$(uname -rm)" = '6.1.75 aarch64'
    test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
    test "$(cat /sys/block/mmcblk0/device/type)" = MMC
    test "$(cat /sys/class/block/mmcblk0p8/partition)" = 8
    test "$(cat /sys/class/block/mmcblk0p8/dev)" = 179:8
    test "$(cat anchor)" = "$base 0 1 DSI-1"
    for f in local.sha $names; do
        test "$(stat -c %u:%h:%F "$f")" = '0:1:regular file'
    done
    test "$(sha256sum local.sha | cut -d' ' -f1)" = "$manifest"
    sha256sum -c local.sha >/dev/null
    deadline=$((entry+75))
    until test -S /var/run/wayland-0 && test -c /dev/mali0 &&
          test "$(cat /sys/class/drm/card*-DSI-1/status)" = connected &&
          test "$(cat /sys/class/drm/card*-DSI-1/enabled)" = enabled; do
        test "$(cut -d. -f1 /proc/uptime)" -lt "$deadline"
        sleep 1
    done
    ./offline.elf check
    ./local.elf check
    ./gpu.elf check
    for mode in scripted plain; do
        echo "launch=$mode"
        timeout -k 8 195 ./offline.elf "$mode" </dev/null
    done
    sha256sum -c local.sha >/dev/null
    echo integrity=verified
}
worker() {
    set -eu
    entry=$(cut -d. -f1 /proc/uptime)
    echo "$stage" | grep -Eq '^/userdata/\.a1-local\.[a-zA-Z0-9]{6}$'
    test "$(stat -f -c %T /tmp)" = tmpfs
    out=/tmp/.a1-result.${stage##*.}
    mkdir -m 700 "$out"
    exec >"$out/log" 2>"$out/err"
    test "$(stat -c %u:%a:%F /userdata)" = 0:755:directory
    awk '$5=="/userdata" {n++; if ($3=="179:8" && $4=="/" && $6~/^rw,/ &&
        $7=="-" && $8=="ext4" && $9=="/dev/mmcblk0p8") ok++}
        END {exit !(ok==1 && n==1)}' /proc/self/mountinfo
    test "$(readlink -f "$stage")" = "$stage"
    test "$(stat -c %u:%a:%F "$stage")" = 0:700:directory
    cd "$stage"
    names='input-qemu msi.adt msi.args msi.bin KernelCache.raw libfdt.so.1
        libnettle.so.8 local.elf offline.elf local-session.sh hid.so gpu.elf
        wide-msi.args gpu.sha root.img anchor'
    finish() {
        rc=$?
        trap - EXIT HUP INT TERM
        # Only remove the named inputs in our private working directory.
        rm -f local.sha $names
        cd /
        rmdir "$stage"
        sync
        echo cleanup=verified
        echo "exit=$rc end=$(cut -d. -f1 /proc/uptime)"
        printf '%s\n' "$rc" >"$out/rc"
        if [ "$rc" = 0 ]; then echo A1-ONCE-PASS >/dev/console
        else echo A1-ONCE-FAIL >/dev/console; fi
    }
    trap finish EXIT
    trap 'exit 130' HUP INT TERM
    run_pair
}
# Never hold up the rest of rcS while the early-boot session runs.
worker </dev/null >/dev/null 2>&1 &
exit 0
