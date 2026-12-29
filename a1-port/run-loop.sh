#!/bin/bash
# SPDX-License-Identifier: MIT
# Diskless guest, one isolated stream, no general network backend or bridging.
set -euo pipefail
umask 077
ulimit -c 0
ulimit -f 16384
cd "$(dirname "$0")"
test "$#" = 1
case "$1" in
    its) config=gic-version=3,msi=its ;;
    v2m) config=gic-version=2,msi=gicv2m ;;
    *) exit 2 ;;
esac
test "$(id -u)" = 0
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test "$(stat -c %u:%a:%F .)" = 0:700:directory
test "$(cat /sys/class/net/eth0/carrier)" = 1
test -z "$(ip -4 -o address show dev eth0)"
test -z "$(ip -4 route show dev eth0)"
for f in . volume usb-run loop.Image loop.cpio loop-peer.elf; do
    test ! -L "$f"
    test "$(stat -f -c %T "$f")" = tmpfs
done
test "$(df -k . | awk 'END {print $4}')" -gt 262144
test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -gt 786432
sha256sum -c loop.sha >/dev/null
unset A1_LAB_DEVICE
out=$(mktemp -d ./vol.XXXXXX)
echo "trial=$out"
echo "$1" >"$out/profile"
export HOME="$PWD/$out" TMPDIR="$PWD/$out"
vm=
peer=
cleanup() {
    for process in "$peer" "$vm"; do
        if [ -n "$process" ]; then
            kill -TERM "$process" 2>/dev/null || :
            wait "$process" || :
        fi
    done
    rm -f "$out/cmd" "$out/wire" "$out/loop.ready" "$out/link.tmp" "$out/link.addr"
}
trap cleanup EXIT
trap 'exit 130' HUP INT TERM
mkfifo "$out/cmd"
exec 3<>"$out/cmd"
LD_LIBRARY_PATH=./usb-run timeout -k 3 118 ./volume/input-qemu \
    -machine "virt,virtualization=on,highmem=off,$config" \
    -cpu cortex-a53 -m 256M -smp 1 -accel tcg,thread=single -nodefaults \
    -nographic -no-reboot -nic none -monitor none -qmp stdio -serial "file:$out/serial" \
    -kernel loop.Image -initrd loop.cpio -append "console=ttyAMA0 rdinit=/init" \
    -netdev "stream,id=a1nic,server=on,addr.type=unix,addr.path=$out/wire" \
    -device virtio-net-pci-non-transitional,id=a1loop,netdev=a1nic,bus=pcie.0,addr=2,romfile=,mac=02:35:76:00:00:01,x-a1-order=on,rx_queue_size=256,packed=off \
    -object "filter-dump,id=onlylocal,netdev=a1nic,file=$out/local.pcap" \
    <"$out/cmd" 3>&- >"$out/qmp" 2>"$out/errors" &
vm=$!
timeout -k 1 103 ./loop-peer.elf "$out" 3>&- >"$out/peer" &
peer=$!
for ((i=0;i<180;i++)); do
    if grep -q '^A1LOOP ready=' "$out/serial" 2>/dev/null; then break; fi
    if grep -Eq 'Kernel panic|A1LOOP error=' "$out/serial" 2>/dev/null; then exit 3; fi
    kill -0 "$vm"
    kill -0 "$peer"
    sleep 0.1
done
grep -q '^connected=unix' "$out/peer"
if grep -Eq 'WARNING:|Call trace:|Kernel panic|BUG:' "$out/serial"; then exit 5; fi
grep '^A1LOOP ready=' "$out/serial"
test -S "$out/wire"
touch "$out/loop.ready"
echo "ready=$out"
wait "$peer"
peer=
for ((i=0;i<70;i++)); do
    if grep -q '^A1LOOP rx=' "$out/serial"; then break; fi
    sleep 0.1
done
path=/machine/peripheral/a1loop/virtio-backend
echo '{"execute":"qmp_capabilities","id":"caps"}' >&3
echo '{"execute":"stop","id":"stop"}' >&3
echo '{"execute":"query-block","id":"disk"}' >&3
echo '{"execute":"x-query-virtio-status","arguments":{"path":"'$path'"},"id":"device"}' >&3
for q in 0 1; do
    echo '{"execute":"x-query-virtio-queue-status","arguments":{"path":"'$path'","queue":'$q'},"id":"q'$q'"}' >&3
done
echo '{"execute":"quit","id":"quit"}' >&3
wait "$vm"
vm=
exec 3>&-
grep '^A1LOOP rx=' "$out/serial"
grep -q '"id": "quit"' "$out/qmp"
if grep -q '"error":' "$out/qmp"; then exit 4; fi
grep -q '^closed=udp' "$out/ingress"
sha256sum -c loop.sha >/dev/null
echo complete
