#!/bin/bash
# SPDX-License-Identifier: MIT
# Private QMP pipes only. No host input, block device, display or network.
set -euo pipefail
cd "$(dirname "$0")"
umask 077
ulimit -c 0
test "$#" = 2
mode=$1
utc=$2
echo "$utc" | grep -Eq '^20[0-9]{2}-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]$'
boot=()
args=select/panel.args
case "$mode" in
    cold) boot=(-device usb-kbd,id=k1,bus=xhci.0,port=2 -device usb-tablet,id=t1,bus=xhci.0,port=3) ;;
    late) ;;
    normal) args=select/match.args ;;
    *) exit 2 ;;
esac
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test "$(id -u)" = 0
test "$(stat -c %u:%a:%F .)" = 0:700:directory
test "$(stat -f -c %T .)" = tmpfs
test "$(df -k . | awk 'END{print $4}')" -gt 786432
test "$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)" -gt 6291456
if pidof input-qemu index-qemu >/dev/null; then exit 3; fi
for f in $(awk '{print $2}' hotplug.sha); do
    test -f "$f" && test "$(readlink -f "$f")" = "$PWD/$f" || exit 1
    test "$(stat -f -c %T "$f")" = tmpfs
done
sha256sum -c hotplug.sha >/dev/null
out=$(mktemp -d ./plug.XXXXXX)
echo "result=$out"
export HOME="$PWD/$out" TMPDIR="$PWD/$out" LC_ALL=C
unset A1_LAB_DEVICE
vm=
reader=
record() { printf '%s\n' "$*" >>"$out/report"; }
cleanup() {
    if [ -n "$vm" ]; then kill -TERM "$vm" 2>/dev/null || :; wait "$vm" || :; fi
    if [ -n "$reader" ]; then kill -TERM "$reader" 2>/dev/null || :; wait "$reader" || :; fi
    rm -f "$out"/{root.img,qin,qout,pid,serial,io,events}
    record cleanup=removed
}
trap cleanup EXIT
trap 'exit 130' HUP INT TERM
record "mode=$mode"
cat volume/front-512 recovery/restore.img volume/back-512 >"$out/root.img"
chmod 400 "$out/root.img"
disk=4fbcfe0b8c4b556617eb7a573d3ec277f70ec4f6395e9cb06b78a7e2fe7b133b
test "$(sha256sum "$out/root.img" | cut -d' ' -f1)" = "$disk"
printf '%s\n' input_event_key_qcode input_event_abs input_event_btn input_event_sync \
    usb_xhci_slot_address usb_xhci_slot_disable usb_xhci_ep_enable \
    virtio_blk_handle_write virtio_blk_handle_read virtio_blk_rw_complete >"$out/events"
mkfifo "$out/qin" "$out/qout" "$out/io"
ulimit -f 16384
awk '
/^virtio_blk_handle_read / {reads++; bytes+=512*$NF}
/^virtio_blk_handle_write / {writes++}
/^virtio_blk_rw_complete / {rw++; if ($NF!=0) errors++}
/^Exception return from AArch64 EL2 to AArch64 EL1 PC / {boot++}
/^Exception return from AArch64 EL1 to AArch64 EL1 PC / {kernel++}
/^Exception return from AArch64 EL1 to AArch64 EL0 PC / {user++}
/^Taking exception / {call=($0 ~ /\[SVC\]/)}
/^\.\.\.from EL0 to EL1/ {back++; if (call) svc++; call=0}
/^A1HID init / {init++}
/^A1HID [0-9]+ / {hits++}
/^A1HID done count=/ {end++; split($3,c,"=")}
/^usb_xhci_slot_address / {active[$3+0]=1}
/^usb_xhci_slot_disable / {
    slot=$3+0
    if (!(slot in active)) {unused++; next}
    delete active[slot]
}
/^A1HID [0-9]+ (send_key_full|send_absolute|dispatch_driver|dispatch_service)$/ ||
/^usb_xhci_(slot_address|slot_disable|ep_enable) / ||
/^input_event_/ {print; fflush()}
END {
    printf "reads=%d bytes=%d writes=%d rw=%d errors=%d\n",reads,bytes,writes,rw,errors
    printf "boot=%d kernel=%d user=%d back=%d svc=%d\n",boot,kernel,user,back,svc
    printf "init=%d hits=%d end=%d counted=%d unused=%d\n",init,hits,end,c[2],unused
}' <"$out/io" >"$out/trace" &
reader=$!
LD_LIBRARY_PATH=./usb-run timeout -k 3 210 ./volume/input-qemu \
    -machine virt,virtualization=on,gic-version=3,highmem=on,highmem-mmio=off,highmem-ecam=off,highmem-redists=off,msi=gicv2m \
    -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
    -accel tcg,thread=single -m 4672M -smp 1 -nodefaults -nographic -no-reboot -nic none -monitor none \
    -pidfile "$out/pid" -serial "file:$out/serial" -plugin ./touch/hid.so -qmp stdio \
    -device loader,file=select.bin,addr=0x40200000,cpu-num=0,force-raw=on \
    -device loader,file=guest/KernelCache.raw,addr=0x63004000,force-raw=on \
    -device loader,file=select/match.adt,addr=0x68000000,force-raw=on \
    -device "loader,file=$args,addr=0x68040000,force-raw=on" \
    -rtc "base=$utc,clock=vm" -global arm-gicv2m.x-apple-frame=on \
    -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,conditional-intr-mapping=on,msi=off,msix=off \
    "${boot[@]}" -drive "if=none,id=root,file=$out/root.img,format=raw,readonly=on" \
    -device vmapple-virtio-blk-pci,bus=pcie.0,addr=2,drive=root,variant=root,disable-legacy=on,logical_block_size=512,physical_block_size=512,x-a1-order=on \
    -trace "events=$out/events" -d int <"$out/qin" >"$out/qout" 2>"$out/io" &
vm=$!
exec 3>"$out/qin" 4<"$out/qout"
IFS= read -rt 15 line <&4
[[ $line == '{"QMP":'* ]]
# Accept the response and the device deletion event in either order.
qmp() {
    local id=$1 command=$2 arg=$3 gone=${4:-} line reply=0 event=0
    printf '{"execute":"%s","arguments":{%s},"id":"%s"}\n' "$command" "$arg" "$id" >&3
    while (( !reply || !event )); do
        IFS= read -rt 10 line <&4
        line=${line// /}
        case "$line" in
            *'"error":'*|*'"DEVICE_UNPLUG_GUEST_ERROR"'*) return 1 ;;
            *'"event":"DEVICE_DELETED"'*)
                test -n "$gone" && [[ $line == *"\"device\":\"$gone\""* ]] || return 1
                event=1 ;;
            *'"event":'*) continue ;;
            *'"return":{}'*)
                [[ $line == *"\"id\":\"$id\""* ]]
                reply=1 ;;
            *) return 1 ;;
        esac
        if [ -z "$gone" ]; then event=1; fi
    done
    record "ok=$id"
}
qmp caps qmp_capabilities ''
pid=$(cat "$out/pid")
[[ $pid =~ ^[1-9][0-9]*$ ]]
test "$(readlink "/proc/$pid/exe")" = "$PWD/volume/input-qemu"
test "$(awk '/^PPid:/{print $2}' "/proc/$pid/status")" = "$vm"
count() { grep -cE "$1" "$out/$2" || test "$?" = 1; }
observe() {
    local file=$1 pattern=$2 expected=$3 seconds=$4
    for ((i=0;i<seconds;i++)); do
        kill -0 "$vm"
        if [ "$(count "$pattern" "$file")" = "$expected" ]; then return 0; fi
        sleep 1
    done
    return 1
}
opens='IOUSBHostHIDDevice.*open by IOHIDEventDriver:'
observe serial 'disk1s1 mount-complete volume ramdisk' 1 110
record "mounted=1 starts=$(count '^usb_xhci_slot_address ' trace)"
add() {
    qmp "add-$1" device_add "\"driver\":\"usb-$2\",\"id\":\"$1\",\"bus\":\"xhci.0\",\"port\":\"$3\""
}
remove() { qmp "gone-$1" device_del "\"id\":\"$1\"" "$1"; }
send() {
    qmp "$round-$1" input-send-event "\"events\":[$2]"
    sent=$((sent+1))
    observe trace ' dispatch_service$' "$sent" 6
}
sent=0
for round in 1 2; do
    if [ "$round" = 2 ]; then
        add t2 tablet 3
        add k2 kbd 2
    elif [ "$mode" != cold ]; then
        add k1 kbd 2
        add t1 tablet 3
    fi
    if ! observe serial "$opens" "$((round*2))" 25; then
        record "timeout=$round opens=$(count "$opens" serial)"
        break
    fi
    record "round=$round opens=$(count "$opens" serial)"
    sleep 1
    send down '{"type":"key","data":{"down":true,"key":{"type":"qcode","data":"shift"}}}'
    send up '{"type":"key","data":{"down":false,"key":{"type":"qcode","data":"shift"}}}'
    send press '{"type":"abs","data":{"axis":"x","value":8192}},{"type":"abs","data":{"axis":"y","value":9216}},{"type":"btn","data":{"button":"left","down":true}}'
    send move '{"type":"abs","data":{"axis":"x","value":24576}},{"type":"abs","data":{"axis":"y","value":22528}}'
    send release '{"type":"btn","data":{"button":"left","down":false}}'
    if [ "$round" = 1 ]; then
        remove k1
        remove t1
        observe trace '^usb_xhci_slot_disable ' 2 15
        record detached=2
    fi
done
sleep 2
qmp quit quit ''
exec 3>&- 4<&-
wait "$vm"
vm=
wait "$reader"
reader=
awk '
/Darwin Kernel Version 27\.2\.0/ {darwin++}
/^vm_page_bootstrap: [0-9]+ free pages, [0-9]+ wired pages/ {pages=$2+$5}
/Waiting on .*IOMedia/ {media++}
/IOPropertyMatch.*UUID/ {property++}
/BSD root: disk1s1/ {roots++}
/disk1s1 mount-complete volume ramdisk/ {mounts++}
/panic\(/ {panic++}
/matching deferred by IOUSBHostHIDDevice/ {deferred++}
/IOUSBHostHIDDevice.*open by IOHIDEventDriver:/ {opened++}
END {
    printf "darwin=%d pages=%d media=%d property=%d roots=%d mounts=%d panic=%d deferred=%d opens=%d\n",
        darwin,pages,media,property,roots,mounts,panic,deferred,opened
}' "$out/serial" >>"$out/report"
test "$(sha256sum "$out/root.img" | cut -d' ' -f1)" = "$disk"
sha256sum -c hotplug.sha >/dev/null
record "sent=$sent exit=0 inputs=verified"
