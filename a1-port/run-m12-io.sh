#!/bin/sh
# SPDX-License-Identifier: MIT
# Standalone local-session.sh for isolated VirtIO diagnostics (21G115).
# Called directly for preflight and through offline.elf for execution.
set -eu
umask 077
ulimit -c 0
test "$(id -u)" = 0 && test "$(stat -c %u:%a .)" = 0:700 || exit 2
test "$(stat -f -c %T .)" = tmpfs
test "$(pwd -P)" = "$PWD"
test "$(basename "$PWD")" = m12
test "$(cat ../port)" = A1-COM8-LIVE
filecheck() {
    test -f "$1" && test ! -L "$1" && test "$(sha256sum "$1"|cut -d' ' -f1)" = "$2"
}
if test "$1" != scripted; then
    test "$#" = 2
    case "$1" in probe|net-hid|events|burst|audio|combo|late|spaced) ;; *) exit 2 ;; esac
    echo "$2" | grep -Eq '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}$'
    filecheck ../offline.elf f7b5d811428317278b4c25b0dbcfef7226db3749ea97ca04fbc5559e2134e4dc
    filecheck ../usb-run/SHA256SUMS 0681cfecb76a9c236b256b97c98fc82a4905e58b2bea44e61f88c9c36affcaf8
    (cd ../usb-run && sha256sum -c SHA256SUMS >/dev/null)
    mkdir active
    trap 'rm -f active/mode active/time; rmdir active' EXIT
    echo "$1" >active/mode
    echo "$2" >active/time
    run=$(mktemp -d ./run.XXXXXX)
    echo "$run"
    rc=0
    ../offline.elf scripted </dev/null >"$run/trial" 2>"$run/err" || rc=$?
    cat "$run/trial"
    exit "$rc"
fi
test "$(readlink /proc/self/ns/net)" != "$(readlink /proc/1/ns/net)"
test "$(awk 'NR>2{print $1}' /proc/net/dev)" = lo:
test "$(awk '$1=="NoNewPrivs:" {print $2}' /proc/$$/status)" = 1
mode=$(cat active/mode)
utc=$(cat active/time)
case "$mode" in probe|net-hid|events|burst|audio|combo|late|spaced) ;; *) exit 2 ;; esac
filecheck ./m12-io-qemu c4cdeb1ae53ceda7a9291fba97448dd508766fb2e67aeed51abe8651acfa4df5
filecheck monterey.sha d0615e4366528c7aa10f68dfc787a001d50ef88342750bff4835b7a1e26cfbcb
for f in ctx.bin large.adt large.args KernelCache.raw recovery.tc restore.img paired.so; do
    filecheck "$f" "$(awk -v f="$f" '$2==f {print $1}' monterey.sha)"
done
out=$(mktemp -d ./test.XXXXXX)
echo "$out"
export HOME="$PWD/$out" TMPDIR="$PWD/$out"
ulimit -f 16384
mkfifo "$out/io" "$out/qmp"
exec 3<>"$out/qmp"
send() {
    printf '%s\n' "$1" >&3
}
peers='kbd ptr nic'
limit=148
spaced=0
if test "$mode" = spaced; then spaced=1; mode=late; fi
if test "$mode" = late; then mode=combo; limit=185; fi
nic_slot=4
if test "$mode" = combo; then nic_slot=5; fi
set --
case "$mode" in
    audio) ;;
    combo) set -- -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=4,conditional-intr-mapping=on,msi=off,msix=off ;;
    *) set -- -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,conditional-intr-mapping=on,msi=off,msix=off ;;
esac
if test "$mode" = audio || test "$mode" = combo; then
    peers="$peers snd"
    set -- "$@" -audiodev none,id=silent -device virtio-sound-pci,id=snd,audiodev=silent,bus=pcie.0,addr=1,disable-legacy=on,packed=off
fi
if test "$mode" = probe; then
    peers="$peers snd"
    set -- "$@" -audiodev none,id=silent -device virtio-sound-pci,id=snd,audiodev=silent,bus=pcie.0,addr=5,disable-legacy=on,packed=off
fi
snap() {
    for dev in $peers; do
        obj="/machine/peripheral/$dev/virtio-backend"
        printf '{"execute":"x-query-virtio-status","arguments":{"path":"%s"},"id":"%s-%s"}\n' "$obj" "$1" "$dev" >&3
        for q in 0 1; do
            printf '{"execute":"x-query-virtio-queue-status","arguments":{"path":"%s","queue":%d},"id":"%s-%s-%d"}\n' "$obj" "$q" "$1" "$dev" "$q" >&3
        done
    done
}
query() {
    for i in $(seq 1 120); do
        if grep -qs '"QMP"' "$out/stdout"; then break; fi
        test ! -e "$out/done" || exit 1
        sleep 0.1
    done
    send '{"execute":"qmp_capabilities","id":"caps"}'
    send '{"execute":"x-query-virtio","id":"list"}'
    snap initial
    for i in $(seq 1 100); do
        if test "$i" = 88; then snap mid; fi
        if grep -qs '^first-user$' "$out/counts"; then break; fi
        test ! -e "$out/done" || exit 1
        sleep 1
    done
    grep -qs '^first-user$' "$out/counts"
    echo "$i" >"$out/user-s"
    snap user
    if test "$limit" = 185; then
        for j in $(seq 1 78); do
            if grep -Fqs 'Successfully spawned restored_external' "$out/serial"; then break; fi
            test ! -e "$out/done" || exit 1
            sleep 1
        done
        grep -Fqs 'Successfully spawned restored_external' "$out/serial"
        echo "$j" >"$out/wait-s"
        snap service
    fi
    sleep 8
    if test "$mode" = events || test "$mode" = burst || test "$mode" = combo; then
        send '{"execute":"input-send-event","arguments":{"events":[{"type":"key","data":{"down":true,"key":{"type":"qcode","data":"shift"}}},{"type":"key","data":{"down":false,"key":{"type":"qcode","data":"shift"}}}]},"id":"shift"}'
        if test "$spaced" = 1; then sleep 0.5; fi
        send '{"execute":"input-send-event","arguments":{"events":[{"type":"rel","data":{"axis":"x","value":4}},{"type":"rel","data":{"axis":"y","value":-4}}]},"id":"pointer"}'
    fi
    sleep 3
    snap after
    if test "$mode" = burst || test "$mode" = combo; then
        for n in 2 3 4 5 6; do
            sleep 1
            send '{"execute":"input-send-event","arguments":{"events":[{"type":"key","data":{"down":true,"key":{"type":"qcode","data":"shift"}}},{"type":"key","data":{"down":false,"key":{"type":"qcode","data":"shift"}}}]},"id":"shift-'"$n"'"}'
            if test "$spaced" = 1; then sleep 0.5; fi
            send '{"execute":"input-send-event","arguments":{"events":[{"type":"rel","data":{"axis":"x","value":4}},{"type":"rel","data":{"axis":"y","value":-4}}]},"id":"pointer-'"$n"'"}'
        done
        sleep 2
        snap burst
    fi
    if test "$limit" = 185; then sleep 24; else sleep 42; fi
    snap late
}
query >"$out/query" 2>"$out/query-err" &
client=$!
awk '/^A1PAIR /{print;fflush()}
/^A1API /{if($3=="root_search" || $3=="root_node" || $3=="mount_change" || $4=="/sbin/launchd" || $4=="/usr/lib/dyld"){print;fflush()}}
/^Exception return from AArch64 EL2 to AArch64 EL1 PC / {boot++}
/^Exception return from AArch64 EL1 to AArch64 EL1 PC / {kernel++}
/^Exception return from AArch64 EL1 to AArch64 EL0 PC / {user++;if(user==1){print "first-user";fflush()}}
/^Taking exception / {call=($0 ~ /\[SVC\]/)}
/^\.\.\.from EL0 to EL1/ {back++; if (call) svc++; call=0}
/^pl031_read /{clock++}
/^scsi_disk_dma_command_READ /{rd++;bytes+=512*($NF+0)}
/^scsi_disk_dma_command_WRITE /{wr++}
/^gicv3_icc_iar1_read / {irqs[$NF]++}
/^virtio_snd_handle_/ {snd++}
/^virtio_set_status / {state[$NF+0]++}
/^virtqueue_pop / {pop++}
/^virtio_input_queue_full / {full++}
/^input_event_/ {events++}
/^m12-io-qemu: / {print;fflush()}
END {print "queue_full",full+0
     for (line in irqs) print "irq",line,irqs[line]
     print "audio",snd+0,"status15",state[15]+0,"pop",pop+0,"events",events+0
     print "boot",boot+0,"kernel",kernel+0,"user",user+0,"back",back+0,"svc",svc+0,"clock",clock+0;printf "rd %d bytes %.0f wr %d\n",rd+0,bytes+0,wr+0}' <"$out/io" >"$out/counts" &
reader=$!
rc=0
LD_LIBRARY_PATH=../usb-run timeout -k 3 "$limit" ./m12-io-qemu \
    -machine "virt,virtualization=on,gic-version=3,highmem=off,msi=gicv2m" \
    -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
    -accel tcg,thread=single -m 2816M -smp 1 -nodefaults -nographic -no-reboot -nic none -monitor none \
    -serial "file:$out/serial" \
    -device "loader,file=ctx.bin,addr=0x40200000,cpu-num=0,force-raw=on" \
    -device loader,file=KernelCache.raw,addr=0x63004000,force-raw=on \
    -device "loader,file=large.adt,addr=0x68000000,force-raw=on" \
    -device "loader,file=large.args,addr=0x68040000,force-raw=on" \
    -rtc "base=$utc,clock=vm" \
    -trace enable=pl031_read -trace enable=scsi_disk_dma_command_READ -trace enable=scsi_disk_dma_command_WRITE \
    -plugin ./paired.so -device loader,file=restore.img,addr=0x68400000,force-raw=on \
    -device loader,file=recovery.tc,addr=0x63000000,force-raw=on \
    -device virtio-keyboard-pci,id=kbd,bus=pcie.0,addr=2,disable-legacy=on,packed=off \
    -device virtio-mouse-pci,id=ptr,bus=pcie.0,addr=3,disable-legacy=on,packed=off \
    -netdev "stream,id=private,server=on,addr.type=unix,addr.path=$out/wire" \
    -device virtio-net-pci-non-transitional,id=nic,bus=pcie.0,addr="$nic_slot",netdev=private,romfile=,packed=off,mac=02:35:76:00:00:01 \
    "$@" \
    -trace enable=virtio_input_queue_full -trace enable=gicv3_icc_iar1_read -trace enable=virtio_set_status -trace enable=virtqueue_pop -trace 'enable=virtio_snd_handle_*' -trace 'enable=input_event_*' \
    -qmp stdio -d int <"$out/qmp" >"$out/stdout" 2>"$out/io" || rc=$?
touch "$out/done"
wait "$reader"
client_rc=0
wait "$client" || client_rc=$?
exec 3>&-
rm "$out/io" "$out/qmp"
echo "$rc" >"$out/rc"
echo status="$rc" query="$client_rc"
test "$client_rc" = 0 && test "$rc" = 124
