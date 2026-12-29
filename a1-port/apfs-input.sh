#!/bin/sh
# QMP to a single isolated VM on stdin. No host device reads or keyboard capture.
set -eu
case "$1" in
    usb|tablet) axes=abs; x=8192; y=9216; dx=24576; dy=22528 ;;
    mouse) axes=rel; x=32; y=36; dx=96; dy=88 ;;
    *) exit 2 ;;
esac
out=$2
echo '{"execute":"qmp_capabilities","id":"ready"}'
sleep 3
limit=96
while test "$limit" -gt 0 && test -s "$out/qemu.pid"; do
    if grep -q 'disk1s1 mount-complete volume ramdisk' "$out/guest.serial" 2>/dev/null; then break; fi
    sleep 1
    limit=$((limit-1))
done
test "$limit" -gt 0 && test -s "$out/qemu.pid" || exit 1
sleep 9
key() {
    printf '{"execute":"input-send-event","arguments":{"events":[{"type":"key","data":{"down":%s,"key":{"type":"qcode","data":"shift"}}}]},"id":"%s"}\n' "$1" "$2"
}
key true down
sleep 1
key false up
sleep 2
printf '{"execute":"input-send-event","arguments":{"events":[{"type":"%s","data":{"axis":"x","value":%d}},{"type":"%s","data":{"axis":"y","value":%d}},{"type":"btn","data":{"button":"left","down":true}}]},"id":"press"}\n' "$axes" "$x" "$axes" "$y"
sleep 2
printf '{"execute":"input-send-event","arguments":{"events":[{"type":"%s","data":{"axis":"x","value":%d}},{"type":"%s","data":{"axis":"y","value":%d}}]},"id":"move"}\n' "$axes" "$dx" "$axes" "$dy"
sleep 2
echo '{"execute":"input-send-event","arguments":{"events":[{"type":"btn","data":{"button":"left","down":false}}]},"id":"release"}'
while test -f "$out/qemu.pid" && test "$limit" -lt 285; do
    sleep 1
    limit=$((limit+1))
done
