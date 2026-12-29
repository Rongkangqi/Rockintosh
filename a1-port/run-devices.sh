#!/bin/sh
# Separate profiles: an isolated Apple restore ramdisk or empty media with test HID.
set -eu
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$#" = 1
test "$(uname -m)" = aarch64
test "$(stat -f -c %T .)" = tmpfs
test "$(stat -f -c %T storage)" = tmpfs
sha256sum -c storage.sha
sha256sum -c devices.sha
(cd usb-run && sha256sum -c SHA256SUMS >/dev/null)
chmod 700 usb-run/qemu-system-aarch64
export LD_LIBRARY_PATH="$PWD/usb-run"
./usb-run/qemu-system-aarch64 --version
out=$(mktemp -d ./trial.XXXXXX)
echo "Trial directory $out"
mode=$1
case "$mode" in
    md0)
        test "$(stat -f -c %T recovery)" = tmpfs
        test -f recovery/restore.img
        test ! -L recovery/restore.img
        sha256sum -c recovery.sha
        tree=recovery/md.adt
        args=recovery/md.args
        mem=2304M
        set -- -nic none -monitor none -serial stdio \
            -device loader,file=recovery/restore.img,addr=0x68400000,force-raw=on
        ;;
    hid)
        test -f storage/empty.img
        test ! -L storage/empty.img
        test "$(stat -c %s storage/empty.img)" = 33554432
        disk=$(sha256sum storage/empty.img)
        test "$(cat storage/empty.sha)" = "${disk%% *}  empty.img"
        tree=storage/pci.adt
        args=storage/io.args
        mem=1792M
        set -- -monitor none -qmp stdio -serial "file:$out/guest.serial" \
            -netdev user,id=viausb,restrict=on \
            -object "filter-dump,id=localcap,netdev=viausb,file=$out/local.pcap" \
            -drive if=none,id=probe,file=storage/empty.img,format=raw,readonly=on
        ;;
    *) echo "expected md0 or hid" >&2; exit 2 ;;
esac
set -- "$@" -machine virt,virtualization=on,gic-version=3,highmem=off \
    -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
    -accel tcg,thread=single -m "$mem" -smp 1 -nodefaults -nographic -no-reboot \
    -device loader,file=storage/pci.bin,addr=0x40200000,cpu-num=0,force-raw=on \
    -device loader,file=guest/KernelCache.raw,addr=0x63004000,force-raw=on \
    -device "loader,file=$tree,addr=0x68000000,force-raw=on" \
    -device "loader,file=$args,addr=0x68040000,force-raw=on" \
    -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,conditional-intr-mapping=on,msi=off,msix=off \
    -trace "events=storage/events.ctl,file=$out/device.trace"
if [ "$mode" = hid ]; then
    set -- "$@" -device usb-storage,bus=xhci.0,port=1,drive=probe,serial=A1PROBE
fi
set -- "$@" -device usb-kbd,bus=xhci.0,port=2 -device usb-tablet,bus=xhci.0,port=3
ulimit -f 12000
rc=0
if [ "$mode" = md0 ]; then
    timeout -k 2 275 ./usb-run/qemu-system-aarch64 "$@" >"$out/guest.serial" 2>&1 || rc=$?
    sha256sum -c recovery.sha
else
    set -- "$@" -device usb-net,bus=xhci.0,port=4,netdev=viausb,mac=52:54:00:35:76:02,serial=A1ECM
    (
        echo '{"execute":"qmp_capabilities","id":"ready"}'
        i=0
        while [ "$i" -lt 175 ]; do
            if [ -f "$out/guest.serial" ] && \
               [ "$(grep -c 'open by IOHIDEventDriver' "$out/guest.serial" || true)" -ge 2 ]; then break; fi
            sleep 1
            i=$((i+1))
        done
        if [ "$i" -lt 175 ]; then
            sleep 4
            echo '{"execute":"query-mice","id":"check"}'
            echo '{"execute":"input-send-event","arguments":{"events":[{"type":"key","data":{"down":true,"key":{"type":"qcode","data":"shift"}}}]},"id":"shift_down"}'
            sleep 1
            echo '{"execute":"input-send-event","arguments":{"events":[{"type":"key","data":{"down":false,"key":{"type":"qcode","data":"shift"}}}]},"id":"shift_up"}'
            sleep 1
            echo '{"execute":"input-send-event","arguments":{"events":[{"type":"abs","data":{"axis":"x","value":5200}},{"type":"abs","data":{"axis":"y","value":5900}}]},"id":"pos1"}'
            sleep 2
            echo '{"execute":"input-send-event","arguments":{"events":[{"type":"abs","data":{"axis":"x","value":19000}},{"type":"abs","data":{"axis":"y","value":21000}}]},"id":"pos2"}'
            sleep 8
        fi
        echo '{"execute":"quit","id":"quit"}'
    ) | timeout -k 2 215 ./usb-run/qemu-system-aarch64 "$@" >"$out/input.qmp" 2>&1 || rc=$?
    test "$(sha256sum storage/empty.img)" = "$disk"
    grep -q '"id": "pos2"' "$out/input.qmp" || rc=1
    wc -c "$out/local.pcap"
fi
echo "QEMU exit $rc"
exit "$rc"
