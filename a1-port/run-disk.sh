#!/bin/bash
# SPDX-License-Identifier: MIT
# Compare two independent RAM copies. Never pass the source or a block node to QEMU.
set -euo pipefail
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$#" = 3
fs=$1
mode=$2
utc=$3
case $mode in ro) ro=on ;; rw) ro=off ;; *) exit 2 ;; esac
case $fs in
    apfs) args=volume/msi.args; size=375390208
        expected=4fbcfe0b8c4b556617eb7a573d3ec277f70ec4f6395e9cb06b78a7e2fe7b133b ;;
    hfs) args=hfs-msi.args; size=33554432
        expected=54077f0fe90dbc1c81090b95adcc4fa78d67e1443188d20858decd338f1093f2 ;;
    *) exit 2 ;;
esac
echo "$utc" | grep -Eq '^20[0-9]{2}-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]$'
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test "$(stat -c %u:%a .)" = 0:700
for d in . volume guest usb-run storage recovery; do
    test ! -L "$d"
    test "$(stat -f -c %T "$d")" = tmpfs
done
test "$(df -k . | awk 'END {print $4}')" -gt 1048576
test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -gt 3145728
sha256sum -c disk.sha >/dev/null
unset A1_LAB_DEVICE
panel=${A1_PANEL:-off}
backend=
viewer=
peer=
slot=2
observe=()
case ${A1_SCHED:-0} in
    0) ;;
    1)
        test "$mode" = ro
        test ! -L sched.map && test ! -L sched.so || exit 2
        sha256sum -c sched.sha >/dev/null
        observe=(-plugin ./sched.so,mode=mount) ;;
    origin)
        test "$mode:$panel" = ro:off
        test ! -L origin.map && test ! -L sched.map && test ! -L origin.so || exit 2
        sha256sum -c origin.sha >/dev/null
        observe=(-plugin ./origin.so,mode=mount) ;;
    *) exit 2 ;;
esac
rx=${A1_PANEL_RX:-off}
dram=${A1_DRAM:-default}
tree=volume/msi.adt
loader=volume/msi.bin
kernel_pa=0x63004000
tree_pa=0x68000000
args_pa=0x68040000
ram=1792
layout=highmem=off
file_kib=524288
case "$dram" in
    default) ;;
    1g|4g|upper)
        test "$fs:$mode:$panel:$rx:${A1_SCHED:-0}" = apfs:ro:off:off:0
        test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -gt 6291456
        if pidof input-qemu >/dev/null; then exit 3; fi
        for f in high.adt high.args residency.elf high.sha; do
            test -f "$f" && test ! -L "$f" || exit 2
        done
        sha256sum -c high.sha >/dev/null
        if [ "$dram" = 4g ]; then args=high.args; tree=high.adt; fi
        if [ "$dram" = upper ]; then
            for f in upper.adt upper.args upper.bin upper.sha; do
                test -f "$f" && test ! -L "$f" || exit 2
            done
            sha256sum -c upper.sha >/dev/null
            loader=upper.bin; tree=upper.adt; args=upper.args
            kernel_pa=0x123004000; tree_pa=0x128000000; args_pa=0x128040000
        fi
        ram=4672
        file_kib=5242880 # allow ftruncate of the sealed RAM memfd
        layout=highmem=on,highmem-mmio=off,highmem-ecam=off,highmem-redists=off
        backend=,memory-backend=ram0
        observe+=(-object memory-backend-memfd,id=ram0,size=4672M,share=on,seal=on,dump=off)
        ;;
    *) exit 2 ;;
esac
case "$rx" in
    off) out=$(mktemp -d ./disk.XXXXXX) ;;
    cycle)
        case "$panel" in normal|ready) ;; *) exit 2 ;; esac
        test "$fs:$mode:${A1_SCHED:-0}" = apfs:ro:1
        test -x volume/net-peer.elf && test ! -L volume/net-peer.elf || exit 2
        test ! -L volume/net.so
        sha256sum -c net.sha >/dev/null
        slot=3
        out=$(mktemp -d ./vol.XXXXXX) ;;
    *) exit 2 ;;
esac
echo "result=$out"
relative=$out
out=$(realpath "$out")
img="$out/copy.raw"
qmp="$out/qmp"
vm=
counter=
cleanup() {
    if [ -n "$peer" ]; then
        kill -TERM "$peer" 2>/dev/null || :
        wait "$peer" || :
    fi
    if [ -n "$vm" ]; then
        kill -TERM "$vm" 2>/dev/null || :
        wait "$vm" || :
    fi
    if [ -n "$counter" ]; then wait "$counter" || :; fi
    if [ -n "$viewer" ]; then
        kill -TERM "$viewer" 2>/dev/null || :
        wait "$viewer" || :
    fi
    rm -f "$img" "$out/cmd" "$out/trace" "$out/pid" "$out/ram" "$out/control" "$out/wire"
}
trap cleanup EXIT
trap 'exit 130' HUP INT TERM
case $fs in
    apfs) cat volume/front-512 recovery/restore.img volume/back-512 >"$img" ;;
    hfs) cat storage/empty.img >"$img" ;;
esac
if [ "$mode" = ro ]; then chmod 400 "$img"; fi
test "$(stat -c %u:%h:%s:%F "$img")" = "0:1:$size:regular file"
test "$(sha256sum "$img" | cut -d' ' -f1)" = "$expected"
echo "fs=$fs mode=$mode size=$size" >"$out/report"
printf '%s\n' virtio_blk_handle_read virtio_blk_handle_write virtio_blk_req_complete >"$out/events"
case "$panel" in
    off) ;;
    normal|early|ready)
        test "$fs:$mode:${A1_SCHED:-0}" = apfs:ro:1
        test "$(df -k . | awk 'END {print $4}')" -gt 2031616
        test -S /var/run/wayland-0
        test "$(cat /sys/class/drm/card*-DSI-1/status)" = connected
        sha256sum -c panel-test.sha >/dev/null
        display=./gpu.elf
        if [ "$panel" != normal ]; then args=panel-test.args; fi
        if [ "$panel" = ready ]; then display=./usb-panel.elf; fi
        test -x "$display"
        sha256sum "$args" >"$out/args.sha"
        sha256sum "$display" >"$out/viewer.sha"
        printf '%s\n' "$panel" >"$out/panel-mode"
        truncate -s 1879048192 "$out/ram"
        backend=,memory-backend=ram0
        observe+=(-object "memory-backend-file,id=ram0,size=1792M,mem-path=$out/ram,share=on"
                  -qmp "unix:$out/control,server=on,wait=off" -plugin ./touch/hid.so
                  -device usb-kbd,bus=xhci.0,port=2 -device usb-tablet,bus=xhci.0,port=3)
        printf '%s\n' input_event_key_qcode input_event_btn input_event_abs input_event_rel \
            input_event_sync usb_xhci_slot_address usb_xhci_ep_enable usb_xhci_xfer_success \
            usb_xhci_queue_event pl031_read >>"$out/events" ;;
    *) exit 2 ;;
esac
if [ "$rx" != off ]; then
    echo "$rx" >"$out/rx"
    printf '%s\n' virtqueue_pop virtqueue_fill virtqueue_flush >>"$out/events"
    observe+=(-netdev "stream,id=a1nic,server=on,addr.type=unix,addr.path=$relative/wire"
        -device virtio-net-pci-non-transitional,id=a1wire,netdev=a1nic,bus=pcie.0,addr=2,romfile=,mac=02:35:76:00:00:01,x-a1-order=on,rx_queue_size=256,packed=off
        -object "filter-dump,id=onlylocal,netdev=a1nic,file=$out/local.pcap"
        -plugin ./volume/net.so)
fi
mkfifo "$out/cmd" "$out/trace"
ulimit -f "$file_kib"
LC_ALL=C awk -v api="$out/api" -v io="$out/io" -v sched="$out/sched" '
/^A1ROOT / {print $0 >api; fflush(api)}
/^A1SCHED / {print $0 >sched; fflush(sched)}
/^A1ORIGIN / {print $0 > (api ".origin"); fflush(api ".origin")}
/^(A1NET |A1RX |virtqueue_)/ {
    gsub(/0x[0-9a-fA-F]+/,"<ptr>")
    print $0 > (api ".net"); fflush(api ".net")
}
/^(A1HID |input_event_|usb_xhci_|pl031_read )/ {print $0 > (api ".hid"); fflush(api ".hid")}
/^virtio_blk_handle_(read|write) / {
    if ($6!="sector" || $8!="nsectors") bad++
    print ($1=="virtio_blk_handle_read"?"R":"W"),$7,$9 >io
    fflush(io)
}
/^virtio_blk_req_complete / {done++; if ($NF!=0) errors++}
/^Exception return from AArch64 EL2 to AArch64 EL1 PC / {boot++}
/^Exception return from AArch64 EL1 to AArch64 EL1 PC / {kern++}
/^Exception return from AArch64 EL1 to AArch64 EL0 PC / {user++}
/^Taking exception / {svc=($0 ~ /\[SVC\]/)}
/^\.\.\.from EL0 to EL1/ {back++; if (svc) calls++; svc=0}
END {
    printf "done=%d errors=%d bad=%d boot=%d kern=%d user=%d back=%d svc=%d\n",
        done,errors,bad,boot,kern,user,back,calls
}' <"$out/trace" >"$out/counts" &
counter=$!
exec 3<>"$out/cmd"
export HOME="$out" TMPDIR="$out"
LD_LIBRARY_PATH=./usb-run timeout -k 3 155 ./volume/input-qemu \
    -machine "virt,virtualization=on,gic-version=3,$layout,msi=gicv2m$backend" \
    -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
    -accel tcg,thread=single -m "${ram}M" -smp 1 -nodefaults -nographic -no-reboot \
    -S -nic none -monitor none -qmp stdio -pidfile "$out/pid" -serial "file:$out/serial" \
    -device "loader,file=$loader,addr=0x40200000,cpu-num=0,force-raw=on" \
    -device "loader,file=guest/KernelCache.raw,addr=$kernel_pa,force-raw=on" \
    -device "loader,file=$tree,addr=$tree_pa,force-raw=on" \
    -device "loader,file=$args,addr=$args_pa,force-raw=on" \
    -rtc "base=$utc,clock=vm" -global arm-gicv2m.x-apple-frame=on \
    -drive "if=none,id=drive0,file=$img,format=raw,readonly=$ro" \
    -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,conditional-intr-mapping=on,msi=off,msix=off \
    -device "vmapple-virtio-blk-pci,id=a1disk,bus=pcie.0,addr=$slot,drive=drive0,variant=root,disable-legacy=on,logical_block_size=512,physical_block_size=512,x-a1-order=on" \
    -trace "events=$out/events" -d int -plugin ./root.so "${observe[@]}" <"$out/cmd" 3>&- >"$qmp" 2>"$out/trace" &
vm=$!
q() {
    local id=$1 req=$2 a=${3:-} i
    if [ "$req" = x-query-virtio-status ] && [ -z "$a" ]; then
        a=',"arguments":{"path":"/machine/peripheral/a1disk/virtio-backend"}'
    fi
    printf '{"execute":"%s","id":"%s"%s}\n' "$req" "$id" "$a" >&3
    for ((i=0; i<80; i++)); do
        if grep -Fq "\"id\": \"$id\"" "$qmp" 2>/dev/null; then
            if grep -q '"error":' "$qmp"; then return 1; fi
            return 0
        fi
        sleep 0.1
    done
    return 1
}
queues() {
    local node=/machine/peripheral/a1wire/virtio-backend i
    q "${1}dev" x-query-virtio-status ',"arguments":{"path":"'"$node"'"}'
    for i in 0 1; do
        q "${1}$i" x-query-virtio-queue-status ',"arguments":{"path":"'"$node"'","queue":'"$i"'}'
    done
}
capture_state() {
    local file="$out/local.pcap"
    printf '%s %s %s\n' "$1" "$(stat -c %s "$file")" "$(sha256sum "$file" | cut -d' ' -f1)" >>"$out/capture"
}
q caps qmp_capabilities
q ready query-status
q disk query-block
q before query-blockstats
q offered x-query-virtio-status
pid=$(cat "$out/pid")
test "$(readlink /proc/"$pid"/exe)" = "$PWD/volume/input-qemu"
cap=$(awk '/^Max file size/ {print $4}' "/proc/$pid/limits")
test "$cap" -ge "$size"
echo "file_limit=$cap" >>"$out/report"
fdcount=0
for f in /proc/"$pid"/fd/*; do
    if [ "$(readlink "$f")" = "$img" ]; then
        test "$(stat -Lc %d:%i "$f")" = "$(stat -c %d:%i "$img")"
        flags=$(awk '$1=="flags:"{print $2}' "/proc/$pid/fdinfo/${f##*/}")
        access=$((flags & 3))
        if [ "$mode" = rw ]; then test "$access" = 2; else test "$access" = 0; fi
        echo "fd=$access tmpfs=1 isolated_copy=1" >>"$out/report"
        fdcount=$((fdcount+1))
    fi
done
test "$fdcount" = 1
residency() {
    local f n=0
    test "$(readlink /proc/"$pid"/exe)" = "$PWD/volume/input-qemu"
    for f in /proc/"$pid"/fd/*; do
        if [ "$(readlink "$f")" = '/memfd:memory-backend-memfd (deleted)' ]; then
            ./residency.elf "$f" >>"$out/pages"
            n=$((n+1))
        fi
    done
    test "$n" = 1
}
if [ "$dram" != default ]; then
    sha256sum "$tree" "$args" >"$out/profile"
    q memory query-memory-size-summary
    residency
fi
q go cont
q live query-status
if [ "$rx" != off ]; then
    timeout -k 1 145 ./volume/net-peer.elf "$relative/wire" "$rx" 3>&- >"$out/peer" &
    peer=$!
fi
if [ "$panel" != off ]; then
    XDG_RUNTIME_DIR=/var/run WAYLAND_DISPLAY=wayland-0 timeout -k 3 110 \
        "$display" scripted DSI-1 "$out/ram" "$out/control" "$out/serial" portrait \
        3>&- </dev/null >"$out/panel" 2>&1 &
    viewer=$!
fi
if [ "$rx" != off ]; then
    sleep 80
    queues before
    sleep 15
    queues after
    sleep 25
    capture_state running
else
    sleep 120
fi
q pause stop
q stopped query-status
if [ "$dram" != default ]; then
    residency
    q ring x-query-virtio-queue-status ',"arguments":{"path":"/machine/peripheral/a1disk/virtio-backend","queue":0}'
fi
if [ "$rx" != off ]; then
    queues late
    capture_state paused
fi
q device x-query-virtio-status
q after query-blockstats
q quit quit
exec 3>&-
wait "$vm"
vm=
wait "$counter"
counter=
if [ "$dram" != default ]; then
    sha256sum -c high.sha >/dev/null
    if [ "$dram" = upper ]; then sha256sum -c upper.sha >/dev/null; fi
    awk -v mem="$out/queries" '/"id": "(memory|ring)"/ {print >mem; next} {print}' "$qmp" >"$out/base"
    mv "$out/base" "$qmp"
    grep -Eo 'vm_page_bootstrap: [0-9]+ free pages, [0-9]+ wired pages' "$out/serial" >"$out/bootstrap"
fi
if [ -n "$peer" ]; then
    capture_state exited
    wait "$peer"
    peer=
    sha256sum -c net.sha >/dev/null
    # Keep the entire exchange private. Separate network and disk replies
    # for the existing validators, retaining the QMP header in both.
    mv "$qmp" "$out/qmp.full"
    awk -v net="$out/qmp.net" -v disk="$qmp" '
    /"event": "NETDEV_STREAM_CONNECTED"/ {next}
    /"id": "(before|after|late)(dev|0|1)"/ {print >net; next}
    NR==1 || /"id": "caps"/ {print >net}
    {print >disk}' "$out/qmp.full"
fi
if [ -n "$viewer" ]; then
    rc=0
    wait "$viewer" || rc=$?
    viewer=
    echo "$rc" >"$out/view-status"
    sha256sum -c panel-test.sha >/dev/null
    rm -f "$out/ram" "$out/control"
    test "$rc" = 0
fi
after=$(sha256sum "$img" | cut -d' ' -f1)
if [ "$expected" = "$after" ]; then changed=0; else changed=1; fi
test "$(stat -c %u:%h:%s "$img")" = "0:1:$size"
rm "$img"
sha256sum -c disk.sha >/dev/null
if [ "${A1_SCHED:-0}" = 1 ]; then
    sha256sum -c sched.sha >/dev/null
    grep '^A1SCHED end ' "$out/sched"
elif [ "${A1_SCHED:-0}" = origin ]; then
    sha256sum -c origin.sha >/dev/null
    grep '^A1SCHED end ' "$out/sched"
    grep '^A1ORIGIN end ' "$out/api.origin"
fi
echo "changed=$changed original=verified removed=1" >>"$out/report"
grep -q 'Darwin Kernel Version 27.2.0:' "$out/serial"
if grep -Eq 'panic\(|^\[VIRT\] (unsupported|stop)' "$out/serial"; then exit 1; fi
if [ "$fs" = apfs ]; then
    grep -q 'BSD root: disk1s1' "$out/serial"
    grep -q 'disk1s1 mount-complete volume ramdisk' "$out/serial"
    echo 'root=disk1s1 volume=ramdisk panic=0' >>"$out/report"
else
    grep -q 'BSD root: disk0s1' "$out/serial"
    grep -q 'hfs: mounted A1EMPTY' "$out/serial"
    echo 'root=disk0s1 volume=A1EMPTY panic=0' >>"$out/report"
fi
cat "$out/report" "$out/counts"
echo complete
