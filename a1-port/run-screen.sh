#!/bin/sh
# One isolated guest. Local Weston output, optional local QMP on empty media.
set -eu
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$#" -ge 2 && test "$#" -le 3 || exit 2
mode=$1
viewer=./screen.elf
fw=storage/pci.bin
output=$2
shape=${3:-portrait}
case "$output" in DSI-1|HDMI-A-1) ;; *) exit 2 ;; esac
case "$shape" in portrait|wide) ;; *) exit 2 ;; esac
test "$(uname -m)" = aarch64
test "$(stat -f -c %T .)" = tmpfs
test "$(stat -f -c %T storage)" = tmpfs
test "$(cat "/sys/class/drm/card0-$output/status")" = connected || {
    echo "$output disconnected" >&2
    exit 3
}
sha256sum -c storage.sha
sha256sum -c devices.sha
sha256sum -c screen.sha
(cd usb-run && sha256sum -c SHA256SUMS >/dev/null)
chmod 700 screen.elf usb-run/qemu-system-aarch64
./screen.elf check
LD_LIBRARY_PATH="$PWD/usb-run" ./usb-run/qemu-system-aarch64 --version
out=$(mktemp -d ./screen.XXXXXX)
echo "Trial directory $out"
vm=
cleanup() {
    if [ -n "$vm" ]; then
        kill -TERM "$vm" 2>/dev/null || true
        wait "$vm" || true
    fi
    rm -f "$out/ram" "$out/control"
}
trap cleanup EXIT
trap 'exit 130' INT HUP TERM
case "$mode" in
    view)
        test "$shape" = portrait
        test "$(stat -f -c %T recovery)" = tmpfs
        test -f recovery/restore.img
        test ! -L recovery/restore.img
        sha256sum -c recovery.sha
        tree=recovery/md.adt
        args=recovery/md.args
        mb=2304
        limit=275
        set -- -device loader,file=recovery/restore.img,addr=0x68400000,force-raw=on
        ;;
    probe|touch|scripted|focus)
        test -f storage/empty.img
        test ! -L storage/empty.img
        test "$(stat -c %s storage/empty.img)" = 33554432
        disk=$(sha256sum storage/empty.img)
        test "$(cat storage/empty.sha)" = "${disk%% *}  empty.img"
        tree=storage/pci.adt
        args=storage/io.args
        if [ "$shape" = wide ]; then args=storage/wide.args; fi
        mb=1792
        limit=215
        set -- -drive if=none,id=probe,file=storage/empty.img,format=raw,readonly=on \
            -qmp "unix:$out/control,server=on,wait=off"
        if [ "$mode" = probe ]; then
            (cat storage/events.ctl; echo input_event_btn) >"$out/events"
            set -- "$@" -trace "events=$out/events,file=$out/device.trace"
        fi
        if [ "$mode" = scripted ] || [ "$mode" = focus ]; then
            test "$shape" = portrait
            test "$output" = DSI-1
            test "$(stat -f -c %T rtc)" = tmpfs
            sha256sum -c rtc.sha
            sha256sum -c io-clock.sha
            test "$(sha256sum focus.elf | cut -d' ' -f1)" = 4ef5e69a6ec9bd0f38480b28362dee95bc2a1266b04c4364cd1b70aa331ab3de
            echo "$A1_UTC" | grep -Eq '^20[0-9]{2}-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]$'
            viewer=./focus.elf
            chmod 700 "$viewer"
            fw=rtc/rtc.bin
            tree=rtc/io.adt
            args=rtc/io.args
            set -- "$@" -rtc "base=$A1_UTC,clock=vm"
            if [ "$mode" = scripted ]; then
                test "$(sha256sum touch/hid.so | cut -d' ' -f1)" = f49f3348cbc0cb7d2ac0428a7d73daca83b6f757172d46e83d976ed8cd21dd5d
                printf '%s\n' input_event_key_qcode input_event_btn input_event_abs input_event_sync \
                    usb_xhci_slot_address usb_xhci_ep_enable usb_xhci_xfer_success usb_xhci_queue_event \
                    scsi_disk_dma_command_WRITE pl031_read >"$out/events"
                set -- "$@" -plugin ./touch/hid.so -trace "events=$out/events"
            fi
        fi
        ;;
    *) exit 2 ;;
esac
test "$(df -k . | awk 'END{print $4}')" -gt "$(((mb+128)*1024))"
truncate -s "$((mb*1048576))" "$out/ram"
set -- "$@" -machine virt,virtualization=on,gic-version=3,highmem=off,memory-backend=ram0 \
    -object "memory-backend-file,id=ram0,size=${mb}M,mem-path=$PWD/$out/ram,share=on" \
    -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
    -accel tcg,thread=single -m "${mb}M" -smp 1 -nodefaults -nographic -no-reboot \
    -nic none -monitor none -serial "file:$out/guest.serial" \
    -device "loader,file=$fw,addr=0x40200000,cpu-num=0,force-raw=on" \
    -device loader,file=guest/KernelCache.raw,addr=0x63004000,force-raw=on \
    -device "loader,file=$tree,addr=0x68000000,force-raw=on" \
    -device "loader,file=$args,addr=0x68040000,force-raw=on" \
    -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,conditional-intr-mapping=on,msi=off,msix=off
if [ "$mode" != view ]; then
    set -- "$@" -device usb-storage,bus=xhci.0,port=1,drive=probe,serial=A1PROBE
fi
set -- "$@" -device usb-kbd,bus=xhci.0,port=2 -device usb-tablet,bus=xhci.0,port=3
LD_LIBRARY_PATH="$PWD/usb-run" ./usb-run/qemu-system-aarch64 "$@" >"$out/vm.log" 2>&1 &
vm=$!
sleep 1
kill -0 "$vm" || { cat "$out/vm.log" >&2; exit 4; }
rc=0
XDG_RUNTIME_DIR=/var/run WAYLAND_DISPLAY=wayland-0 timeout -k 4 "$limit" \
    "$viewer" "$mode" "$output" "$out/ram" "$out/control" "$out/guest.serial" "$shape" \
    >"$out/panel.log" 2>&1 || rc=$?
cat "$out/panel.log"
kill -0 "$vm" || { cat "$out/vm.log" >&2; exit 4; }
echo "Viewer exit $rc"
if [ "$mode" = scripted ] || [ "$mode" = focus ]; then
    test "$(sha256sum storage/empty.img)" = "$disk"
    echo "$rc" >"$out/status"
fi
exit "$rc"
