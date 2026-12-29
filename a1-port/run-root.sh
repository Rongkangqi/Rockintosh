#!/bin/sh
# SPDX-License-Identifier: MIT
# Root handoff controls. Only read-only test inputs in the private tmpfs.
set -eu
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$#" = 2
profile=$1
utc=$2
case "$profile" in md|hfs) ;; *) exit 2 ;; esac
echo "$utc" | grep -Eq '^20[0-9]{2}-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]$'
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test "$(stat -c %u:%a .)" = 0:700
for d in . storage recovery rtc guest usb-run; do test "$(stat -f -c %T "$d")" = tmpfs; done
test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -gt 3145728
unset A1_LAB_DEVICE
for f in root.so usb-run/qemu-system-aarch64 guest/KernelCache.raw storage/empty.img recovery/restore.img; do
    test -f "$f" && test ! -L "$f" || exit 2
done
for manifest in storage.sha recovery.sha rtc.sha io-clock.sha; do sha256sum -c "$manifest" >/dev/null; done
(cd usb-run && sha256sum -c SHA256SUMS >/dev/null)
test "$(sha256sum root.so | cut -d' ' -f1)" = 8a73d5286a2f87bf4dc57fb69cfec7c8a644286b544cdcb3a83bb64382112e88
test "$(sha256sum storage/empty.img | cut -d' ' -f1)" = 54077f0fe90dbc1c81090b95adcc4fa78d67e1443188d20858decd338f1093f2
chmod 700 usb-run/qemu-system-aarch64
out=$(mktemp -d ./roots.XXXXXX)
echo "Trial directory $out"
echo "$profile" >"$out/profile"
sha256sum usb-run/qemu-system-aarch64 >"$out/runtime.sha"
case "$profile" in
    md)
        tree=rtc/rtc.adt; args=rtc/rtc.args; mem=2304M
        mark='md0s1 mount-complete volume ramdisk'
        set -- -device loader,file=recovery/restore.img,addr=0x68400000,force-raw=on ;;
    hfs)
        tree=rtc/io.adt; args=rtc/io.args; mem=1792M
        mark='hfs: mounted A1EMPTY'
        set -- -drive if=none,id=probe,file=storage/empty.img,format=raw,readonly=on \
            -device usb-storage,bus=xhci.0,port=1,drive=probe,serial=A1PROBE ;;
esac
case ${A1_FLOW:-0} in
    0) ;;
    1)
        test -f vfs-flow.so && test ! -L vfs-flow.so || exit 2
        test "$(sha256sum vfs-flow.so | cut -d' ' -f1)" = ce3405511acf3c599cfd6aae2d527a2b6a76de3b84c166906a8c5f68d9c8687f
        set -- "$@" -plugin ./vfs-flow.so ;;
    *) exit 2 ;;
esac
case ${A1_SCHED:-0} in
    0) ;;
    1)
        test "${A1_FLOW:-0}" = 0
        test ! -L sched.map && test ! -L sched.so || exit 2
        sha256sum -c sched.sha >/dev/null
        set -- "$@" -plugin ./sched.so,mode=mount ;;
    origin)
        test "${A1_FLOW:-0}:$profile" = 0:md
        test ! -L origin.map && test ! -L sched.map && test ! -L origin.so || exit 2
        sha256sum -c origin.sha >/dev/null
        set -- "$@" -plugin ./origin.so,mode=mount ;;
    wait)
        test "${A1_FLOW:-0}:$profile" = 0:md
        test ! -L origin.map && test ! -L sched.map && test ! -L wait.so || exit 2
        sha256sum -c wait.sha >/dev/null
        set -- "$@" -plugin ./wait.so,mode=mount ;;
    *) exit 2 ;;
esac
ports=
case ${A1_SOUND:-0} in
    0) ;;
    ports)
        case "${A1_FLOW:-0}:${A1_SCHED:-0}:$profile" in 0:0:md|0:wait:md) ;; *) exit 2 ;; esac
        ports=,p2=6,p3=4
        echo ports >"$out/sound-mode"
        ;;
    1)
        case "${A1_FLOW:-0}:${A1_SCHED:-0}:$profile" in 0:0:md|0:wait:md) ;; *) exit 2 ;; esac
        ports=,p2=6,p3=4
        echo playback >"$out/sound-mode"
        set -- "$@" -audiodev "wav,id=silent,path=$out/stream.wav,out.frequency=48000,out.channels=2,out.format=s16" \
            -device "usb-audio,bus=xhci.0,port=5,audiodev=silent,pcap=$out/usb.pcap"
        ;;
    *) exit 2 ;;
esac
ulimit -f 32000
(
    rc=0
    LD_LIBRARY_PATH="$PWD/usb-run" timeout -k 2 180 ./usb-run/qemu-system-aarch64 \
        -machine virt,virtualization=on,gic-version=3,highmem=off \
        -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
        -accel tcg,thread=single -m "$mem" -smp 1 -nodefaults -nographic -no-reboot \
        -rtc "base=$utc,clock=vm" -monitor none -nic none -serial "file:$out/guest.serial" \
        -d int -plugin ./root.so -trace enable=scsi_disk_dma_command_READ \
        -trace enable=scsi_disk_dma_command_WRITE \
        -device loader,file=rtc/rtc.bin,addr=0x40200000,cpu-num=0,force-raw=on \
        -device loader,file=guest/KernelCache.raw,addr=0x63004000,force-raw=on \
        -device "loader,file=$tree,addr=0x68000000,force-raw=on" \
        -device "loader,file=$args,addr=0x68040000,force-raw=on" \
        -device "nec-usb-xhci,id=xhci,bus=pcie.0,addr=1$ports,conditional-intr-mapping=on,msi=off,msix=off" \
        -device usb-kbd,bus=xhci.0,port=2 -device usb-tablet,bus=xhci.0,port=3 \
        "$@" </dev/null || rc=$?
    echo "$rc" >"$out/status"
) 2>&1 | LC_ALL=C awk -v api="$out/pci.api" '
BEGIN {start=systime(); tick=30}
function report() {
    printf "elapsed=%d boot=%d kernel=%d user=%d back=%d svc=%d reads=%d writes=%d\n",
        systime()-start,boot,kernel,user,back,calls,reads,writes
    fflush()
}
/^A1ROOT / {print $0 >>api; fflush(api)}
/^A1SCHED / {print $0 >>(api ".sched"); fflush(api ".sched")}
/^A1ORIGIN / {print $0 >>(api ".origin"); fflush(api ".origin")}
/^A1WAIT / {print $0 >>(api ".wait"); fflush(api ".wait")}
/^A1FLOW / {print $0 >>(api ".flow"); fflush(api ".flow")}
/^scsi_disk_dma_command_READ / {reads++}
/^scsi_disk_dma_command_WRITE / {writes++}
/^Exception return from AArch64 EL2 to AArch64 EL1 PC / {boot++}
/^Exception return from AArch64 EL1 to AArch64 EL1 PC / {kernel++}
/^Exception return from AArch64 EL1 to AArch64 EL0 PC / {user++}
/^Taking exception / {svc=($0 ~ /\[SVC\]/)}
/^\.\.\.from EL0 to EL1/ {back++; if (svc) calls++; svc=0}
systime()-start>=tick {report(); tick+=30}
END {report()}' >"$out/counts"
tail -1 "$out/counts"
test "$(cat "$out/status")" = 124
grep -q 'Darwin Kernel Version 27.2.0:' "$out/guest.serial"
grep -q "$mark" "$out/guest.serial"
if grep -q 'panic(' "$out/guest.serial"; then exit 1; fi
grep '^A1ROOT end ' "$out/pci.api"
if [ "${A1_SCHED:-0}" = 1 ]; then
    sha256sum -c sched.sha >/dev/null
    grep '^A1SCHED end ' "$out/pci.api.sched"
elif [ "${A1_SCHED:-0}" = origin ] || [ "${A1_SCHED:-0}" = wait ]; then
    sha256sum -c "$A1_SCHED.sha" >/dev/null
    if [ "$A1_SCHED" = wait ]; then grep '^A1WAIT end ' "$out/pci.api.wait"; fi
    grep '^A1SCHED end ' "$out/pci.api.sched"
    grep '^A1ORIGIN end ' "$out/pci.api.origin"
fi
sha256sum -c recovery.sha >/dev/null
test "$(sha256sum storage/empty.img | cut -d' ' -f1)" = 54077f0fe90dbc1c81090b95adcc4fa78d67e1443188d20858decd338f1093f2
echo verified >"$out/integrity"
