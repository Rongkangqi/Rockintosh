#!/bin/sh
# SPDX-License-Identifier: MIT
# Standalone local-session.sh for isolated recovery console diagnostics (21G115).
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
    case "$1" in single|tty|console) ;; *) exit 2 ;; esac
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
case "$mode" in single|tty|console) ;; *) exit 2 ;; esac
filecheck ./m12-io-qemu c4cdeb1ae53ceda7a9291fba97448dd508766fb2e67aeed51abe8651acfa4df5
filecheck monterey.sha d0615e4366528c7aa10f68dfc787a001d50ef88342750bff4835b7a1e26cfbcb
for f in ctx.bin large.adt large.args KernelCache.raw recovery.tc restore.img paired.so; do
    filecheck "$f" "$(awk -v f="$f" '$2==f {print $1}' monterey.sha)"
done
out=$(mktemp -d ./test.XXXXXX)
echo "$out"
export HOME="$PWD/$out" TMPDIR="$PWD/$out"
args=$mode
case "$mode" in
    single) limit=165; filecheck single.args 8470db28aa819f66725f752cfe0262996079548dba2db5be2024b038bdce7ce0 ;;
    tty|console)
        args=tty
        limit=213
        filecheck tty.args 9bc89ed530cd349a4b9fc79d028440a1a907c8dcfa08464adf6496239942e7d0 ;;
esac
if test "$mode" = console; then
    limit=219
    test "$(df -k . | awk 'END {print $4}')" -gt 2883584
    truncate -s 2952790016 "$out/ram"
    trap 'rm -f "$out/ram"' EXIT
    mkfifo "$out/keys.in" "$out/keys.out" "$out/qmp"
    exec 3<>"$out/keys.in" 4<>"$out/qmp"
    cat "$out/keys.out" >"$out/serial" &
    stream=$!
    input="$out/qmp"
    output="$out/stdout"
    extra=,memory-backend=ram0
    set -- -object "memory-backend-file,id=ram0,size=2816M,mem-path=$PWD/$out/ram,share=on" \
        -chardev "pipe,id=sio,path=$out/keys" -serial chardev:sio -qmp stdio \
        -trace enable=pl011_read -trace enable=virtqueue_pop -trace enable=gicv3_icc_iar1_read \
        -device virtio-keyboard-pci,id=kbd,bus=pcie.0,addr=2,disable-legacy=on,packed=off
else
    mkfifo "$out/keys"
    exec 3<>"$out/keys"
    input="$out/keys"
    output="$out/serial"
    extra=
    set -- -serial stdio
fi
if test "$mode" != single; then
    set -- "$@" -trace enable=pl011_fifo_rx_put -trace enable=pl011_read_fifo -trace enable=pl011_fifo_rx_full
fi
mkfifo "$out/io"
ulimit -f 16384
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
/^m12-io-qemu: / {print;fflush()}
/^pl011_fifo_rx_put / {print "rx", ++rx;fflush()}
/^pl011_read_fifo / {print "read", ++take;fflush()}
/^pl011_fifo_rx_full / {full++}
/^pl011_read / && $3=="0x018"{if (++fr%10000==0){print "fr",fr;fflush()}}
/^virtqueue_pop / {print "pop",++pop;fflush()}
/^gicv3_icc_iar1_read /{irq[$NF]++}
/^Exception return from AArch64 / {if (++n%250==0) {print "tick",n,"k",kernel+0,"u",user+0,"s",svc+0,"fr",fr+0;fflush()}}
END {for(i in irq)print "irq",i,irq[i];print "pushed",rx+0,"read",take+0,"full",full+0;print "boot",boot+0,"kernel",kernel+0,"user",user+0,"back",back+0,"svc",svc+0,"clock",clock+0;printf "rd %d bytes %.0f wr %d\n",rd+0,bytes+0,wr+0}' <"$out/io" >"$out/counts" &
reader=$!
rc=0
LD_LIBRARY_PATH=../usb-run timeout -k 3 "$limit" ./m12-io-qemu \
    -machine "virt,virtualization=on,gic-version=3,highmem=off,msi=gicv2m$extra" \
    -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
    -accel tcg,thread=single -m 2816M -smp 1 -nodefaults -nographic -no-reboot -nic none -monitor none \
    "$@" \
    -device "loader,file=ctx.bin,addr=0x40200000,cpu-num=0,force-raw=on" \
    -device loader,file=KernelCache.raw,addr=0x63004000,force-raw=on \
    -device "loader,file=large.adt,addr=0x68000000,force-raw=on" \
    -device "loader,file=$args.args,addr=0x68040000,force-raw=on" \
    -rtc "base=$utc,clock=vm" \
    -trace enable=pl031_read -trace enable=scsi_disk_dma_command_READ -trace enable=scsi_disk_dma_command_WRITE \
    -plugin ./paired.so -device loader,file=restore.img,addr=0x68400000,force-raw=on \
    -device loader,file=recovery.tc,addr=0x63000000,force-raw=on \
    -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,conditional-intr-mapping=on,msi=off,msix=off \
    -d int <"$input" >"$output" 2>"$out/io" || rc=$?
wait "$reader"
exec 3>&-
if test "$mode" = console; then
    exec 4>&-
    kill "$stream" 2>/dev/null || :
    wait "$stream" || :
    rm "$out/keys.in" "$out/keys.out" "$out/qmp"
else
    rm "$out/keys"
fi
rm "$out/io"
echo "$rc" >"$out/rc"
echo status="$rc"
test "$rc" = 124
