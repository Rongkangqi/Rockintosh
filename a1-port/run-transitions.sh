#!/bin/sh
# Count mode switches in a pipe. Never write raw exception or register traces.
set -eu
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$#" = 0
test "$(uname -m)" = aarch64
for d in . storage recovery; do test "$(stat -f -c %T "$d")" = tmpfs; done
sha256sum -c storage.sha
sha256sum -c recovery.sha
test "$(sha256sum transitions.bin | cut -d' ' -f1)" = df7367c29e0693aef42404ab176d4b2aa11a4030c238b3f41b08d2a50be315d8
(cd usb-run && sha256sum -c SHA256SUMS >/dev/null)
chmod 700 usb-run/qemu-system-aarch64
out=$(mktemp -d ./elcount.XXXXXX)
echo "Trial directory $out"
count() {
    (
        rc=0
        LD_LIBRARY_PATH="$PWD/usb-run" timeout -k 2 "$limit" ./usb-run/qemu-system-aarch64 \
            -d int -machine virt,virtualization=on,gic-version=3,highmem=off \
            -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
            -accel tcg,thread=single -m "$mb" -smp 1 -nodefaults -nographic \
            -monitor none -nic none -no-reboot "$@" || rc=$?
        echo "$rc" >"$out/$name.rc"
    ) 2>&1 | LC_ALL=C awk '
    /^Exception return from AArch64 EL2 to AArch64 EL1 PC / {boot++}
    /^Exception return from AArch64 EL1 to AArch64 EL1 PC / {kernel++}
    /^Exception return from AArch64 EL1 to AArch64 EL0 PC / {user++}
    /^Taking exception / {svc=($0 ~ /\[SVC\]/)}
    /^\.\.\.from EL0 to EL1/ {back++; if (svc) calls++; svc=0}
    END {printf "EL2_EL1=%d EL1_EL1=%d EL1_EL0=%d EL0_EL1=%d EL0_SVC=%d\n",boot,kernel,user,back,calls}' >"$out/$name.counts"
    echo "$name limit=$limit rc=$(cat "$out/$name.rc") $(cat "$out/$name.counts")"
    test "$(cat "$out/$name.rc")" = 124
}
name=control
mb=128M
limit=2
count -serial null -device loader,file=transitions.bin,addr=0x40200000,cpu-num=0,force-raw=on
grep -qx 'EL2_EL1=1 EL1_EL1=0 EL1_EL0=3 EL0_EL1=3 EL0_SVC=3' "$out/control.counts"
name=md0
mb=2304M
limit=360
count -serial "file:$out/guest.serial" \
    -device loader,file=storage/pci.bin,addr=0x40200000,cpu-num=0,force-raw=on \
    -device loader,file=guest/KernelCache.raw,addr=0x63004000,force-raw=on \
    -device loader,file=recovery/md.adt,addr=0x68000000,force-raw=on \
    -device loader,file=recovery/md.args,addr=0x68040000,force-raw=on \
    -device loader,file=recovery/restore.img,addr=0x68400000,force-raw=on \
    -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,conditional-intr-mapping=on,msi=off,msix=off \
    -device usb-kbd,bus=xhci.0,port=2 -device usb-tablet,bus=xhci.0,port=3
grep -q 'md0s1 mount-complete volume ramdisk' "$out/guest.serial"
sha256sum -c recovery.sha
