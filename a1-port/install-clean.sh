#!/bin/sh
# SPDX-License-Identifier: MIT
# Remove only the still-empty scratch target from an unsuccessful ASR test.
set -eu
test "$#" = 1
test "$(id -u)" = 0
test "$(basename "$PWD")" = m12
test "$(pwd -P)" = "$PWD"
test "$(stat -f -c %T .)" = tmpfs
test "$(stat -c %u:%a .)" = 0:700
test "$(cat ../port)" = A1-COM8-LIVE
test "$(awk '$5=="/userdata"{print $3,$(NF-2)}' /proc/self/mountinfo)" = "179:8 ext4"
test "$(stat -c %u:%a:%F /userdata)" = 0:755:directory
test "$(readlink -f /userdata)" = /userdata
test -f install-stage && test ! -L install-stage || exit 2
echo "$1" | grep -Eq '^\./test\.[A-Za-z0-9]{6}$'
test "${#1}" = 13
test -d "$1" && test ! -L "$1" || exit 2
test "$(stat -c %u:%a "$1")" = 0:700
test "$(cat "$1/rc")" = 0
grep -Eq '^A1ASR-[1-9][0-9]*-989' "$1/serial"
grep -q '^A1CHECK-0-1333' "$1/serial"
grep -q '^A1UH-0-2419' "$1/serial"
test "$(cat "$1/sectors")" -lt 262144
test "$(cat "$1/medium")" = '179:8 ext4 25769803776 direct'
mkdir active
trap 'rmdir active' EXIT
if pidof m12-io-qemu m12-a64-qemu >/dev/null; then exit 2; fi
stage=$(cat install-stage)
echo "$stage" | grep -Eq '^/userdata/\.a1-install\.[a-zA-Z0-9]{6}$'
test "$(readlink -f "$stage")" = "$stage"
test "$(stat -c %u:%a:%F "$stage")" = 0:700:directory
test "$(stat -c %d "$stage")" = "$(stat -c %d /userdata)"
test "$(ls -A "$stage")" = target.raw
disk="$stage/target.raw"
test -f "$disk" && test ! -L "$disk" || exit 2
test "$(stat -c %u:%h:%a:%s "$disk")" = 0:1:600:25769803776
test "$(stat -c %d:%i "$disk")" = "$(cat "$1/identity")"
test "$(stat -c %b "$disk")" = "$(cat "$1/sectors")"
test "$(sha256sum "$disk" | cut -c1-64)" = "$(cat "$1/disk-sha")"
rm "$disk"
rmdir "$stage"
rm install-stage
sync
echo "private test file removed"
