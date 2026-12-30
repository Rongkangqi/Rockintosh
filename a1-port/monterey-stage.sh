#!/bin/sh
# SPDX-License-Identifier: MIT
# Run from the verified m12 directory. Prints the private path only on success.
set -eu
umask 077
ulimit -c 0
test "$#" = 0
test "$(id -u)" = 0
test "$(stat -c %u:%a:%F .)" = 0:700:directory
test "$(stat -f -c %T .)" = tmpfs
test "$(pwd -P)" = "$PWD"
test "$(basename "$PWD")" = m12
test "$(cat ../port)" = A1-COM8-LIVE
test ! -e active
test "$(stat -c %u:%a:%F /userdata)" = 0:755:directory
test "$(readlink -f /userdata)" = /userdata
sha256sum -c m12local.sha >/dev/null
sh cycle-check.sh before >/dev/null
test "$(df -k /userdata | awk 'END{print $4}')" -gt 1048576
test "$(sha256sum ../usb-run/SHA256SUMS|cut -d' ' -f1)" = 0681cfecb76a9c236b256b97c98fc82a4905e58b2bea44e61f88c9c36affcaf8
(cd ../usb-run && sha256sum -c SHA256SUMS >/dev/null)
libs=$(awk '{print "usb-run/"$2}' ../usb-run/SHA256SUMS)
images='monterey-view.elf ctx.bin context-qemu paired.so KernelCache.raw restore.img large.adt large.args recovery.tc'
for f in $images; do
    test ! -L "$f"
    hash=$(awk -v f="$f" '$2==f || $2=="./"f {print $1}' monterey.sha)
    test "$(sha256sum "$f" |cut -d' ' -f1)" = "$hash"
done
for f in cycle-check.sh cycle-control.sh cycle-init.sh local-session.sh; do sh -n "$f"; done
src=$PWD
stage=$(mktemp -d /userdata/.a1-local.XXXXXX)
cd "$stage"
mkdir usb-run
files="cycle-init.sh cycle-control.sh m12menu.elf local-session.sh monterey.sha $images"
for f in $files; do cp "$src/$f" "$f"; done
for f in offline.elf port usb-run/SHA256SUMS $libs; do cp "$src/../$f" "$f"; done
all="$files offline.elf port usb-run/SHA256SUMS $libs"
for f in $files; do cmp "$src/$f" "$f"; done
for f in offline.elf port usb-run/SHA256SUMS $libs; do cmp "$src/../$f" "$f"; done
sha256sum $all >local.sha
echo pending >anchor
chmod 400 $all local.sha anchor
chmod 500 offline.elf context-qemu monterey-view.elf m12menu.elf
sha256sum -c local.sha >/dev/null
sh cycle-control.sh check >/dev/null
sync
echo "$stage"
