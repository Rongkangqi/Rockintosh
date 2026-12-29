#!/bin/sh
# Synthetic input only. Three isolated devices, read-only blank HFS+, no network.
set -eu
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$#" = 0
case "$A1_POINTER" in tablet|mouse) ;; *) exit 2 ;; esac
echo "$A1_UTC" | grep -Eq '^20[0-9]{2}-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]$'
for d in . rtc touch storage guest usb-run; do test "$(stat -f -c %T "$d")" = tmpfs; done
test "$(uname -rm)" = '6.1.75 aarch64'
sha256sum -c storage.sha
sha256sum -c devices.sha
sha256sum -c rtc.sha
sha256sum -c io-clock.sha
(cd usb-run && sha256sum -c SHA256SUMS >/dev/null)
test "$(sha256sum touch/hid.so | cut -d' ' -f1)" = f49f3348cbc0cb7d2ac0428a7d73daca83b6f757172d46e83d976ed8cd21dd5d
test -f storage/empty.img && test ! -L storage/empty.img || exit 2
test "$(stat -c %s storage/empty.img)" = 33554432
disk=$(sha256sum storage/empty.img)
test "$(cat storage/empty.sha)" = "${disk%% *}  empty.img"
chmod 700 usb-run/qemu-system-aarch64
out=$(mktemp -d ./hidpath.XXXXXX)
echo "Trial directory $out"
echo "$A1_POINTER" >"$out/profile"
printf '%s\n' input_event_key_qcode input_event_btn input_event_abs input_event_rel input_event_sync \
    usb_xhci_slot_address usb_xhci_ep_enable usb_xhci_xfer_success usb_xhci_queue_event \
    scsi_disk_dma_command_WRITE pl031_read >"$out/events"
exercise() {
    echo '{"execute":"qmp_capabilities","id":"ready"}'
    i=0
    while [ "$i" -lt 164 ]; do
        if test -f "$out/guest.serial" && grep -q 'hfs: mounted A1EMPTY' "$out/guest.serial" &&
           [ "$(grep -c 'open by IOHIDEventDriver:' "$out/guest.serial" || true)" = 2 ]; then break; fi
        sleep 1
        i=$((i+1))
    done
    if [ "$i" -lt 164 ]; then
        sleep 5
        echo '{"execute":"input-send-event","arguments":{"events":[{"type":"key","data":{"down":true,"key":{"type":"qcode","data":"shift"}}}]},"id":"down"}'
        sleep 1
        echo '{"execute":"input-send-event","arguments":{"events":[{"type":"key","data":{"down":false,"key":{"type":"qcode","data":"shift"}}}]},"id":"up"}'
        sleep 2
        if [ "$A1_POINTER" = tablet ]; then
            coord=abs; x=8192; y=9216; dx=24576; dy=22528
        else
            coord=rel; x=32; y=36; dx=96; dy=88
        fi
        printf '{"execute":"input-send-event","arguments":{"events":[{"type":"%s","data":{"axis":"x","value":%d}},{"type":"%s","data":{"axis":"y","value":%d}},{"type":"btn","data":{"button":"left","down":true}}]},"id":"press"}\n' "$coord" "$x" "$coord" "$y"
        sleep 2
        printf '{"execute":"input-send-event","arguments":{"events":[{"type":"%s","data":{"axis":"x","value":%d}},{"type":"%s","data":{"axis":"y","value":%d}}]},"id":"move"}\n' "$coord" "$dx" "$coord" "$dy"
        sleep 2
        echo '{"execute":"input-send-event","arguments":{"events":[{"type":"btn","data":{"button":"left","down":false}}]},"id":"release"}'
        sleep 3
    fi
    echo '{"execute":"quit","id":"quit"}'
}
ulimit -f 32000
rc=0
exercise | LD_LIBRARY_PATH="$PWD/usb-run" timeout -k 2 190 ./usb-run/qemu-system-aarch64 \
    -machine virt,virtualization=on,gic-version=3,highmem=off \
    -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
    -accel tcg,thread=single -m 1792M -smp 1 -nodefaults -nographic -no-reboot \
    -rtc "base=$A1_UTC,clock=vm" -plugin ./touch/hid.so -trace "events=$out/events" \
    -nic none -monitor none -qmp stdio -serial "file:$out/guest.serial" \
    -device loader,file=rtc/rtc.bin,addr=0x40200000,cpu-num=0,force-raw=on \
    -device loader,file=guest/KernelCache.raw,addr=0x63004000,force-raw=on \
    -device loader,file=rtc/io.adt,addr=0x68000000,force-raw=on \
    -device loader,file=rtc/io.args,addr=0x68040000,force-raw=on \
    -drive if=none,id=probe,file=storage/empty.img,format=raw,readonly=on \
    -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,conditional-intr-mapping=on,msi=off,msix=off \
    -device usb-storage,bus=xhci.0,port=1,drive=probe,serial=A1PROBE \
    -device usb-kbd,bus=xhci.0,port=2 -device "usb-$A1_POINTER,bus=xhci.0,port=3" \
    >"$out/commands.qmp" 2>"$out/device.trace" || rc=$?
echo "$rc" >"$out/status"
test "$(sha256sum storage/empty.img)" = "$disk"
test "$rc" = 0
grep -q '"id": "release"' "$out/commands.qmp"
grep -q '^A1HID done count=' "$out/device.trace"
echo "guest=$A1_POINTER exit=0 disk=unchanged"
