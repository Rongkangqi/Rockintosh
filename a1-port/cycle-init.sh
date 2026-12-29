#!/bin/sh
# SPDX-License-Identifier: MIT
# Stock A1 rcS. Disarm before any storage, integrity or display dependency.
[ "${1-}" = start ] || exit 0
[ "$0" = /etc/init.d/S99rockintosh-cycle ] || exit 2
PATH=/usr/bin:/bin:/usr/sbin:/sbin
export PATH
umask 077
ulimit -c 0
rm "$0" && test ! -e "$0" && test ! -L "$0" || exit 1
sync
stage='@STAGE@'
manifest='@MANIFEST@'
board='@BOARD@'
previous='@LAST@'
base='@BASE@'
slot='@SLOT@'
route='@ROUTE@'
echo "A1-CYCLE-DISARMED $slot"
worker() {
    set -eu
    entry=$(cut -d. -f1 /proc/uptime)
    echo "$stage" | grep -Eq '^/userdata/\.a1-local\.[a-zA-Z0-9]{6}$'
    test "$(stat -f -c %T /tmp)" = tmpfs
    out=/tmp/.a1-cycle.${stage##*.}
    mkdir -m 700 "$out"
    exec >"$out/log" 2>"$out/err"
    finish() {
        rc=$?
        trap - EXIT HUP INT TERM
        echo "exit=$rc end=$(cut -d. -f1 /proc/uptime)"
        printf '%s\n' "$rc" >"$out/rc"
        if [ "$rc" = 0 ]; then echo "A1-CYCLE-PASS $slot" >/dev/console
        else echo "A1-CYCLE-FAIL $slot" >/dev/console; fi
    }
    trap finish EXIT
    trap 'exit 130' HUP INT TERM
    test "$entry" -lt 120
    test "$(wc -c </proc/sys/kernel/random/boot_id)" = 37
    test "$(sha256sum /proc/sys/kernel/random/boot_id|cut -d' ' -f1)" != "$previous"
    test "$(cat /sys/block/mmcblk0/device/cid /proc/device-tree/serial-number|sha256sum|cut -d' ' -f1)" = "$board"
    test "$(stat -c %u:%a:%F /userdata)" = 0:755:directory
    awk '$5=="/userdata" {n++; if ($3=="179:8" && $4=="/" && $6~/^rw,/ &&
        $7=="-" && $8=="ext4" && $9=="/dev/mmcblk0p8") ok++}
        END {exit !(ok==1 && n==1)}' /proc/self/mountinfo
    test "$(readlink -f "$stage")" = "$stage"
    test "$(stat -c %u:%a:%F "$stage")" = 0:700:directory
    cd "$stage"
    test "$(stat -c %u:%h:%F local.sha)" = '0:1:regular file'
    test "$(sha256sum local.sha|cut -d' ' -f1)" = "$manifest"
    test "$(stat -c %u:%h:%F cycle-control.sh)" = '0:1:regular file'
    grep -Eq '^[0-9a-f]{64}  cycle-control.sh$' local.sha
    sha256sum -c local.sha >/dev/null
    echo "slot=$slot route=$route entry=$entry boot=changed board=same hook=removed"
    sh cycle-control.sh start "$route" "$base" "$slot" "$out" "$manifest"
}
worker </dev/null >/dev/null 2>&1 &
exit 0
