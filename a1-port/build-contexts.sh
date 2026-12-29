#!/bin/sh
# Start with our independent --monterey build, never modify a lab clock build.
set -eu
umask 077
here=$(dirname "$(realpath "$0")")
cd "$1"
test ! -e context-qemu
sha256sum -c monterey-qemu.sha
src=qemu-11.1.4/hw/arm
printf '%s  %s\n' 7b305fcffe28b3a0dbb57691e791c4166991214745a24017801200a0df8de1f6 "$src/virt.c" | sha256sum -c -
test ! -e "$src/a1-contexts.h"
cp "$here/a1-contexts.h" "$src/"
sed -i '/^static void create_rtc(/i #include "a1-contexts.h"
    /^    create_rtc(vms);/a\    a1_contexts_init(machine);
' "$src/virt.c"
. ./env.sh
export PYTHONHASHSEED=0
ninja -C build-a1 -j6 qemu-system-aarch64
"$cross"strip --strip-unneeded -o context-qemu build-a1/qemu-system-aarch64
sha256sum context-qemu > context-qemu.sha
cat context-qemu.sha
