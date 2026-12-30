#!/bin/sh
# SPDX-License-Identifier: MIT
# Standalone local-session.sh for an isolated recovery tools test (21G115).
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
    case "$1" in
        prepare|prepare-scratch|prepare-direct) test "$#" = 2 ;;
        inventory|blank|scratch|direct|icount) test "$#" = 3; echo "$3" | grep -Eq '^[a-f0-9]{64}$' ;;
        *) exit 2 ;;
    esac
    echo "$2" | grep -Eq '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}$'
    filecheck ../offline.elf f7b5d811428317278b4c25b0dbcfef7226db3749ea97ca04fbc5559e2134e4dc
    filecheck ../usb-run/SHA256SUMS 0681cfecb76a9c236b256b97c98fc82a4905e58b2bea44e61f88c9c36affcaf8
    (cd ../usb-run && sha256sum -c SHA256SUMS >/dev/null)
    mkdir active
    trap 'rm -f active/mode active/time active/digest; rmdir active' EXIT
    echo "$1" >active/mode
    echo "$2" >active/time
    echo "${3-}" >active/digest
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
case "$mode" in prepare|prepare-scratch|prepare-direct|inventory|blank|scratch|direct|icount) ;; *) exit 2 ;; esac
filecheck ./m12-io-qemu c4cdeb1ae53ceda7a9291fba97448dd508766fb2e67aeed51abe8651acfa4df5
filecheck monterey.sha d0615e4366528c7aa10f68dfc787a001d50ef88342750bff4835b7a1e26cfbcb
filecheck restore.img 10e50ead175ee1a5ef68af02f696c00fa09a5cbffff43aabd92ec4fd8d28d426
out=$(mktemp -d ./test.XXXXXX)
echo "$out"
export HOME="$PWD/$out" TMPDIR="$PWD/$out"
image=inventory.img
case "$mode" in
    prepare-scratch|scratch) image=scratch.img ;;
    prepare-direct|direct|icount) image=direct.img ;;
esac
if test "$mode" = prepare || test "$mode" = prepare-scratch || test "$mode" = prepare-direct; then
    filecheck hfs.Image f2ceb908c6477d185b6648b254c9722189983eec1cdb8705f33be23a91156ea2
    if test "$mode" = prepare; then
        init=hfs.cpio
        filecheck "$init" 332e30e7f891adea4eb34f54915fcd4f76ec88c96cb306b7b5833decaeac390c
    elif test "$mode" = prepare-direct; then
        init=direct.cpio
        filecheck "$init" 10a8abe60e9619d93c30c4a1e29128bb7e52a9b4d3ba95dc9824a6cdd3b7cea8
    else
        init=scratch.cpio
        filecheck "$init" 78c1c515beed95628a8d502cbcf6210b60235e4399ca3b97aea941daac8a53fd
    fi
    test "$(df -k . | awk 'END {print $4}')" -gt 512000
    cp restore.img "$out/$image"
    chmod 600 "$out/$image"
    test "$(stat -c %u:%h:%a "$out/$image")" = 0:1:600
    LD_LIBRARY_PATH=../usb-run timeout -k 3 90 ./m12-io-qemu \
        -machine virt,gic-version=3,msi=its,virtualization=on,highmem=off \
        -cpu cortex-a53 -m 384M -smp 1 -accel tcg,thread=single -nodefaults \
        -nographic -no-reboot -nic none -monitor none -serial "file:$out/serial" \
        -kernel hfs.Image -initrd "$init" -append "console=ttyAMA0 rdinit=/init" \
        -drive "if=none,format=raw,id=work,file=$out/$image" \
        -device virtio-blk-pci-non-transitional,drive=work,bus=pcie.0,addr=1 \
        </dev/null >"$out/stdout" 2>"$out/errors"
    grep -Fq 'A1HFS unmounted' "$out/serial"
    filecheck restore.img 10e50ead175ee1a5ef68af02f696c00fa09a5cbffff43aabd92ec4fd8d28d426
    sha256sum "$out/$image" | cut -c1-64 >"$out/derived"
    echo "prepared"
    exit 0
fi
filecheck "$image" "$(cat active/digest)"
for f in ctx.bin large.adt large.args KernelCache.raw recovery.tc paired.so; do
    filecheck "$f" "$(awk -v f="$f" '$2==f {print $1}' monterey.sha)"
done
set --
limit=213
if test "$mode" = blank || test "$mode" = scratch || test "$mode" = direct || test "$mode" = icount; then
    test "$(df -k . | awk 'END {print $4}')" -gt 1572864
    test ! -e "$out/data.img"
    truncate -s 1073741824 "$out/data.img"
    test "$(stat -c %u:%h:%a:%b "$out/data.img")" = 0:1:600:0
    set -- -drive "if=none,format=raw,id=scratch,file=$out/data.img" \
        -device usb-storage,bus=xhci.0,port=1,drive=scratch,serial=A1EMPTY
    limit=455
    if test "$mode" = scratch || test "$mode" = direct || test "$mode" = icount; then
        # The guest checks this disposable disk tag before creating a filesystem.
        {
            printf '%s' A1-Rockintosh-TEST-ONLY-20261230
            i=0
            while test "$i" -lt 480; do printf '\n'; i=$((i+1)); done
        } >"$out/tag"
        test "$(wc -c <"$out/tag")" -eq 512
        dd if="$out/tag" of="$out/data.img" bs=512 count=1 conv=notrunc 2>/dev/null
        test "$(stat -c %s "$out/data.img")" = 1073741824
        limit=660
    fi
    if test "$mode" = icount; then
        set -- "$@" -icount shift=4,align=off,sleep=off
    fi
    ulimit -f 2097152
else
    ulimit -f 16384
fi
mkfifo "$out/io"
awk -v mode="$mode" '/^A1PAIR /{print;fflush()}
/^A1API /{if($3=="root_search" || $3=="root_node" || $3=="mount_change" || $4=="/sbin/launchd" || $4=="/usr/lib/dyld"){print;fflush()}}
/^Exception return from AArch64 EL2 to AArch64 EL1 PC / {boot++}
/^Exception return from AArch64 EL1 to AArch64 EL1 PC / {kernel++}
/^Exception return from AArch64 EL1 to AArch64 EL0 PC / {user++;if(user==1){print "first-user";fflush()}}
/^Taking exception / {call=($0 ~ /\[SVC\]/)}
/^\.\.\.from EL0 to EL1/ {back++; if (call) svc++; call=0}
/^pl031_read /{clock++}
/^scsi_disk_dma_command_READ /{rd++;bytes+=512*($NF+0)}
/^scsi_disk_dma_command_WRITE /{wr++}
/^Exception return from AArch64 / && (mode=="direct" || mode=="icount") {if(++n%1000==0){print "progress",n,user+0,svc+0,rd+0,wr+0;fflush()}}
/^m12-io-qemu: / {print;fflush()}
END {print "boot",boot+0,"kernel",kernel+0,"user",user+0,"back",back+0,"svc",svc+0,"clock",clock+0;printf "rd %d bytes %.0f wr %d\n",rd+0,bytes+0,wr+0}' <"$out/io" >"$out/counts" &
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
    -plugin ./paired.so -device "loader,file=$image,addr=0x68400000,force-raw=on" \
    -device loader,file=recovery.tc,addr=0x63000000,force-raw=on \
    -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,conditional-intr-mapping=on,msi=off,msix=off \
    "$@" -d int </dev/null >"$out/stdout" 2>"$out/io" || rc=$?
wait "$reader"
rm "$out/io"
echo "$rc" >"$out/rc"
echo status="$rc"
test "$rc" = 124
