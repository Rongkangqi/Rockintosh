#!/bin/sh
# SPDX-License-Identifier: MIT
# Stage one private test set. Only explicit once or cycle modes add init hooks.
set -eu
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$#" = 2
gpu=0
keys=0
outname=DSI-1
case "$1" in
    repeat) runs='scripted plain' ;;
    focus) runs=focus ;;
    gpu) runs='scripted plain'; gpu=1 ;;
    usb-panel) runs='scripted plain'; gpu=2 ;;
    usb-panel-focus) runs=focus; gpu=2 ;;
    key-test) runs='scripted plain'; gpu=2; keys=1 ;;
    key-focus) runs=focus; gpu=2; keys=1 ;;
    quad) runs='scripted plain'; gpu=3 ;;
    quad-focus) runs=focus; gpu=3 ;;
    large) runs='scripted plain'; gpu=4 ;;
    large-focus) runs=focus; gpu=4 ;;
    raster) runs='scripted plain'; gpu=5 ;;
    raster-focus) runs=focus; gpu=5 ;;
    select) runs='scripted plain'; gpu=6 ;;
    cycle-test|cycle-menu) runs='scripted plain'; gpu=6 ;;
    select-focus) runs=focus; gpu=6 ;;
    once) runs='scripted plain'; gpu=1 ;;
    gpu-focus) runs=focus; gpu=1 ;;
    gpu-hdmi) runs=focus; gpu=1; outname=HDMI-A-1 ;;
    *) exit 2 ;;
esac
echo "$2" | grep -Eq '^20[0-9]{2}-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]$'
base=$(date -u -d "$2Z" +%s)
start=$(cut -d. -f1 /proc/uptime)
test "$(id -u)" = 0
test ! -e /etc/init.d/S99rockintosh-cycle && test ! -L /etc/init.d/S99rockintosh-cycle || exit 2
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test "$(stat -f -c %T .)" = tmpfs
test "$(stat -c %u:%a:%F .)" = 0:700:directory
test "$(stat -c %u:%a:%F /userdata)" = 0:755:directory
test "$(cat /sys/block/mmcblk0/device/type)" = MMC
test "$(cat /sys/class/block/mmcblk0p8/dev)" = '179:8'
test "$(cat /sys/class/block/mmcblk0p8/partition)" = 8
awk '$5=="/userdata" {n++; if ($3=="179:8" && $4=="/" && $6~/^rw,/ &&
    $7=="-" && $8=="ext4" && $9=="/dev/mmcblk0p8") ok++}
    END {exit !(ok==1 && n==1)}' /proc/self/mountinfo
test "$(df -k /userdata | awk 'END{print $4}')" -gt 2097152
test "$(stat -f -c %T /tmp)" = tmpfs
test "$(df -k /tmp | awk 'END{print $4}')" -gt 2097152
test -S /var/run/wayland-0
test "$(cat /sys/class/drm/card*-"$outname"/status)" = connected || {
    echo "unavailable=$outname" >&2; exit 3
}
test "$(cat /sys/class/drm/card*-"$outname"/enabled)" = enabled
files='volume/input-qemu volume/msi.adt volume/msi.args volume/msi.bin guest/KernelCache.raw
usb-run/libfdt.so.1 usb-run/libnettle.so.8 local.elf offline.elf local-session.sh'
if [ "$runs" != focus ] && [ "$gpu" != 3 ]; then files="$files touch/hid.so"; fi
if [ "$gpu" = 1 ]; then
    test -c /dev/mali0
    files="$files gpu.elf volume/wide-msi.args gpu.sha"
elif [ "$gpu" = 2 ]; then
    test -c /dev/mali0
    if [ "$keys" = 1 ]; then
        files="$files key-panel.elf panel-test.args usb-wide.args key-panel.sha"
    else
        files="$files usb-panel.elf panel-test.args usb-wide.args usb-panel.sha"
    fi
elif [ "$gpu" -ge 3 ]; then
    if [ "$gpu" = 5 ]; then
        test -c /dev/rga && test -c /dev/dma_heap/system || exit 3
        test "$(sha256sum /usr/lib/librga.so.2 | cut -d' ' -f1)" = 8b8e08c123accbeaf0039d716e903e4cd70398a309d1263261fa19d4a2b7ff7f
    else
        test -c /dev/mali0
    fi
    test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -gt 6291456
    if pidof input-qemu index-qemu >/dev/null; then exit 3; fi
    if [ "$gpu" = 3 ]; then
        files="$files quad-panel.elf index-qemu smp/smp4.bin quad.adt quad.args quad-wide.args quad.sha"
        if [ "$runs" != focus ]; then files="$files quad-hid.so core-watch.so"; fi
    elif [ "$gpu" = 5 ]; then
        files="$files raster-panel.elf high.adt large.args large-wide.args raster.sha"
    elif [ "$gpu" = 6 ]; then
        files="$files select-panel.elf select.bin select/match.adt select/panel.args select/wide.args select-panel.sha"
    else
        files="$files quad-panel.elf high.adt large.args large-wide.args large.sha"
    fi
fi
case "$1" in
    cycle-*)
        test ! -e /etc/init.d/S99rockintosh-once && test ! -L /etc/init.d/S99rockintosh-once || exit 2
        sha256sum -c cycle.sha >/dev/null
        files="$files cycle-init.sh cycle-control.sh cycle.elf cycle.sha" ;;
esac
for f in $files volume/front-512 recovery/restore.img volume/back-512 local.sha; do
    test -f "$f" && test ! -L "$f" || exit 2
    test "$(readlink -f "$f")" = "$PWD/$f"
done
scratch=$(mktemp -d /userdata/.a1-local.XXXXXX)
cleanup() {
    for f in $files; do rm -f "$scratch/${f##*/}"; done
    if [ "$keys" = 1 ]; then rm -f "$scratch/usb-panel.elf"; fi
    rm -f "$scratch/root.img" "$scratch/anchor" "$scratch/local.sha"
    rmdir "$scratch"
    test ! -e "$scratch"
    echo cleanup=verified
}
trap cleanup EXIT
trap 'exit 130' HUP INT TERM
test "$(readlink -f "$scratch")" = "$scratch"
test "$(stat -c %u:%a:%F "$scratch")" = 0:700:directory
for f in $files; do
    if [ "$f" = key-panel.elf ]; then cp "$f" "$scratch/usb-panel.elf"
    else cp "$f" "$scratch/"; fi
done
cp local.sha "$scratch/"
if [ "$runs" = focus ] || [ "$gpu" = 3 ]; then
    grep -v '  hid.so$' local.sha >"$scratch/local.sha"
fi
if [ "$gpu" = 3 ]; then
    if [ "$runs" = focus ]; then
        grep -Ev '  (quad-hid|core-watch)\.so$' "$scratch/quad.sha" >>"$scratch/local.sha"
    else cat "$scratch/quad.sha" >>"$scratch/local.sha"; fi
fi
if [ "$gpu" = 4 ]; then cat "$scratch/large.sha" >>"$scratch/local.sha"; fi
if [ "$gpu" = 5 ]; then cat "$scratch/raster.sha" >>"$scratch/local.sha"; fi
if [ "$gpu" = 6 ]; then cat "$scratch/select-panel.sha" >>"$scratch/local.sha"; fi
case "$1" in cycle-*) cat "$scratch/cycle.sha" >>"$scratch/local.sha" ;; esac
if [ "$gpu" = 1 ]; then cat "$scratch/gpu.sha" >>"$scratch/local.sha"; fi
if [ "$gpu" = 2 ]; then
    if [ "$keys" = 1 ]; then cat "$scratch/key-panel.sha" >>"$scratch/local.sha"
    else cat "$scratch/usb-panel.sha" >>"$scratch/local.sha"; fi
fi
cat volume/front-512 recovery/restore.img volume/back-512 >"$scratch/root.img"
echo "$base $start $gpu $outname" >"$scratch/anchor"
sync "$scratch/root.img"
(
    cd "$scratch"
    chmod 400 ./*
    sha256sum -c local.sha >/dev/null
    chmod 500 offline.elf local.elf input-qemu
    ./offline.elf check
    ./local.elf check
    if [ "$gpu" = 1 ]; then chmod 500 gpu.elf; ./gpu.elf check; fi
    if [ "$gpu" = 2 ]; then chmod 500 usb-panel.elf; ./usb-panel.elf check; fi
    if [ "$gpu" = 3 ]; then chmod 500 index-qemu; fi
    if [ "$gpu" = 6 ]; then chmod 500 select-panel.elf; ./select-panel.elf check
    elif [ "$gpu" = 5 ]; then chmod 500 raster-panel.elf; ./raster-panel.elf check
    elif [ "$gpu" -ge 3 ]; then chmod 500 quad-panel.elf; ./quad-panel.elf check; fi
)
case "$1" in
    cycle-*)
        trap '' HUP INT TERM
        (cd "$scratch" && chmod 500 cycle.elf &&
            sh cycle-control.sh install "$1" "$base" "$start")
        trap - EXIT
        exit 0 ;;
esac
if [ "$1" = once ]; then
    # Transfer cleanup ownership only once the init script has been installed.
    trap '' HUP INT TERM
    sh ./arm-restart.sh "$scratch" "$base" "$start"
    trap - EXIT
    exit 0
fi
out=$(mktemp -d ./local.XXXXXX)
echo "result=$out"
for mode in $runs; do
    echo "launch=$mode"
    rc=0
    (cd "$scratch" && exec ./offline.elf "$mode") </dev/null >"$out/$mode" 2>"$out/$mode.err" || rc=$?
    cat "$out/$mode"
    test "$rc" = 0 || exit "$rc"
done
(cd "$scratch" && sha256sum -c local.sha >/dev/null)
echo integrity=verified
