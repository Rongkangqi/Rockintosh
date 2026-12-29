#!/bin/sh
# Run in a private tmpfs on the A1. Only a 32 MiB regular test image is exposed.
set -eu
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$#" -le 1
case "${1-}" in
    "") name=probe; args=pci; limit=180 ;;
    --empty-hfs) name=empty; args=hfs; limit=230 ;;
    *) exit 2 ;;
esac
img="storage/$name.img"
test "$(uname -m)" = aarch64
test "$(stat -f -c %T .)" = tmpfs
test "$(stat -f -c %T storage)" = tmpfs
test -f "$img" && test ! -L "$img" || exit 1
test "$(stat -c %s "$img")" = 33554432
sha256sum -c storage.sha
( cd usb-run && sha256sum -c SHA256SUMS >/dev/null )
disk=$(sha256sum "$img")
test "$(cat "storage/$name.sha")" = "${disk%% *}  $name.img"
echo "$disk"
uname -rm
tr -d '\000' </proc/device-tree/model
echo
chmod 700 usb-run/qemu-system-aarch64
export LD_LIBRARY_PATH="$PWD/usb-run"
./usb-run/qemu-system-aarch64 --version
out=$(mktemp -d ./trial.XXXXXX)
echo "Trial directory $out"
ulimit -f 12000
rc=0
timeout -k 2 "$limit" ./usb-run/qemu-system-aarch64 \
    -machine virt,virtualization=on,gic-version=3,highmem=off \
    -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
    -accel tcg,thread=single -m 1792M -smp 1 -nodefaults -nographic \
    -monitor none -serial stdio -nic none -no-reboot \
    -device loader,file=storage/pci.bin,addr=0x40200000,cpu-num=0,force-raw=on \
    -device loader,file=guest/KernelCache.raw,addr=0x63004000,force-raw=on \
    -device loader,file=storage/pci.adt,addr=0x68000000,force-raw=on \
    -device "loader,file=storage/$args.args,addr=0x68040000,force-raw=on" \
    -drive "if=none,id=probe,file=$img,format=raw,readonly=on" \
    -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,conditional-intr-mapping=on,msi=off,msix=off \
    -device usb-storage,bus=xhci.0,port=1,drive=probe,serial=A1PROBE \
    -device usb-kbd,bus=xhci.0,port=2 -device usb-tablet,bus=xhci.0,port=3 \
    -trace "events=storage/events,file=$out/disk.trace" >"$out/guest.serial" 2>&1 || rc=$?
test "$(sha256sum "$img")" = "$disk"
echo "QEMU exit $rc"
grep 'scsi_disk_dma_command_' "$out/disk.trace" || true
exit "$rc"
