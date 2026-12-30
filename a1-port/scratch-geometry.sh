#!/bin/sh
# SPDX-License-Identifier: MIT
# Run after timeout, in the private m12 directory. Export geometry only.
set -eu
umask 077
test "$(id -u)" = 0
test "$(stat -f -c %T .)" = tmpfs
test "$(basename "$PWD")" = m12 && test "$(pwd -P)" = "$PWD"
test "$(stat -c %u:%a .)" = 0:700
test "$(cat ../port)" = A1-COM8-LIVE
test ! -e active
test "$#" = 1
echo "$1" | grep -Eq '^\./test\.[a-zA-Z0-9]{6}$'
test "${#1}" = 13
test -d "$1" && test ! -L "$1" && test "$(stat -c %u:%a "$1")" = 0:700
cd "$1"
test "$(cat rc)" = 124
test -f data.img && test ! -L data.img
test "$(stat -c %u:%h:%a:%s data.img)" = 0:1:600:1073741824
test ! -e geometry && test ! -L geometry
set -C
dd if=data.img of=geometry bs=1 skip=32 count=16 2>/dev/null
test "$(wc -c <geometry)" -eq 16
