#!/bin/sh
# DshanPi A1. Expose only a temporary, read-only GPT disk. No physical drives.
set -eu
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$#" = 4
kind=$1
sector=$2
root=$3
utc=$4
case "$kind" in
    usb|emmc|stock|apple|usb-alt|apple-msi|stock-msi|usb-msi|apple-ref|apple-frame|stock-frame|usb-frame|net-frame|xhci-frame) ;;
    *) exit 2 ;;
esac
case "$sector" in
    512) expected=4fbcfe0b8c4b556617eb7a573d3ec277f70ec4f6395e9cb06b78a7e2fe7b133b ;;
    4096) expected=46c3c38f5cbc26fdd067883dd803fa33472f4dd3716ccc825b58bb5ba0512c26 ;;
    *) exit 2 ;;
esac
case "$root" in disk0s1|disk1s1) ;; *) exit 2 ;; esac
echo "$utc" | grep -Eq '^20[0-9]{2}-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]$'
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
for d in . volume storage guest recovery rtc usb-run; do test "$(stat -f -c %T "$d")" = tmpfs; done
test "$(df -k . | awk 'END{print $4}')" -gt 490000
test -f recovery/restore.img && test ! -L recovery/restore.img || exit 2
test "$(stat -c %s recovery/restore.img)" = 373293056
for manifest in storage.sha recovery.sha rtc.sha io-clock.sha volume.sha; do
    sha256sum -c "$manifest" >/dev/null
done
(cd usb-run && sha256sum -c SHA256SUMS >/dev/null)
unset A1_LAB_DEVICE
exe=./usb-run/qemu-system-aarch64
machine=virt,virtualization=on,gic-version=3,highmem=off
fw=rtc/rtc.bin
tree=rtc/io.adt
args=volume/$root.args
case "$kind" in
    *-msi|*-ref|*-frame)
        test "$root" = disk1s1
        sha256sum -c msi.sha >/dev/null
        machine="$machine,msi=gicv2m"
        fw=volume/msi.bin
        tree=volume/msi.adt
        args=volume/msi.args
        ;;
esac
case "$kind" in
    usb|emmc) ;;
    *-frame|*-ref)
        exe=./volume/frame-qemu
        test "$(sha256sum volume/frame-qemu)" = "$(cat volume/frame.sha)" ;;
    *)
        exe=./volume/a1-qemu
        test "$(sha256sum volume/a1-qemu)" = "$(cat volume/build.sha)" ;;
esac
order=
case ${A1_CAP_ORDER:-none} in
    none) ;;
    on|off)
        case "$kind" in apple-frame|stock-frame|net-frame) ;; *) exit 2 ;; esac
        exe=./volume/order-qemu
        test "$(sha256sum volume/order-qemu)" = "$(cat volume/order.sha)"
        order=",x-a1-order=$A1_CAP_ORDER"
        A1_PCI_OBSERVE=1 ;;
    *) exit 2 ;;
esac
test -f "$exe" && test ! -L "$exe" || exit 2
pair=${A1_PAIR:-0}
if [ "$pair" = 1 ]; then
    test "$kind" = net-frame
    test "${A1_PEER:-0}" = 1
    test "${A1_CAP_ORDER:-none}" = on
    test "$sector:$root" = 512:disk1s1
    exe=./volume/stable/order-qemu
    test -f "$exe" && test ! -L "$exe" || exit 2
    test "$(sha256sum "$exe" | cut -d' ' -f1)" = "$(cut -d' ' -f1 volume/stable/order.sha)"
else
    test "$pair" = 0
fi
endpoint=${A1_ENDPOINT:-none}
case "$endpoint" in
    none) ;;
    diag|usb|mouse|tablet)
        test "$pair" = 1
        test "${A1_RX_TRIAL:-none}" != none
        sha256sum -c endpoint.sha >/dev/null
        exe=./volume/input-qemu
        test -f "$exe" && test ! -L "$exe" || exit 2
        test "$(sha256sum volume/input-qemu)" = "$(cat volume/input.sha)"
        ;;
    *) exit 2 ;;
esac
chmod 700 "$exe"
out=$(mktemp -d ./vol.XXXXXX)
echo "Trial directory $out"
trap 'exit 130' HUP INT TERM
extra=
if [ "$kind" = emmc ]; then
    disk=$A1_EMMC
    test "$sector" = 512
    test "$root" = disk1s1
    printf '%s' "$disk" | grep -Eq '^/userdata/\.a1-volume\.[a-zA-Z0-9]{6}/gpt\.img$'
    test "${#disk}" -eq 35
    test -f "$disk" && test ! -L "$disk" || exit 2
    test "$(readlink -f "$disk")" = "$disk"
    test "$(stat -c %u:%a:%h:%s "$disk")" = '0:400:1:375390208'
    extra=,cache=none
else
    disk=$out/gpt.img
    trap 'rm -f "$disk" "$out/ram"' EXIT
    cat "volume/front-$sector" recovery/restore.img "volume/back-$sector" >"$disk"
    chmod 400 "$disk"
fi
check_disk() {
    test "$(sha256sum "$disk" | cut -d' ' -f1)" = "$expected"
}
check_disk
echo "kind=$kind sector=$sector root=$root disk=$expected" >"$out/settings"
sha256sum "$exe" >"$out/runtime.sha"
if [ -n "$order" ]; then echo "$A1_CAP_ORDER" >"$out/order"; fi
interrupts=msi=off,msix=off
if [ "$kind" = xhci-frame ]; then interrupts=msi=off,msix=on; fi
set -- -drive "if=none,id=apfs,file=$disk,format=raw,readonly=on$extra" \
    -device "nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,conditional-intr-mapping=on,$interrupts"
case "$endpoint" in
    mouse|tablet)
        set -- "$@" -device "virtio-keyboard-pci,bus=pcie.0,addr=4$order" \
            -device "virtio-$endpoint-pci,bus=pcie.0,addr=5$order" ;;
    *) set -- "$@" -device usb-kbd,bus=xhci.0,port=2 -device usb-tablet,bus=xhci.0,port=3 ;;
esac
if [ "$endpoint" != none ]; then
    echo "$endpoint" >"$out/endpoint"
    set -- "$@" -plugin ./touch/hid.so
    if [ "$endpoint" != diag ]; then
        set -- "$@" -qmp stdio -trace enable=input_event_key_qcode -trace enable=input_event_btn \
            -trace enable=input_event_abs -trace enable=input_event_rel -trace enable=input_event_sync
    fi
fi
panel=${A1_DSI:-0}
if [ "$panel" = 1 ]; then
    test "$pair" = 1
    case "$endpoint" in usb|mouse|tablet) ;; *) exit 2 ;; esac
    test "$(sha256sum bootview.elf | cut -d' ' -f1)" = 0644843ca0334dd7ddaae60e483c082eb926b8fc6f12adcbd1f61a630f3aa955
    test "$(df -k . | awk 'END{print $4}')" -gt 2031616
    test -S /var/run/wayland-0
    test "$(cat /sys/class/drm/card*-DSI-1/status)" = connected
    test "$(cat /sys/class/drm/card*-DSI-1/enabled)" = enabled
    chmod 700 bootview.elf
    ./bootview.elf check
    truncate -s 1879048192 "$out/ram"
    machine="$machine,memory-backend=ram0"
    set -- "$@" -object "memory-backend-file,id=ram0,size=1792M,mem-path=$PWD/$out/ram,share=on"
else
    test "$panel" = 0
fi
sizes="logical_block_size=$sector,physical_block_size=$sector"
if [ "$pair" = 1 ]; then
    set -- "$@" -device "vmapple-virtio-blk-pci,bus=pcie.0,addr=3,drive=apfs,variant=root,disable-legacy=on,$sizes$order"
else
case "$kind" in
    usb|emmc|usb-*|net-frame|xhci-frame) set -- "$@" -device "usb-storage,bus=xhci.0,port=1,drive=apfs,serial=A1APFS,$sizes" ;;
    stock|stock-*) set -- "$@" -device "virtio-blk-pci-non-transitional,bus=pcie.0,addr=2,drive=apfs,$sizes$order" ;;
    apple|apple-*) set -- "$@" -device "vmapple-virtio-blk-pci,bus=pcie.0,addr=2,drive=apfs,variant=root,disable-legacy=on,$sizes$order" ;;
esac
fi
case "$kind" in
    *-frame|*-ref)
        enable=on
        if [ "$kind" = apple-ref ]; then enable=off; fi
        set -- "$@" -global "arm-gicv2m.x-apple-frame=$enable" \
            -trace enable=memory_region_ops_read -trace enable=memory_region_ops_write
        ;;
esac
rx=${A1_RX_TRIAL:-none}
case ${A1_ROOT_WATCH:-0} in
    0) ;;
    1)
        test "$pair:$rx:$endpoint:$panel" = 1:none:none:0
        test -f root.so && test ! -L root.so || exit 2
        test "$(sha256sum root.so | cut -d' ' -f1)" = 8a73d5286a2f87bf4dc57fb69cfec7c8a644286b544cdcb3a83bb64382112e88
        set -- "$@" -plugin ./root.so
        ;;
    *) exit 2 ;;
esac
case ${A1_FLOW:-0} in
    0) ;;
    1)
        test "${A1_ROOT_WATCH:-0}" = 1
        test -f vfs-flow.so && test ! -L vfs-flow.so || exit 2
        test "$(sha256sum vfs-flow.so | cut -d' ' -f1)" = ce3405511acf3c599cfd6aae2d527a2b6a76de3b84c166906a8c5f68d9c8687f
        set -- "$@" -plugin ./vfs-flow.so ;;
    *) exit 2 ;;
esac
wireid=
case ${A1_WIRE:-0} in
    0) ;;
    1)
        test "$pair:$rx:$endpoint" = 1:three:none
        test -f volume/wire-peer.elf && test ! -L volume/wire-peer.elf || exit 2
        test "$(sha256sum volume/wire-peer.elf | cut -d' ' -f1)" = efa86f529d905a8c64d8d867b31cd592d1aad11b1e108640527bd32419298411
        chmod 700 volume/wire-peer.elf
        wireid=",id=a1wire"
        set -- "$@" -qmp stdio
        ;;
    *) exit 2 ;;
esac
netopts=
case "$rx" in
    none) ;;
    quiet|three|cycle)
        test "$pair" = 1
        sha256sum -c net.sha >/dev/null
        chmod 700 volume/net-peer.elf
        netopts=",rx_queue_size=256,packed=off"
        set -- "$@" -plugin ./volume/net.so -plugin ./rtc/paired.so
        echo "$rx" >"$out/rx"
        ;;
    *) exit 2 ;;
esac
if [ "$kind" = net-frame ]; then
    transport=hubport,id=a1nic,hubid=51
    if [ "${A1_PEER:-0}" = 1 ]; then
        test "${A1_CAP_ORDER:-none}" = on
        sha256sum -c peer.sha >/dev/null
        chmod 700 volume/frame-peer.elf
        transport="stream,id=a1nic,server=on,addr.type=unix,addr.path=$out/wire"
        set -- "$@" -trace enable=virtqueue_pop -trace enable=virtqueue_fill -trace enable=virtqueue_flush
    fi
    set -- "$@" -netdev "$transport" \
        -device "virtio-net-pci-non-transitional,netdev=a1nic,bus=pcie.0,addr=2,romfile=,mac=02:35:76:00:00:01$order$netopts$wireid" \
        -object "filter-dump,id=onlylocal,netdev=a1nic,file=$out/local.pcap"
fi
case ${A1_PCI_OBSERVE:-0} in
    0) ;;
    1)
        case "$kind" in apple-frame|stock-frame|net-frame) ;; *) exit 2 ;; esac
        set -- "$@" -trace enable=pci_cfg_read
        ;;
    *) exit 2 ;;
esac
partition_stats() {
    awk -v phase="$1" '{print phase,"rd_ios="$1,"rd_sectors="$3,"wr_ios="$5,"wr_sectors="$7}' \
        /sys/class/block/mmcblk0p8/stat
}
observe_fd() {
    mount_id=$(awk '$3=="179:8" && $4=="/" && $5=="/userdata" && $8=="ext4" &&
        $9=="/dev/mmcblk0p8" {print $1}' /proc/self/mountinfo)
    test -n "$mount_id"
    tries=0
    while [ "$tries" -lt 25 ]; do
        sleep 1
        tries=$((tries+1))
        test -s "$out/qemu.pid" || continue
        pid=$(cat "$out/qemu.pid")
        test "$(readlink -f "/proc/$pid/exe")" = "$(readlink -f "$exe")" || continue
        for fd in /proc/"$pid"/fd/*; do
            [ "$(readlink "$fd")" = "$disk" ] || continue
            info=/proc/$pid/fdinfo/${fd##*/}
            [ "$(stat -Lc %d:%i "$fd")" = "$(stat -c %d:%i "$disk")" ] || return 1
            [ "$(awk '$1=="mnt_id:" {print $2}' "$info")" = "$mount_id" ] || return 1
            flags=$(awk '$1=="flags:" {print $2}' "$info")
            # Linux arm64 O_DIRECT is octal 0200000. Require O_RDONLY too.
            [ "$((flags & 0200003))" -eq "$((0200000))" ] || return 1
            echo "fd=matched part=179:8 fs=ext4 flags=$flags"
            return 0
        done
    done
    return 1
}
if [ "$kind" = emmc ]; then
    partition_stats before >"$out/io"
    observe_fd >"$out/fd" &
    observer=$!
fi
if [ "$kind" = net-frame ] && [ "${A1_PEER:-0}" = 1 ]; then
    if [ "${A1_WIRE:-0}" = 1 ]; then
        timeout -k 1 158 ./volume/wire-peer.elf "$out" >"$out/peer" &
    elif [ "$rx" = none ]; then
        timeout -k 1 145 ./volume/frame-peer.elf "$out/wire" >"$out/peer" &
    else
        timeout -k 1 158 ./volume/net-peer.elf "$out/wire" "$rx" >"$out/peer" &
    fi
    peer=$!
fi
wire_queues() {
    node=/machine/peripheral/a1wire/virtio-backend
    echo '{"execute":"x-query-virtio-status","arguments":{"path":"'$node'"},"id":"'$1'dev"}'
    for q in 0 1; do
        echo '{"execute":"x-query-virtio-queue-status","arguments":{"path":"'$node'","queue":'$q'},"id":"'$1$q'"}'
    done
}
feed_input() {
    if [ "${A1_WIRE:-0}" = 1 ]; then
        echo '{"execute":"qmp_capabilities","id":"caps"}'
        i=0
        until grep -q 'disk1s1 mount-complete volume ramdisk' "$out/guest.serial" 2>/dev/null; do
            i=$((i+1))
            [ "$i" -lt 110 ] || return 1
            sleep 1
        done
        wire_queues before
        i=0
        until grep -q '^closed=udp' "$out/ingress" 2>/dev/null; do
            i=$((i+1))
            [ "$i" -lt 90 ] || return 1
            sleep 1
        done
        sleep 1
        wire_queues after
        sleep 30
        wire_queues late
        return
    fi
    case "$endpoint" in
        usb|mouse|tablet) sh ./apfs-input.sh "$endpoint" "$out" ;;
    esac
}
view_mount() {
    i=0
    while [ "$i" -lt 125 ]; do
        if [ -s "$out/guest.serial" ] && grep -q 'disk1s1 mount-complete volume ramdisk' "$out/guest.serial"; then
            test -s "$out/qemu.pid"
            echo "mount_seen_s=$i"
            XDG_RUNTIME_DIR=/var/run WAYLAND_DISPLAY=wayland-0 timeout -k 3 24 \
                ./bootview.elf view DSI-1 "$out/ram" - "$out/guest.serial" portrait || return 2
            test -s "$out/qemu.pid"
            return
        fi
        sleep 1
        i=$((i+1))
    done
    return 1
}
if [ "$panel" = 1 ]; then
    view_mount >"$out/panel.log" 2>&1 &
    viewer=$!
fi
ulimit -f 32000
(
    rc=0
    feed_input | LD_LIBRARY_PATH="$PWD/usb-run" timeout -k 2 180 "$exe" \
        -machine "$machine" \
        -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
        -accel tcg,thread=single -m 1792M -smp 1 -nodefaults -nographic -no-reboot \
        -nic none -monitor none -pidfile "$out/qemu.pid" -serial "file:$out/guest.serial" \
        -device "loader,file=$fw,addr=0x40200000,cpu-num=0,force-raw=on" \
        -device loader,file=guest/KernelCache.raw,addr=0x63004000,force-raw=on \
        -device "loader,file=$tree,addr=0x68000000,force-raw=on" \
        -device "loader,file=$args,addr=0x68040000,force-raw=on" \
        -rtc "base=$utc,clock=vm" -d int -trace events=volume/events "$@" >"$out/qmp" || rc=$?
    echo "$rc" >"$out/status"
) 2>&1 | LC_ALL=C awk -v tracefile="$out/disk.trace" -v observe="${A1_PCI_OBSERVE:-0}" -v report="$out/pci" '
BEGIN {t=systime(); nextrow=30; netfile=report ".api"}
/^A1ROOT / {print $0 >>netfile; fflush(netfile)}
/^A1FLOW / {print $0 >>(netfile ".flow"); fflush(netfile ".flow")}
/^A1RX |^A1HID |^A1NET |^A1PAIR |^A1API (init |done |[0-9]+ service(_ptr)? AppleAPFSContainer$)/ {
    print $0 >>netfile
    fflush(netfile)
}
function stats() {
    printf "elapsed=%d boot=%d kernel=%d user=%d back=%d svc=%d reads=%d writes=%d\n",
        systime()-t,boot,kernel,user,back,svc,nr,nw
    fflush()
}
/^pci_cfg_read .* 00:02.0 / {
    cfg++
    if ($4~/^@0x[0-9a-f]+$/ && $6~/^0x[0-9a-f]+$/) {
        where=$4 " " $6
        hist[where]++
    }
    if ($4=="@0x0" && $6~/^0x[0-9a-f]+$/ && length($6)>length(id)) id=$6
}
/^memory_region_ops_read .* name .*operational/ {xhci++}
/^memory_region_ops_read .* name .*virtio-pci-(common|isr|device|notify)-/ {vr++}
/^memory_region_ops_write .* name .*virtio-pci-(common|isr|device|notify)-/ {vw++}
/^memory_region_ops_(read|write) .* name .*gicv2m/ {
    if ($7=="0x8020008" || $7=="0x8020040") {
        print $1,$7,$9,$11 >>tracefile
        fflush(tracefile)
    }
}
/^(virtio_|virtqueue_|scsi_disk_|usb_xhci_|input_event_|pl031_read |pci_cfg_write )/ {
    if ($0 ~ /^scsi_disk_dma_command_READ|^virtio_blk_handle_read/) nr++
    if ($0 ~ /^scsi_disk_dma_command_WRITE|^virtio_blk_handle_write/) nw++
    if ($0 ~ /^(virtio_|virtqueue_)/) gsub(/0x[0-9a-fA-F]+/,"<ptr>")
    print $0 >>tracefile
    fflush(tracefile)
}
/^Exception return from AArch64 EL2 to AArch64 EL1 PC / {boot++}
/^Exception return from AArch64 EL1 to AArch64 EL1 PC / {kernel++}
/^Exception return from AArch64 EL1 to AArch64 EL0 PC / {user++}
/^Taking exception / {call=($0 ~ /\[SVC\]/)}
/^\.\.\.from EL0 to EL1/ {back++; if (call) svc++; call=0}
systime()-t>=nextrow {stats(); nextrow+=30}
END {
    stats()
    if (observe) printf "id=%s cfg=%d xhci=%d mmio_r=%d mmio_w=%d\n",id,cfg,xhci,vr,vw >report
    if (observe) for (where in hist) if (hist[where]>1000) print hist[where],where > (report ".hot")
}' >"$out/counts"
if [ "$panel" = 1 ]; then
    wait "$viewer"
fi
if [ "$kind" = net-frame ] && [ "${A1_PEER:-0}" = 1 ]; then
    wait "$peer"
    test ! -S "$out/wire" || rm -f "$out/wire"
fi
if [ "$kind" = emmc ]; then
    partition_stats after >>"$out/io"
    wait "$observer" || { echo "Missing read-only direct I/O evidence"; exit 3; }
fi
check_disk
sha256sum -c recovery.sha >/dev/null
echo verified >"$out/integrity"
cat "$out/settings" "$out/counts"
echo "exit=$(cat "$out/status")"
test -s "$out/guest.serial"
test -s "$out/disk.trace"
grep -q 'Darwin Kernel Version 27.2.0:' "$out/guest.serial"
test "$(cat "$out/status")" = 124
if grep -q 'panic(' "$out/guest.serial"; then exit 1; fi
case "$kind" in
    emmc|usb|usb-alt|usb-frame|net-frame|xhci-frame)
        if [ "$root" = disk1s1 ]; then
            grep -q 'BSD root: disk1s1' "$out/guest.serial"
            grep -q 'disk1s1 mount-complete volume ramdisk' "$out/guest.serial"
            tail -1 "$out/counts" | grep -Eq ' reads=[1-9][0-9]* writes=0$'
        fi ;;
esac
