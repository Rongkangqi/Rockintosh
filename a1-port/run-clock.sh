#!/bin/sh
# Only the private QEMU RTC is set. The Buildroot hardware and system clocks are untouched.
set -eu
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$#" = 2
profile=$1
utc=$2
case "$profile" in rtc|baseline|observe|paired|control|model) ;; *) exit 2 ;; esac
echo "$utc" | grep -Eq '^20[0-9]{2}-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]$'
test "$(uname -m)" = aarch64
for d in . storage recovery rtc; do test "$(stat -f -c %T "$d")" = tmpfs; done
sha256sum -c storage.sha
sha256sum -c recovery.sha
sha256sum -c rtc.sha
(cd usb-run && sha256sum -c SHA256SUMS >/dev/null)
chmod 700 usb-run/qemu-system-aarch64
out=$(mktemp -d ./clock.XXXXXX)
echo "Trial directory $out"
unset A1_LAB_DEVICE
exe=./usb-run/qemu-system-aarch64
set --
case "$profile" in
    rtc) fw=rtc/rtc.bin; tree=rtc/rtc.adt; args=rtc/rtc.args ;;
    baseline) fw=storage/pci.bin; tree=recovery/md.adt; args=recovery/md.args ;;
    observe)
        fw=rtc/rtc.bin; tree=rtc/rtc.adt; args=rtc/rtc.args
        test "$(sha256sum rtc/startup.so | cut -d' ' -f1)" = 8dd17a24243e60fc2faddf150718a708684ae0bf0d5a4cbc5b9ec335d9fc425d
        set -- -plugin ./rtc/startup.so
        ;;
    paired|control|model)
        fw=rtc/rtc.bin; tree=rtc/rtc.adt; args=rtc/rtc.args
        test "$(sha256sum rtc/paired.so | cut -d' ' -f1)" = 8d3bdcac8daba01f700e38b4dbdc65aaa6a32190e142a28531059a7253d17c8c
        set -- -plugin ./rtc/paired.so
        if [ "$profile" != paired ]; then
            sha256sum -c model.sha
            test -f rtc/a1-qemu && test ! -L rtc/a1-qemu || exit 2
            sum=$(sha256sum rtc/a1-qemu)
            test "$sum" = "$(cat rtc/build.sha)"
            echo "$sum" > "$out/runtime.sha"
            exe=./rtc/a1-qemu
            chmod 700 "$exe"
        fi
        if [ "$profile" = model ]; then
            fw=rtc/model.bin; tree=rtc/model.adt; args=rtc/model.args
            export A1_LAB_DEVICE=pl031-plus
        fi
        ;;
esac
echo "profile=$profile utc=$utc" >"$out/settings"
limit=240
(
    rc=0
    LD_LIBRARY_PATH="$PWD/usb-run" timeout -k 2 "$limit" "$exe" \
        "$@" -d int -trace events=rtc/events -rtc "base=$utc,clock=vm" \
        -machine virt,virtualization=on,gic-version=3,highmem=off \
        -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
        -accel tcg,thread=single -m 2304M -smp 1 -nodefaults -nographic \
        -monitor none -nic none -no-reboot -serial "file:$out/guest.serial" \
        -device "loader,file=$fw,addr=0x40200000,cpu-num=0,force-raw=on" \
        -device loader,file=guest/KernelCache.raw,addr=0x63004000,force-raw=on \
        -device "loader,file=$tree,addr=0x68000000,force-raw=on" \
        -device "loader,file=$args,addr=0x68040000,force-raw=on" \
        -device loader,file=recovery/restore.img,addr=0x68400000,force-raw=on \
        -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,conditional-intr-mapping=on,msi=off,msix=off \
        -device usb-kbd,bus=xhci.0,port=2 -device usb-tablet,bus=xhci.0,port=3 || rc=$?
    echo "$rc" >"$out/status"
) 2>&1 | LC_ALL=C awk -v api="$out/driver.log" '
BEGIN {start=systime(); tick=30}
function report() {
    printf "elapsed=%d boot=%d kernel=%d user=%d back=%d svc=%d irq=%d reads=%d writes=%d\n",
        systime()-start,boot,kernel,user,back,calls,irq,reads,writes
    fflush()
}
/^A1(API|PAIR) / {print $0 >>api; fflush(api)}
/^A1MODEL / {print $0; fflush()}
/^pl031_read / {if (++reads<=8) print $0; fflush()}
/^pl031_write / {writes++}
/^Exception return from AArch64 EL2 to AArch64 EL1 PC / {boot++}
/^Exception return from AArch64 EL1 to AArch64 EL1 PC / {kernel++}
/^Exception return from AArch64 EL1 to AArch64 EL0 PC / {user++}
/^Taking exception / {svc=($0 ~ /\[SVC\]/); if ($0 ~ /\[IRQ\]/) irq++}
/^\.\.\.from EL0 to EL1/ {back++; if (svc) calls++; svc=0}
systime()-start>=tick {report(); tick+=30}
END {report()}' >"$out/counts"
cat "$out/settings" "$out/counts"
test -f "$out/guest.serial" || exit 1
echo "serial_last_sec=$(( $(stat -c %Y "$out/guest.serial") - $(stat -c %Y "$out/settings") ))" >"$out/timing"
cat "$out/timing"
echo "rc=$(cat "$out/status")"
if [ "$(cat "$out/status")" = 86 ]; then
    sha256sum -c recovery.sha
    echo "Hardware identity unavailable. Test stopped." >&2
    exit 86
fi
test "$(cat "$out/status")" = 124
grep -q 'md0s1 mount-complete volume ramdisk' "$out/guest.serial"
sha256sum -c recovery.sha
