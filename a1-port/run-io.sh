#!/bin/sh
# Isolated, empty-media peripheral test. No host devices or bridging.
set -eu
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$#" -le 1 && test "$(uname -m)" = aarch64 || exit 2
for d in . storage usb-run guest; do test "$(stat -f -c %T "$d")" = tmpfs; done
sha256sum -c storage.sha
sha256sum -c devices.sha
(cd usb-run && sha256sum -c SHA256SUMS >/dev/null)
img=storage/empty.img
test -f "$img" && test ! -L "$img" && test "$(stat -c %s "$img")" = 33554432 || exit 1
disk=$(sha256sum "$img")
test "$(cat storage/empty.sha)" = "${disk%% *}  empty.img"
chmod 700 usb-run/qemu-system-aarch64
out=$(mktemp -d ./trial.XXXXXX)
echo "Trial directory $out"
cat storage/events.ctl >"$out/events"
printf '%s\n' virtio_queue_notify virtio_pci_notify virtio_pci_notify_write >>"$out/events"
fw=storage/pci.bin
tree=storage/pci.adt
args=storage/io.args
if [ "$#" = 1 ]; then
    echo "$1" | grep -Eq '^20[0-9]{2}-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]$'
    test "$(stat -f -c %T rtc)" = tmpfs
    sha256sum -c rtc.sha
    sha256sum -c io-clock.sha
    fw=rtc/rtc.bin
    tree=rtc/io.adt
    args=rtc/io.args
    cat rtc/events >>"$out/events"
    echo "$1" >"$out/utc"
    set -- -rtc "base=$1,clock=vm"
fi
ulimit -f 32000
rc=0
LD_LIBRARY_PATH="$PWD/usb-run" timeout -k 2 185 ./usb-run/qemu-system-aarch64 "$@" \
    -machine virt,virtualization=on,gic-version=3,highmem=off \
    -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
    -accel tcg,thread=single -m 1792M -smp 1 -nodefaults -nographic -monitor none -no-reboot \
    -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,p2=6,p3=4,conditional-intr-mapping=on,msi=off,msix=off \
    -device usb-kbd,bus=xhci.0,port=2 -device usb-tablet,bus=xhci.0,port=3 \
    -netdev user,id=ecm,restrict=on -netdev user,id=pci,restrict=on \
    -object "filter-dump,id=ecap,netdev=ecm,file=$out/ecm.pcap" \
    -object "filter-dump,id=pcap,netdev=pci,file=$out/pci.pcap" \
    -device usb-net,bus=xhci.0,port=4,netdev=ecm,mac=52:54:00:35:76:02,serial=A1ECM \
    -device virtio-net-pci-non-transitional,bus=pcie.0,addr=2,romfile=,netdev=pci,mac=52:54:00:35:76:04 \
    -audiodev none,id=quiet -device usb-audio,bus=xhci.0,port=5,audiodev=quiet,debug=1 \
    -serial "file:$out/guest.serial" \
    -device "loader,file=$fw,addr=0x40200000,cpu-num=0,force-raw=on" \
    -device loader,file=guest/KernelCache.raw,addr=0x63004000,force-raw=on \
    -device "loader,file=$tree,addr=0x68000000,force-raw=on" \
    -device "loader,file=$args,addr=0x68040000,force-raw=on" \
    -drive if=none,id=probe,file=storage/empty.img,format=raw,readonly=on \
    -device usb-storage,bus=xhci.0,port=1,drive=probe,serial=A1PROBE \
    -trace "events=$out/events,file=$out/device.trace" >"$out/device.log" 2>&1 || rc=$?
echo "$rc" >"$out/status"
test "$(sha256sum "$img")" = "$disk"
echo "QEMU exit $rc"
wc -c "$out"/*.pcap
test "$rc" = 124
grep -q 'hfs: mounted A1EMPTY' "$out/guest.serial"
