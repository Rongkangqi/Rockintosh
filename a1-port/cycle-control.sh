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
names='input-qemu msi.adt msi.args msi.bin KernelCache.raw libfdt.so.1 libnettle.so.8
    local.elf offline.elf local-session.sh hid.so select-panel.elf select.bin match.adt
    panel.args wide.args root.img cycle.elf cycle-init.sh cycle-control.sh'
for f in $names local.sha select-panel.sha cycle.sha anchor; do
    test "$(stat -c %u:%h:%F "$f")" = '0:1:regular file'
done
test "$(stat -c %a root.img)" = 400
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
    if pidof input-qemu index-qemu cycle.elf select-panel.elf >/dev/null; then exit 3; fi
}
release() {
    idle
    test ! -e "$hook"
    test ! -L "$hook"
    rm $names local.sha select-panel.sha cycle.sha anchor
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
    install|start)
        case "$2" in cycle-test) route=selftest ;; cycle-menu) route=fallback ;;
            selftest|fallback) route=$2 ;; *) exit 2 ;; esac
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
case "$slot" in 1) session=scripted ;; 2) session=plain ;; *) exit 1 ;; esac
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
./select-panel.elf check
echo "menu_at=$(up)"
rc=0
(cd "$out" && exec timeout -k 3 75 "$stage"/cycle.elf "$route") || rc=$?
case "$rc" in
    12) release; exit 0 ;;
    10) session=focus; limit=645; result=ended ;;
    11) limit=245; result=passed ;;
    *) exit 4 ;;
esac
./cycle.elf prepare >"$out/progress" &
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
echo "launch=$session"
rc=0
timeout -k 8 "$limit" ./offline.elf "$session" </dev/null >"$out/session" || rc=$?
kill -TERM "$spin"
wait "$spin"
trap - EXIT HUP INT TERM
cat "$out/session" "$out/progress"
if [ "$rc" != 0 ]; then timeout -k 2 18 ./cycle.elf failed; exit "$rc"; fi
test ! -s "$out/err"
if [ "$session" != focus ]; then
    awk -v n="$slot" '
        /^submitted=/ && $4=="discarded=0" && $1~/^submitted=[1-9]/ &&
            substr($1,11)==substr($2,11) && substr($2,11)==substr($3,9) {screen++}
        /^verified_frames=/ && $4=="mismatches=0" {pixels++}
        /^key=2 pointer=3 driver=5 service=5 finished=1$/ {hid++}
        /^pages16k=262144$/ {pages++}
        /^boot=[1-9][0-9]* kernel=[1-9][0-9]* user=0 back=0 svc=0 plugin=1 reports=[1-9][0-9]*$/ {boot++}
        /^property=UUID/ && $2=="extra=" (n-1) {uuid++}
        /^darwin=27\.2\.0 / && $2=="root=disk" n "s1" && $3=="mounted=ramdisk" && $4=="panic=0" {root++}
        END{exit !(screen==1 && pixels==1 && hid==1 && pages==1 && boot==1 && uuid==1 && root==1)}
    ' "$out/session"
fi
check_files
echo integrity=verified
timeout -k 2 18 ./cycle.elf "$result"
test ! -s "$out/err"
if [ "$slot" = 1 ]; then
    schedule 2 "$((base+$(up)))"
    echo stage=retained next=2
else
    release
fi
