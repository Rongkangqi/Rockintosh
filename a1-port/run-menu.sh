#!/bin/sh
# SPDX-License-Identifier: MIT
# An explicit, single-use DSI menu. Nothing is installed in the startup path.
set -eu
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$#" = 2
large=0
byid=0
case "$1" in
    interactive) mode=choose ;;
    interactive-large) mode=choose; large=1 ;;
    demo-large) mode=demo; large=1 ;;
    interactive-select) mode=choose; large=1; byid=1 ;;
    demo-select) mode=demo; large=1; byid=1 ;;
    demo|tour) mode=$1 ;;
    *) exit 2 ;;
esac
echo "$2" | grep -Eq '^20[0-9]{2}-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]$'
base=$(date -u -d "$2Z" +%s)
start=$(cut -d. -f1 /proc/uptime)
test "$(id -u)" = 0
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test "$(stat -f -c %T .)" = tmpfs
test "$(stat -c %u:%a:%F .)" = 0:700:directory
test -S /var/run/wayland-0
test "$(cat /sys/class/drm/card*-DSI-1/enabled)" = enabled
test ! -e /etc/init.d/S99rockintosh-once
for f in menu.elf key-panel.elf menu.sha key-panel.sha local.sha local-session.sh run-local.sh run-menu.sh; do
    test -f "$f" && test ! -L "$f" || exit 2
done
sha256sum -c menu.sha >/dev/null
mkdir .menu-lock
spin=
finish() {
    if test -n "$spin"; then
        kill -TERM "$spin" 2>/dev/null || :
        wait "$spin" || :
    fi
    rmdir .menu-lock
}
trap finish EXIT
trap 'exit 130' HUP INT TERM
if pidof input-qemu index-qemu menu.elf >/dev/null; then exit 3; fi
if [ "$byid" = 1 ]; then
    for f in select.bin select-panel.elf select/match.adt select/panel.args select/wide.args select-panel.sha; do
        test -f "$f" && test ! -L "$f" || exit 2
    done
    test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -gt 6291456
elif [ "$large" = 1 ]; then
    for f in high.adt large.args large-wide.args quad-panel.elf large.sha; do
        test -f "$f" && test ! -L "$f" || exit 2
    done
    sha256sum -c large.sha >/dev/null
    test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -gt 6291456
fi
out=$(mktemp -d ./menu.XXXXXX)
echo "out=$out"
export XDG_RUNTIME_DIR=/var/run WAYLAND_DISPLAY=wayland-0
export HOME="$PWD/$out" TMPDIR="$PWD/$out" XDG_CACHE_HOME="$PWD/$out/cache"
choose=0
(cd "$out" && exec ../menu.elf "$mode") >"$out/ui" 2>"$out/ui.err" || choose=$?
case "$mode:$choose" in
    tour:12|choose:12) cat "$out/ui"; exit 0 ;;
    choose:10) run=key-focus; status=ended ;;
    choose:11|demo:11) run=key-test; status=passed ;;
    *) exit 4 ;;
esac
if [ "$large" = 1 ]; then
    if [ "$run" = key-test ]; then run=large; else run=large-focus; fi
    if [ "$byid" = 1 ]; then
        if [ "$run" = large ]; then run=select; else run=select-focus; fi
    fi
    echo "profile=$run" >>"$out/ui"
fi
(cd "$out" && exec ../menu.elf prepare) >>"$out/progress" 2>>"$out/ui.err" &
spin=$!
i=0
until grep -qs '^displayed=DSI-1 .* matched=1$' "$out/progress"; do
    kill -0 "$spin"
    test "$i" -lt 10
    sleep 1; i=$((i+1))
done
now=$(cut -d. -f1 /proc/uptime)
utc=$(date -u -d "@$((base+now-start))" +%Y-%m-%dT%H:%M:%S)
rc=0
sh ./run-local.sh "$run" "$utc" >"$out/log" 2>"$out/err" || rc=$?
echo "$rc" >"$out/rc"
kill -TERM "$spin" 2>/dev/null || rc=5
wait "$spin" || rc=5
spin=
cat "$out/progress" >>"$out/ui"
if ! test "$rc" = 0 || test -s "$out/err" || test -s "$out/ui.err" ||
   ! grep -qx 'integrity=verified' "$out/log" || ! grep -qx 'cleanup=verified' "$out/log"; then
    rc=5
elif test "$run" = key-test || test "$run" = large || test "$run" = select; then
    awk -v large="$large" -v byid="$byid" '
      /^pages16k=262144$/ {pages++}
      /^property=UUID extra=[01]$/ {ids++}
      /^darwin=27\.2\.0 root=disk[0-9]+s[0-9]+ mounted=ramdisk panic=0 elapsed=/ {
          if (!byid && $2!="root=disk1s1") exit 1
          if (byid && previous==$2) exit 1
          previous=$2; mounts++
      }
      /^boot=[0-9]+ kernel=[0-9]+ user=0 back=0 svc=0 plugin=1 reports=[1-9][0-9]*$/ {boots++}
      /^key=2 pointer=3 driver=5 service=5 finished=1$/ {hid++}
      /^submitted=/ && $1~/^submitted=[1-9]/ && $4=="discarded=0" &&
              substr($1,11)==substr($2,11) && substr($2,11)==substr($3,9) {dsi++}
      /^verified_frames=/ && $4=="mismatches=0" {exact++}
      END {exit !(mounts==2 && boots==2 && hid==2 && dsi==2 && exact==2 && pages+0==large*2 && ids+0==byid*2)}
    ' "$out/log" || rc=6
fi
if test "$rc" != 0; then status=failed; fi
(cd "$out" && exec ../menu.elf "$status") >>"$out/ui" 2>>"$out/ui.err"
cat "$out/ui"
test ! -s "$out/ui.err"
exit "$rc"
