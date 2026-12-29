#!/bin/sh
# SPDX-License-Identifier: MIT
# Run from a private host session, independently of the init script.
set -eu
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test -s /proc/device-tree/serial-number
test -s /sys/block/mmcblk0/device/cid
test "$(wc -c </proc/sys/kernel/random/boot_id)" -eq 37
test ! -e /etc/init.d/S99rockintosh-once
test ! -L /etc/init.d/S99rockintosh-once
test -s /etc/init.d/rcS
test -s /etc/init.d/rcK
test -z "$(find /etc/init.d ! -type f ! -type d)"
test "$(cat /sys/class/block/mmcblk0p8/dev)" = 179:8
awk '$5=="/userdata" && $3=="179:8" && $4=="/" &&
     $8=="ext4" && $9=="/dev/mmcblk0p8" {n++} END{exit n!=1}' /proc/self/mountinfo
board=$(cat /proc/device-tree/serial-number /sys/block/mmcblk0/device/cid | sha256sum | cut -c1-64)
init=$(find /etc/init.d -type f | sort | xargs sha256sum | sha256sum | cut -c1-64)
boot=$(sha256sum /proc/sys/kernel/random/boot_id | cut -c1-64)
for value in "$board" "$init" "$boot"; do echo "$value" | grep -Eq '^[a-f0-9]{64}$'; done
case "$1" in
    before)
        # Keep this output private. It contains stable machine fingerprints.
        printf '%s\n' "$board" "$init" "$boot"
        ;;
    after|control)
        read -r old_board
        read -r old_init
        read -r old_boot
        echo "$old_boot" | grep -Eq '^[a-f0-9]{64}$'
        test "$board" = "$old_board"
        test "$init" = "$old_init"
        test "$boot" != "$old_boot"
        test -z "$(pidof input-qemu || :)"
        test -S /var/run/wayland-0
        if [ "$1" = control ]; then
            for d in /tmp/.a1-result.* /tmp/a1-session.* /userdata/.a1-local.*; do
                test ! -e "$d"
                test ! -L "$d"
            done
            test "$(cat /sys/class/drm/card*-DSI-1/enabled)" = enabled
            now=$(cut -d. -f1 /proc/uptime)
            test "$now" -ge 30
            echo "same_board=1 distinct_boot=1 init_restored=1 idle=1 weston=1 dsi=1 clean=1 uptime=$now"
            exit 0
        fi
        tag=$2
        test "${#tag}" = 6
        echo "$tag" | grep -Eq '^[A-Za-z0-9]{6}$'
        test ! -e "/userdata/.a1-local.$tag"
        test ! -L "/userdata/.a1-local.$tag"
        test "$(cat "/tmp/.a1-result.$tag/rc")" = 0
        test ! -s "/tmp/.a1-result.$tag/err"
        echo 'same_board=1 distinct_boot=1 init_restored=1 stage_absent=1 idle=1'
        ;;
    *) exit 2 ;;
esac
