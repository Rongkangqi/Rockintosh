#!/bin/sh
# SPDX-License-Identifier: MIT
# Read-only checks. Keep "before", "armed" and "id" output off the public log.
set -eu
export LC_ALL=C
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test -s /proc/device-tree/serial-number
test -s /sys/block/mmcblk0/device/cid
test "$(wc -c </proc/sys/kernel/random/boot_id)" -eq 37
test "$(cat /sys/class/block/mmcblk0p8/dev)" = 179:8
awk '$5=="/userdata" {n++; if ($3=="179:8" && $4=="/" &&
    $7=="-" && $8=="ext4" && $9=="/dev/mmcblk0p8") ok++}
    END {exit !(ok==1 && n==1)}' /proc/self/mountinfo
hook=/etc/init.d/S99rockintosh-cycle
missing() { if [ -e "$1" ] || [ -L "$1" ]; then exit 1; fi; }
missing /etc/init.d/S99rockintosh-once
test -z "$(find /etc/init.d/ ! -type f ! -type d)"
board=$(cat /sys/block/mmcblk0/device/cid /proc/device-tree/serial-number|sha256sum|cut -d' ' -f1)
init=$(find /etc/init.d/ -type f ! -name S99rockintosh-cycle -exec sha256sum {} \;|sort|sha256sum|cut -d' ' -f1)
boot=$(sha256sum /proc/sys/kernel/random/boot_id|cut -d' ' -f1)
for x in "$board" "$init" "$boot"; do echo "$x" | grep -Eq '^[a-f0-9]{64}$'; done
case "$1" in
    before) missing "$hook"; printf '%s\n' "$board" "$init" "$boot"; exit 0 ;;
    id) echo "$boot"; exit 0 ;;
    armed|1|2|3) ;;
    *) exit 2 ;;
esac
echo "$2" | grep -Eq '^[A-Za-z0-9]{6}$'
stage="/userdata/.a1-local.$2"
out="/tmp/.a1-cycle.$2"
expected_hook() {
    test "$(stat -c %u:%a:%h "$hook")" = 0:700:1
    grep -Fqx "slot='$1'" "$hook"
    grep -Fqx "stage='$stage'" "$hook"
    grep -Fqx "board='$board'" "$hook"
    grep -Fqx "previous='$boot'" "$hook"
    test "$(readlink -f "$stage")" = "$stage"
    test "$(stat -c %u:%a:%F "$stage")" = 0:700:directory
    grep -Fqx "manifest='$(sha256sum "$stage/local.sha"|cut -d' ' -f1)'" "$hook"
    (cd "$stage" && sha256sum -c local.sha >/dev/null)
    read -r base rest <"$stage/anchor"
    echo "$base" | grep -Eq '^[1-9][0-9]{9}$'
    test "$rest" = '0 6 DSI-1'
    grep -Fqx "base='$base'" "$hook"
}
if [ "$1" = armed ]; then expected_hook 1; echo "$base"; exit 0; fi
# Input consists of the original three lines, the first clock floor,
# then the boot IDs from all earlier observed cycles.
read -r old_board
read -r old_init
read -r old_boot
read -r floor
test "$old_board" = "$board"
test "$old_init" = "$init"
echo "$floor" | grep -Eq '^[1-9][0-9]{9}$'
i=1
seen="$boot"
while :; do
    echo "$old_boot" | grep -Eq '^[a-f0-9]{64}$'
    case " $seen " in *" $old_boot "*) exit 1 ;; esac
    seen="$seen $old_boot"
    if [ "$i" = "$1" ]; then break; fi
    i=$((i+1))
    read -r old_boot
done
test -S /var/run/wayland-0
test "$(cat /sys/class/drm/card0-DSI-1/enabled)" = enabled
test "$(cat /proc/sys/kernel/tainted)" = 0
if pidof input-qemu index-qemu cycle.elf select-panel.elf >/dev/null; then exit 1; fi
if [ "$1" = 3 ]; then
    missing "$out"
    test "$(cut -d. -f1 /proc/uptime)" -gt 30
else
    test "$(stat -c %u:%a:%F "$out")" = 0:700:directory
    test "$(cat "$out/rc")" = 0
    test ! -s "$out/err"
    test -s "$out/launcher.png"
    test -s "$out/session"
fi
if [ "$1" = 1 ]; then
    expected_hook 2
    test "$base" -gt "$floor"
    echo "step=$((base-floor))"
    next=2
else
    missing "$hook"
    missing "$stage"
    next=0
fi
echo "same_board=1 distinct=1 base_init=1 idle=1 dsi=1 next=$next"
