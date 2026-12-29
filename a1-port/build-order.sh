#!/bin/sh
# Incremental variant built in a private --frame directory. Keep the base executable.
set -eu
umask 077
test "$#" = 1
here=$(dirname "$(realpath "$0")")
cd "$1"
test ! -e order-qemu
test -f frame-qemu
test "$(sha256sum frame-qemu | cut -d' ' -f1)" = "$(cut -d' ' -f1 frame.sha)"
test "$(sha256sum qemu-11.1.4/hw/intc/arm_gicv2m.c | cut -d' ' -f1)" = 66de3ab4207681ad007cf968eb54c7f5b3497784abb6ca36d5d839b647259ddb
. ./env.sh
export PYTHONHASHSEED=0
python3 -B "$here/prepare_order.py" qemu-11.1.4
ninja -C build-a1 -j6 qemu-system-aarch64
"$cross"strip --strip-unneeded -o order-qemu build-a1/qemu-system-aarch64
sha256sum order-qemu | sed 's/  order-qemu$/  volume\/order-qemu/' > order.sha
cat order.sha
