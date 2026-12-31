#!/bin/sh
# SPDX-License-Identifier: MIT
# Sourced by run-a64.sh. The ASR run directory and digest are both required.
case "$mode:$media:$restore" in
    install-readback:yes:no|group-tools:yes:no|layout-write:yes:no|layout-read:yes:no|layout-boot:no:no|seal-dry:yes:no|seal-meta:yes:no|seal-apply:yes:no|seal-tree:yes:no|install-boot:no:no) ;;
    *) exit 2 ;;
esac
test ! -e os.sock && test ! -L os.sock && test ! -e export && test ! -L export || exit 2
test -f install-stage && test ! -L install-stage || exit 2
trial=$(cat active/digest)
test "$(printf '%s' "$trial"|wc -c)" = 13
echo "$trial"|grep -Eq '^\./test\.[a-zA-Z0-9]{6}$'
test -d "$trial" && test ! -L "$trial" || exit 2
test "$(stat -c %u:%a "$trial")" = 0:700
test "$(cat "$trial/medium")" = '179:8 ext4 25769803776 direct'
test ! -e "$trial/stop"
case "$(cat "$trial/rc")" in
    0) ;;
    124)
        # This run outlived its original 12 h supervisor. Require independent
        # Linux child wait status and terminal evidence, never infer success from 124.
        test "$(cat "$trial/extra/clock")" = bounded
        test "$(cat "$trial/extra/wait")" = 0
        test ! -e "$trial/extra/reason"
        test ! -e "$trial/stop"
        ;;
    *) exit 2 ;;
esac
grep -q '^A1ASR-0-989' "$trial/serial"
grep -q '^A1CHECK-0-1333' "$trial/serial"
grep -q '^A1UH-0-2419' "$trial/serial"
grep -q '^A1END-889' "$trial/serial"
grep -q 'Restored target device is /dev/disk3s2\.' "$trial/serial"
grep -q '^\*\* The volume /dev/rdisk3s2 appears to be OK\.' "$trial/serial"
stage=$(cat install-stage)
echo "$stage"|grep -Eq '^/userdata/\.a1-install\.[a-zA-Z0-9]{6}$'
test "$(readlink -f "$stage")" = "$stage"
test "$(stat -c %u:%a:%F "$stage")" = 0:700:directory
test "$(awk '$5=="/userdata"{print $3,$(NF-2)}' /proc/self/mountinfo)" = '179:8 ext4'
test "$(stat -c %d "$stage")" = "$(stat -c %d /userdata)"
disk="$stage/target.raw"
test -f "$disk" && test ! -L "$disk" || exit 2
test "$(stat -c %u:%h:%a:%s "$disk")" = 0:1:600:25769803776
test "$(stat -c %d:%i "$disk")" = "$(cat "$trial/identity")"
test "$(stat -c %b "$disk")" = "$(cat "$trial/sectors")"
expected=$(cat active/disk)
test "$expected" = "$(cat "$trial/disk-sha")"
filecheck "$disk" "$expected"
if test "$mode" = layout-write || test "$mode" = layout-read || test "$mode" = layout-boot || test "$mode" = seal-dry || test "$mode" = seal-meta || test "$mode" = seal-apply || test "$mode" = seal-tree; then
    filecheck layout.sh cd116d93858ce6a99635cbc81f37d7f83302d3bb83fa9c4eeece26e287a2e04f
    . ./layout.sh
else
    set -- "$@" -drive "if=none,id=verified,file=$disk,format=raw,cache=none,readonly=on" \
        -device usb-storage,bus=xhci.0,port=1,drive=verified,serial=A1ASRREAD
    limit=3600
fi
echo verified >"$out/before"
