#!/bin/sh
# SPDX-License-Identifier: MIT
# One private, immutable set of guest files. At most two interactive boots.
set -eu
umask 077
ulimit -c 0
stage=$(pwd -P)
hook=/etc/init.d/S99rockintosh-cycle
echo "$stage" | grep -Eq '^/userdata/\.a1-local\.[a-zA-Z0-9]{6}$'
test "$(id -u)" = 0
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test "$(stat -c %u:%a:%F .)" = 0:700:directory
test "$(cat /proc/1/comm)" = init
test "$(cat /sys/block/mmcblk0/device/type)" = MMC
test "$(cat /sys/class/block/mmcblk0p8/dev)" = 179:8
test "$(stat -c %u:%a:%F /etc/init.d)" = 0:755:directory
test "$(readlink -f /etc/init.d)" = /etc/init.d
test ! -e /etc/init.d/S99rockintosh-once
test ! -L /etc/init.d/S99rockintosh-once
awk '$5=="/userdata" {n++; if ($3=="179:8" && $4=="/" && $6~/^rw,/ &&
    $7=="-" && $8=="ext4" && $9=="/dev/mmcblk0p8") ok++}
    END {exit !(ok==1 && n==1)}' /proc/self/mountinfo
up() { cut -d. -f1 /proc/uptime; }
hash() { sha256sum "$1" | cut -d' ' -f1; }
test "$(stat -c %u:%a:%F usb-run)" = 0:700:directory
test "$(hash usb-run/SHA256SUMS)" = 0681cfecb76a9c236b256b97c98fc82a4905e58b2bea44e61f88c9c36affcaf8
libs=$(awk '{print "usb-run/"$2}' usb-run/SHA256SUMS)
runtime='local-session.sh monterey.sha monterey-view.elf ctx.bin context-qemu paired.so
    KernelCache.raw restore.img large.adt large.args recovery.tc'
names="cycle-init.sh cycle-control.sh m12menu.elf offline.elf port $runtime usb-run/SHA256SUMS $libs"
for f in $names local.sha anchor; do
    test "$(stat -c %u:%h:%F "$f")" = '0:1:regular file'
    case "$(stat -c %a "$f")" in 400|500) ;; *) exit 3 ;; esac
done
test "$(cat port)" = A1-COM8-LIVE
test "$(find . -mindepth 1 ! -type f |sort)" = './usb-run'
test "$(find . -type f |sort)" = "$(printf './%s\n' $names local.sha anchor |sort)"
manifest=$(hash local.sha)
test -s /proc/device-tree/serial-number
test -s /sys/block/mmcblk0/device/cid
board=$(cat /sys/block/mmcblk0/device/cid /proc/device-tree/serial-number|sha256sum|cut -d' ' -f1)
previous=$(hash /proc/sys/kernel/random/boot_id)
for v in "$manifest" "$board" "$previous"; do echo "$v" | grep -Eq '^[0-9a-f]{64}$'; done
check_files() {
    test "$(hash local.sha)" = "$manifest"
    test "$(awk '{print $2}' local.sha|sort)" = "$(printf '%s\n' $names|sort)"
    sha256sum -c local.sha >/dev/null
}
idle() {
    if pidof input-qemu index-qemu cycle.elf select-panel.elf m12menu.elf context-qemu monterey-view.elf >/dev/null; then exit 3; fi
}
release() {
    idle
    test ! -e "$hook"
    test ! -L "$hook"
    rm $names local.sha anchor
    rmdir usb-run
    cd /
    rmdir "$stage"
    sync
    test ! -e "$stage"
    echo stage=removed
}
set_anchor() {
    chmod 600 anchor
    echo "$1 0 6 DSI-1" >anchor
    chmod 400 anchor
}
schedule() {
    test ! -e "$hook"
    test ! -L "$hook"
    idle
    test "$1" = 1 || test "$1" = 2 || exit 1
    test "$2" -gt 1577836800
    test "$2" -lt 4102444800
    test "$(hash /etc/init.d/rcS)" = dc1615df9f2012b20b81ffad8e07e16293039ba7fd897854ca3646d6cfea0c0f
    test "$(hash /etc/init.d/rcK)" = 29f26aa195e47ceaf9b505961f47227675127ce9837ff1b0139a5b49ba43e266
    set_anchor "$2"
    pending=$(mktemp /etc/init.d/.a1-cycle.XXXXXX)
    trap 'rm -f "$pending"' EXIT
    sed -e "s|@STAGE@|$stage|g" -e "s/@MANIFEST@/$manifest/g" -e "s/@BOARD@/$board/g" \
        -e "s/@LAST@/$previous/g" -e "s/@BASE@/$2/g" -e "s/@SLOT@/$1/g" \
        -e "s/@ROUTE@/$route/g" cycle-init.sh >"$pending"
    sh -n "$pending"
    test "$(head -n 1 "$pending")" = '#!/bin/sh'
    chmod 700 "$pending"
    sync
    ln -T "$pending" "$hook"
    rm -f "$pending" || :
    trap - EXIT
    sync || :
}
case "$1" in
    cancel)
        test "$#" = 1
        idle
        test "$(stat -c %u:%a:%h "$hook")" = 0:700:1
        grep -Fqx "stage='$stage'" "$hook"
        grep -Fqx "manifest='$manifest'" "$hook"
        grep -Fqx "board='$board'" "$hook"
        rm "$hook"
        sync
        check_files
        release
        exit 0 ;;
    check)
        test "$#" = 1
        idle
        check_files
        exit 0 ;;
    discard)
        test "$#" = 1
        check_files
        release
        exit 0 ;;
    install|start)
        case "$2" in restore|selftest|fallback) route=$2 ;; *) exit 2 ;; esac
        base=$3
        echo "$base" | grep -Eq '^[1-9][0-9]{9}$'
        check_files ;;
    *) exit 2 ;;
esac
if [ "$1" = install ]; then
    test "$#" = 4
    test "$4" -ge 0
    test "$(up)" -ge "$4"
    schedule 1 "$((base+$(up)-$4))"
    echo "armed=$stage" || :
    exit 0
fi
test "$#" = 6
slot=$4
out=$5
test "$6" = "$manifest"
case "$slot" in 1|2) ;; *) exit 1 ;; esac
test "$out" = "/tmp/.a1-cycle.${stage##*.}"
test "$(stat -c %u:%a:%F "$out")" = 0:700:directory
test "$(cat anchor)" = "$base 0 6 DSI-1"
idle
deadline=$(($(up)+75))
until test -S /var/run/wayland-0 && test -c /dev/mali0 &&
      test "$(cat /sys/class/drm/card0-DSI-1/status)" = connected &&
      test "$(cat /sys/class/drm/card0-DSI-1/enabled)" = enabled; do
    test "$(up)" -lt "$deadline"
    sleep 1
done
test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -gt 6291456
export HOME="$out" TMPDIR="$out" XDG_CACHE_HOME="$out/cache"
export XDG_RUNTIME_DIR=/var/run WAYLAND_DISPLAY=wayland-0
./offline.elf check
test "$(df -k "$out" | awk 'END {print $4}')" -gt 3300000
echo "menu_at=$(up)"
rc=0
(cd "$out" && exec timeout -k 3 75 "$stage"/m12menu.elf "$route") || rc=$?
case "$rc" in
    12) release; exit 0 ;;
    10) session=panel-local ;;
    11) session=panel-usb ;;
    *) exit 4 ;;
esac
./m12menu.elf prepare >"$out/progress" &
spin=$!
stop_display() {
    kill -TERM "$spin" 2>/dev/null || :
    wait "$spin" || :
}
trap stop_display EXIT
trap 'exit 130' HUP INT TERM
deadline=$(($(up)+10))
until grep -qs '^displayed=DSI-1 .* matched=1$' "$out/progress"; do
    kill -0 "$spin"
    test "$(up)" -lt "$deadline"
    sleep 1
done
check_files
mkdir "$out/m12" "$out/usb-run"
cp -p $runtime "$out/m12/"
cp -p port offline.elf "$out/"
cp -p usb-run/SHA256SUMS $libs "$out/usb-run/"
utc=$(date -u -d "@$((base+$(up)))" +%Y-%m-%dT%H:%M:%S)
echo "launch=$session at=$(up)"
rc=0
(cd "$out/m12" && exec timeout -k 8 245 sh local-session.sh "$session" "$utc") \
    </dev/null >"$out/session" || rc=$?
kill -TERM "$spin"
wait "$spin"
trap - EXIT HUP INT TERM
cat "$out/progress"
if [ "$rc" != 0 ]; then timeout -k 2 18 ./m12menu.elf failed; exit "$rc"; fi
test ! -s "$out/err"
run=$(sed -n 1p "$out/session")
trial=$(sed -n 2p "$out/session")
echo "$run" | grep -Eq '^\./run\.[A-Za-z0-9]{6}$'
echo "$trial" | grep -Eq '^\./test\.[A-Za-z0-9]{6}$'
test ! -s "$out/m12/$run/err"
d="$out/m12/$trial"
test ! -e "$d/ram"
test ! -s "$d/view-err"
test "$(cat "$d/rc")" = 124
test "$(sed -n 3p "$out/session")" = status=124
for token in 'Darwin Kernel Version 21.6.0' 'BSD root: md0,' 'hfs: mounted StarSecurityRome21G115' \
             'com.apple.xpc.launchd|' 'Successfully spawned restored_external'; do
    grep -Fq "$token" "$d/serial"
done
if grep -Fq 'panic(cpu' "$d/serial"; then exit 5; fi
awk '
    /^boot / && $2>0 && $4>0 && $6>0 && $6==$8 && $10>0 && $12>0 {kernel++}
    /^rd 0 bytes 0 wr 0$/ {disk++}
    /^first-user$/ {first++}
    END {exit !(kernel==1 && disk==1 && first==1)}
' "$d/counts"
awk '
    /^output=DSI-1 .* guest=480x800 .* mode=view / {ds++}
    /^displayed=DSI-1 .* matched=1$/ {feedback++}
    /^submitted=/ && $4=="discarded=0" && $1~/^submitted=[1-9]/ &&
        substr($1,11)==substr($2,11) && substr($2,11)==substr($3,9) {screen++}
    END {exit !(ds==1 && feedback==1 && screen==1)}
' "$d/view"
echo "recovery=1 at=$(up)"
grep -E '^slots |^boot |^rd ' "$d/counts"
cat "$d/view"
check_files
echo integrity=verified
timeout -k 2 18 ./m12menu.elf passed
test ! -s "$out/err"
if [ "$slot" = 1 ]; then
    route=selftest
    schedule 2 "$((base+$(up)))"
    echo stage=retained next=2
else
    release
fi
