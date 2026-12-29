#!/bin/sh
# Run after --input and build-order.sh in a private SDK workspace.
set -eu
umask 077
test "$#" = 1
here=$(dirname "$(realpath "$0")")
cd "$1"
test -f order-qemu && test ! -e input-qemu || exit 2
test "$(sha256sum order-qemu | cut -d' ' -f1)" = "$(cut -d' ' -f1 order.sha)"
grep -qx 'CONFIG_VIRTIO_INPUT=y' build-a1/aarch64-softmmu-config-devices.mak
if grep -qx 'CONFIG_VIRTIO_INPUT_HOST=y' build-a1/aarch64-softmmu-config-devices.mak; then exit 3; fi
. ./env.sh
export PYTHONHASHSEED=0
python3 -B "$here/observe_rx.py" qemu-11.1.4
ninja -C build-a1 -j6 qemu-system-aarch64
"$cross"strip --strip-unneeded -o input-qemu build-a1/qemu-system-aarch64
sha256sum input-qemu | sed 's/  input-qemu$/  volume\/input-qemu/' > input.sha
cat input.sha
