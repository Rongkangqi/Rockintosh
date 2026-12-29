#!/bin/sh
# Run under A1 Buildroot with this file, run/ and guest/ in a private tmpfs.
set -eu
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$(uname -m)" = aarch64
test "$(stat -f -c %T .)" = tmpfs
chmod 700 run/qemu-system-aarch64
( cd run && sha256sum -c SHA256SUMS >/dev/null )
sha256sum -c guest.sha
uname -rm
tr -d '\000' </proc/device-tree/model
echo
sha256sum guest/*
if [ "${1-}" = "--panel" ]; then
    test "$(cat /sys/class/drm/card0-DSI-1/status)" = connected
    test "$(head -1 /sys/class/drm/card0-DSI-1/modes)" = 480x800
    test -x ./panel.elf
    ram=$(mktemp "$PWD/a1ram.XXXXXX")
    trap 'rm -f "$ram"' EXIT
    truncate -s 1879048192 "$ram"
    XDG_RUNTIME_DIR=/var/run WAYLAND_DISPLAY=wayland-0 ./panel.elf "$ram" &
    viewer=$!
    trap 'kill -TERM "$viewer" 2>/dev/null || true; wait "$viewer" || true; rm -f "$ram"' EXIT
    backend=",memory-backend=virtual_ram"
    set -- -object "memory-backend-file,id=virtual_ram,size=1792M,mem-path=$ram,share=on"
else
    test "$#" = 0
    backend=""
fi
export LD_LIBRARY_PATH="$PWD/run"
./run/qemu-system-aarch64 --version
# An isolated single-core VM. No host storage or NIC is attached.
timeout -k 2 90 ./run/qemu-system-aarch64 "$@" \
    -machine "virt,virtualization=on,gic-version=3,highmem=off$backend" \
    -cpu max,pauth=on,pauth-impdef=off -accel tcg,thread=single \
    -m 1792M -smp 1 -nodefaults -nographic -monitor none -serial stdio \
    -nic none -no-reboot \
    -device loader,file=guest/virt.bin,addr=0x40200000,cpu-num=0,force-raw=on \
    -device loader,file=guest/KernelCache.raw,addr=0x63004000,force-raw=on \
    -device loader,file=guest/virt.adt,addr=0x68000000,force-raw=on \
    -device loader,file=guest/virt.args,addr=0x68040000,force-raw=on
