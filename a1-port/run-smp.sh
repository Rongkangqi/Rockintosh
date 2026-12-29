#!/bin/sh
# SPDX-License-Identifier: MIT
# Headless, RAM-only CPU startup measurements on the A1. No host devices.
set -eu
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$#" = 3
count=$1
tcg=$2
utc=$3
case "$count:$tcg" in
    control:single|control:multi|timers:single|timers:multi) n=4; stem=smp/smp-test ;;
    1:single) n=1; stem=volume/msi ;;
    2:single|2:multi|4:single|4:multi) n=$count; stem=smp/smp$n ;;
    *) exit 2 ;;
esac
gic=${A1_SMP_GIC:-0}
case "$gic" in 0|1) ;; *) exit 2 ;; esac
watch=${A1_CORE_WATCH:-0}
timing=${A1_CPU_TIME:-default}
case "$timing" in
    default) ;;
    wall|ic0|ic2|ic5)
        case "$count:$tcg:$watch" in
            1:single:2|2:single:2|4:single:2|timers:single:2) ;;
            *) exit 2 ;;
        esac ;;
    *) exit 2 ;;
esac
runtime=./volume/input-qemu
case "$watch" in
    0) ;;
    1|2)
        test "$gic" = 1
        test -f core-watch.so && test ! -L core-watch.so || exit 2
        test "$(sha256sum core-watch.so | cut -d' ' -f1)" = dfa5b99b2ead94d86df8fbe86bbdb2798082b44e8a9d43a5453e3877feb31d02
        if [ "$watch" = 2 ]; then
            runtime=./index-qemu
            test -f "$runtime" && test ! -L "$runtime" || exit 2
            test "$(sha256sum "$runtime" | cut -d' ' -f1)" = 6a7af08015bac4a85e3d100ec0bc754aed2d5ed0dbd96aaf8689a87a5f2188e1
        fi ;;
    *) exit 2 ;;
esac
echo "$utc" | grep -Eq '^20[0-9]{2}-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]$'
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test "$(stat -c %u:%a .)" = 0:700
dirs='. smp volume usb-run'
manifest=smp.sha
space=2359296
if [ "$count" = timers ]; then
    manifest=timers.sha
    space=262144
else
    dirs="$dirs recovery guest"
fi
for d in $dirs; do
    test ! -L "$d"
    test "$(stat -f -c %T "$d")" = tmpfs
done
test "$(df -k . | awk 'END{print $4}')" -gt "$space"
test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -gt 3145728
sha256sum -c "$manifest" >/dev/null
unset A1_LAB_DEVICE
out=$(mktemp -d ./cpu.XXXXXX)
echo "result=$out"
printf 'cpus=%s tcg=%s\n' "$count" "$tcg" >"$out/settings"
cpu='max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off'
set -- -machine virt,virtualization=on,gic-version=3,highmem=off,msi=gicv2m \
    -cpu "$cpu" -accel "tcg,thread=$tcg" -m 1792M -smp "$n" -nodefaults -nographic \
    -no-reboot -nic none -monitor none -serial "file:$out/serial" -d int \
    -device "loader,file=$stem.bin,addr=0x40200000,cpu-num=0,force-raw=on"
if [ "$timing" != default ]; then
    echo "time=$timing" >"$out/time-mode"
    if [ "$timing" != wall ]; then
        set -- "$@" -icount "shift=${timing#ic},sleep=off"
    fi
fi
if [ "$count" = control ] || [ "$count" = timers ]; then
    limit=5
    if [ "$timing" = ic2 ]; then limit=45; fi
    if [ "$timing" = ic5 ]; then limit=10; fi
    image=smp/smp-probe.bin
    if [ "$count" = timers ]; then image=smp/smp-timers.bin; fi
    set -- "$@" -device "loader,file=$image,addr=0x63004000,force-raw=on"
    : >"$out/events"
else
    limit=135
    if [ "$timing" != default ]; then limit=210; fi
    cat volume/front-512 recovery/restore.img volume/back-512 >"$out/root.img"
    trap 'rm -f "$out/root.img"' EXIT
    chmod 400 "$out/root.img"
    test "$(sha256sum "$out/root.img" | cut -d' ' -f1)" = 4fbcfe0b8c4b556617eb7a573d3ec277f70ec4f6395e9cb06b78a7e2fe7b133b
    printf '%s\n' virtio_blk_handle_read virtio_blk_handle_write virtio_blk_req_complete >"$out/events"
    set -- "$@" \
        -device loader,file=guest/KernelCache.raw,addr=0x63004000,force-raw=on \
        -device "loader,file=$stem.adt,addr=0x68000000,force-raw=on" \
        -device "loader,file=$stem.args,addr=0x68040000,force-raw=on" \
        -rtc "base=$utc,clock=vm" \
        -global arm-gicv2m.x-apple-frame=on \
        -drive "if=none,id=apfs,file=$out/root.img,format=raw,readonly=on" \
        -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,conditional-intr-mapping=on,msi=off,msix=off \
        -device vmapple-virtio-blk-pci,bus=pcie.0,addr=2,drive=apfs,variant=root,disable-legacy=on,logical_block_size=512,physical_block_size=512,x-a1-order=on
fi
if [ "$gic" = 1 ]; then
    printf '%s\n' gicv3_icc_iar0_read gicv3_icc_iar1_read gicv3_icc_eoir_write \
        gicv3_redist_send_sgi gicv3_icc_generate_sgi gicv3_redist_set_irq \
        gicv3_redist_badread gicv3_redist_badwrite >>"$out/events"
fi
if [ "$watch" != 0 ]; then
    echo "index=$watch" >"$out/watch"
    printf '%s\n' gicv3_icc_igrpen_write gicv3_icc_pmr_write gicv3_redist_write \
        gicv3_redist_read >>"$out/events"
    set -- "$@" -plugin ./core-watch.so
fi
set -- "$@" -trace "events=$out/events"
ulimit -f 32000
(
    rc=0
    LD_LIBRARY_PATH=./usb-run timeout -k 2 "$limit" "$runtime" "$@" </dev/null || rc=$?
    echo "$rc" >"$out/status"
) 2>&1 | LC_ALL=C awk -v n="$n" -v gic="$gic" -v board="$out/gic" -v watch="$watch" -v cores="$out/cores" \
    -v timing="$timing" -v exc="$out/exceptions" '
function sample() {
    printf "sec=%d el2=%d el1=%d el0=%d svc=%d reads=%d bytes=%d done=%d errors=%d writes=%d\n",
        systime()-start,el2,el1,el0,svc,reads,bytes,done,errors,writes
    for (i=0;i<n;i++)
        printf "cpu=%d irq=%d hvc=%d smc=%d\n",i,irq[i],hvc[i],smc[i]
    if (gic) {
        print "errors=" (bad+0) >board
        for (i=0;i<n;i++) {
            id=sprintf("0x%x",i)
            printf "cpu=%d generated=%d pending=%d raised=%d ack=%d eoi=%d spurious=%d fiq=%d\n",i,tx[id],rx[id],raised[id],ack[id],eoi[id],spurious[id],fiq[i] >board
        }
        fflush(board)
    }
    fflush()
}
BEGIN {start=systime(); nextrow=30}
/^Taking exception .* on CPU [0-9]+$/ {
    if ($NF>=n) exit 2
    if (timing!="default") {
        if ($3 !~ /^[0-9]+$/ || $3>=128) badex++
        else { nr[$NF,$3]++; last[$NF,$3]=systime()-start }
    }
    if (/\[IRQ\]/) irq[$NF]++
    if (/\[FIQ\]/) fiq[$NF]++
    if (/\[Hypervisor Call\]/) hvc[$NF]++
    if (/\[Secure Monitor Call\]/) smc[$NF]++
    if (/\[SVC\]/) svc++
}
/^Exception return from AArch64 EL2 to AArch64 EL1 PC / {el2++}
/^Exception return from AArch64 EL1 to AArch64 EL1 PC / {el1++}
/^Exception return from AArch64 EL1 to AArch64 EL0 PC / {el0++}
/^virtio_blk_handle_read / {reads++; bytes+=512*$NF}
/^virtio_blk_handle_write / {writes++}
/^virtio_blk_req_complete / {done++; if ($NF!=0) errors++}
/^gicv3_icc_generate_sgi / {tx[$5]++}
/^gicv3_redist_send_sgi / {rx[$4]++}
/^gicv3_redist_set_irq / && $NF==1 {raised[$4]++}
/^gicv3_icc_iar[01]_read / {if ($NF=="0x3ff") spurious[$6]++; else ack[$6]++}
/^gicv3_icc_eoir_write / {eoi[$6]++}
/^gicv3_redist_bad(read|write) / {bad++}
/^A1CORE / && watch {print $0 >cores; next}
/^gicv3_icc_igrpen_write / {if ($NF=="0x1") group[$6]++}
/^gicv3_icc_pmr_write / {pmr[$6]++}
/^gicv3_redist_read / {rd[$4]++}
/^gicv3_redist_write / {
    wr[$4]++
    if ($7=="0x14") wake[$4]++
    if ($7=="0x10100") enable[$4]++
}
/^gicv3_redist_set_irq / && $NF==1 {
    if ($6==27) vt[$4]++
    else if ($6==30) pt[$4]++
    else other[$4]++
}
systime()-start>=nextrow {sample(); nextrow+=30}
END {
    sample()
    if (timing!="default") {
        for (i=0;i<n;i++) for (j=0;j<128;j++) if (nr[i,j]>0)
            printf "cpu=%d exception=%d count=%d last=%d\n",i,j,nr[i,j],last[i,j] >exc
        printf "unparsed=%d\n",badex >exc
    }
    if (watch) for (i=0;i<n;i++) {
        id=sprintf("0x%x",i)
        printf "GIC cpu=%d rd=%d wr=%d wake=%d enable=%d group=%d pmr=%d ppi27=%d ppi30=%d others=%d\n",i,rd[id],wr[id],wake[id],enable[id],group[id],pmr[id],vt[id],pt[id],other[id] >cores
    }
}' >"$out/counts"
tail -n "$((n+1))" "$out/counts"
test "$(cat "$out/status")" = 124
if [ "$count" = control ]; then
    grep -Fx 'A1SMP el1=4 context=3 timer=3 invalid=2 duplicate=3 sgi=6 pass' "$out/serial"
elif [ "$count" = timers ]; then
    grep -Fx 'A1TIMER el1=4 cntv=32 cntp=32 fiq=64 sgi=6 early=0 pass' "$out/serial"
else
    grep -q 'Darwin Kernel Version 27.2.0:' "$out/serial"
    grep -q 'ApplePSCI - started' "$out/serial"
    grep -q 'disk1s1 mount-complete volume ramdisk' "$out/serial"
    if grep -Eq 'panic\(|^\[VIRT\] (stop|unsupported)' "$out/serial"; then exit 1; fi
fi
echo complete
