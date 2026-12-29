#!/bin/sh
# SPDX-License-Identifier: MIT
# Run from the staged A1 directory, never against a block device.
set -eu
umask 077
ulimit -c 0
case "$#:$1" in
    2:disk|2:bare|2:quiet|2:echo|2:wire|2:usb-echo|2:usb-wire|2:usb-hid|2:usb-disk|2:usb-single)
        test "$(stat -c %u:%a .)" = 0:700
        test "$(stat -f -c %T .)" = tmpfs
        echo "$2" | grep -Eq '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}$'
        test "${#2}" = 19
        sha256sum -c arp.sha >/dev/null
        if test "$1" = usb-hid || test "$1" = usb-single; then
            test "$(sha256sum touch/hid.so | cut -d' ' -f1)" = f49f3348cbc0cb7d2ac0428a7d73daca83b6f757172d46e83d976ed8cd21dd5d
        fi
        if test "$1" = usb-single; then
            test "$(sha256sum panel-test.args | cut -d' ' -f1)" = cd21b019b2d3b1e25682957569892e1eae1eedb81002ad126cd861ef7711eda9
        fi
        (cd usb-run && sha256sum -c SHA256SUMS >/dev/null)
        out=$(mktemp -d ./ip.XXXXXX)
        echo "$out"
        cp "$0" "$out/local-session.sh"
        echo "$1 $2" >"$out/control"
        cat volume/front-512 recovery/restore.img volume/back-512 >"$out/root.img"
        chmod 400 "$out/root.img"
        expected=4fbcfe0b8c4b556617eb7a573d3ec277f70ec4f6395e9cb06b78a7e2fe7b133b
        test "$(sha256sum "$out/root.img" | cut -d' ' -f1)" = "$expected"
        host=0
        if test "$1" = wire || test "$1" = usb-wire || test "$1" = usb-hid; then
            timeout -k 2 108 ./ipboot/arp-wire.elf "$out" >"$out/peer" &
            host=$!
        fi
        rc=0
        (cd "$out" && ../offline.elf scripted </dev/null >out 2>err) || rc=$?
        if test "$host" != 0; then
            wait "$host" || rc=$?
        fi
        test "$(sha256sum "$out/root.img" | cut -d' ' -f1)" = "$expected"
        rm "$out/root.img"
        test "$rc" = 0 && test ! -s "$out/err" || { echo "trial error $rc"; exit 1; }
        echo ready
        exit 0 ;;
    1:scripted) ;;
    *) exit 2 ;;
esac
ulimit -f 16384
test "$(readlink /proc/self/ns/net)" != "$(readlink /proc/1/ns/net)"
test "$(awk 'NR>2{print $1}' /proc/net/dev)" = lo:
test "$(awk '$1=="NoNewPrivs:" {print $2}' /proc/$$/status)" = 1
read -r mode utc <control
out=./$(basename "$PWD")
cd ..
export HOME="$PWD/$out" TMPDIR="$PWD/$out"
dt=ipboot/ip.adt
args=ipboot/en.args
action=quiet
case "$mode" in
    disk|usb-disk) args=volume/msi.args ;;
    usb-single) args=panel-test.args ;;
    bare) dt=volume/msi.adt ;;
    quiet) ;;
    wire|usb-wire|usb-hid) action=external ;;
    echo|usb-echo) action=echo ;;
    *) exit 2 ;;
esac
mkfifo "$out/io"
awk '/^virtqueue_/ {gsub(/0x[[:xdigit:]]+/,"<ptr>");print;fflush()}
/^virtio_blk_handle_read /{reads++}
/^virtio_blk_handle_write /{writes++}
/^usb_xhci_(slot_address|ep_enable|xfer_success|queue_event) /{print}
/^A1NET |^A1HID |^input_event_/ {print;fflush()}
/^Exception return from AArch64 EL1 to AArch64 EL0 PC /{el0++}
/^\.\.\.from EL0 to EL1/{back++}
END{print "reads",reads+0,"writes",writes+0,"el0",el0+0,"back",back+0}' <"$out/io" >"$out/net" &
reader=$!
peer=0
if test "$action" != external; then
    ./ipboot/arp-peer.elf "$out" "$action" >"$out/peer" &
    peer=$!
fi
# The five commands below contain no characters or data from the host user.
exercise() {
    until grep -q '"QMP"' "$out/stdout"; do test ! -f "$out/rc" || return 1; sleep 0.1; done
    printf '%s\n' '{"execute":"qmp_capabilities","id":"caps"}' >&3
    if test "$mode" = usb-hid; then
        until test -f "$out/ingress" && grep -q '^response=2 ' "$out/ingress"; do
            test ! -f "$out/rc" || return 1
            sleep 0.2
        done
    else
        until grep -q 'disk1s1 mount-complete volume ramdisk' "$out/serial"; do
            test ! -f "$out/rc" || return 1
            sleep 0.2
        done
    fi
    until test "$(grep -c 'open by IOHIDEventDriver' "$out/serial" || true)" = 2; do
        test ! -f "$out/rc" || return 1
        sleep 0.1
    done
    # The driver may report an open handle before it starts dispatching.
    if test "$mode" = usb-single; then sleep 2; fi
    sent=0
    event() {
        sent=$((sent+1))
        printf '{"execute":"input-send-event","arguments":{"events":[%s]},"id":"%s"}\n' "$2" "$1" >&3
        until test "$(grep -c ' dispatch_service$' "$out/net" || true)" = "$sent"; do
            test ! -f "$out/rc" || return 1
            sleep 0.05
        done
    }
    event down '{"type":"key","data":{"down":true,"key":{"type":"qcode","data":"shift"}}}'
    event up '{"type":"key","data":{"down":false,"key":{"type":"qcode","data":"shift"}}}'
    event press '{"type":"abs","data":{"axis":"x","value":8192}},{"type":"abs","data":{"axis":"y","value":9216}},{"type":"btn","data":{"button":"left","down":true}}'
    event move '{"type":"abs","data":{"axis":"x","value":24576}},{"type":"abs","data":{"axis":"y","value":22528}}'
    event release '{"type":"btn","data":{"button":"left","down":false}}'
}
sender=0
input=/dev/null
case "$mode" in
    usb-*)
        set -- -device "usb-net,netdev=a1nic,bus=xhci.0,port=4,mac=02:35:76:00:00:01,pcap=$out/usb.pcap" \
            -device "usb-kbd,bus=xhci.0,port=2,pcap=$out/kbd.pcap" \
            -device "usb-tablet,bus=xhci.0,port=3,pcap=$out/tablet.pcap" \
            -trace enable=usb_xhci_slot_address -trace enable=usb_xhci_ep_enable \
            -trace enable=usb_xhci_xfer_success -trace enable=usb_xhci_queue_event
        if test "$mode" = usb-hid || test "$mode" = usb-single; then
            set -- "$@" -plugin ./touch/hid.so -qmp stdio -trace 'enable=input_event_*'
            input="$out/qin"
            mkfifo "$input"
            exec 3<>"$input"
            exercise &
            sender=$!
        fi ;;
    *)
        set -- -device virtio-net-pci-non-transitional,netdev=a1nic,bus=pcie.0,addr=2,romfile=,mac=02:35:76:00:00:01,x-a1-order=on,rx_queue_size=256,packed=off ;;
esac
rc=0
LD_LIBRARY_PATH=./usb-run timeout -k 3 105 ./volume/input-qemu \
    -machine virt,virtualization=on,gic-version=3,highmem=off,msi=gicv2m \
    -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
    -accel tcg,thread=single -m 1792M -smp 1 -nodefaults -nographic -no-reboot -nic none -monitor none \
    -serial "file:$out/serial" -plugin ./volume/net.so \
    -device loader,file=volume/msi.bin,addr=0x40200000,cpu-num=0,force-raw=on \
    -device loader,file=guest/KernelCache.raw,addr=0x63004000,force-raw=on \
    -device loader,file=$dt,addr=0x68000000,force-raw=on \
    -device loader,file=$args,addr=0x68040000,force-raw=on \
    -rtc "base=$utc,clock=vm" -global arm-gicv2m.x-apple-frame=on \
    -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,conditional-intr-mapping=on,msi=off,msix=off \
    -netdev "stream,id=a1nic,server=on,addr.type=unix,addr.path=$out/wire" \
    "$@" \
    -object "filter-dump,id=onlylocal,netdev=a1nic,file=$out/frames" -trace enable=virtqueue_pop -trace enable=virtqueue_fill -trace enable=virtqueue_flush \
    -drive "if=none,id=apfs,file=$out/root.img,format=raw,readonly=on" \
    -device vmapple-virtio-blk-pci,bus=pcie.0,addr=3,drive=apfs,variant=root,disable-legacy=on,logical_block_size=512,physical_block_size=512,x-a1-order=on \
    -trace enable=virtio_blk_handle_read -trace enable=virtio_blk_handle_write \
    -d int <"$input" 3>&- >"$out/stdout" 2>"$out/io" || rc=$?
wait "$reader"
result=0
echo "$rc" >"$out/rc"
if test "$sender" != 0; then
    exec 3>&-
    wait "$sender" || result=$?
    rm "$input"
fi
rm "$out/io"
if test "$peer" != 0; then wait "$peer"; fi
test "$rc" = 124 && test "$result" = 0
