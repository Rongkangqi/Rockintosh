#!/bin/sh
# SPDX-License-Identifier: MIT
# Run in m12. Print only counters for a single active install-shadow trial.
set -eu
test "$#" = 1
test "$(pwd -P)" = "$PWD"
test "$(basename "$PWD")" = m12
test "$(stat -f -c %T .)" = tmpfs
test "$(stat -c %u:%a .)" = 0:700
test "$(cat ../port)" = A1-COM8-LIVE
test -d active && test ! -L active || exit 2
test "$(cat active/mode)" = install-shadow
trial=$1
test "$(printf '%s' "$trial"|wc -c)" = 13
echo "$trial" | grep -Eq '^\./test\.[a-zA-Z0-9]{6}$'
test -d "$trial" && test ! -L "$trial" || exit 2
test "$(stat -c %u:%a "$trial")" = 0:700
test "$(cat "$trial/medium")" = '179:8 ext4 25769803776 direct'
test ! -e "$trial/rc"
test -f install-stage && test ! -L install-stage || exit 2
stage=$(cat install-stage)
echo "$stage" | grep -Eq '^/userdata/\.a1-install\.[a-zA-Z0-9]{6}$'
test "$(readlink -f "$stage")" = "$stage"
test "$(stat -c %u:%a:%F "$stage")" = 0:700:directory
test "$(awk '$5=="/userdata"{print $3,$(NF-2)}' /proc/self/mountinfo)" = '179:8 ext4'
target="$stage/target.raw"
cow="$trial/cow.raw"
test -f "$target" && test ! -L "$target" && test -f "$cow" && test ! -L "$cow" || exit 2
test "$(stat -c %d:%i "$target")" = "$(cat "$trial/identity")"
test "$(stat -c %u:%h:%a:%s "$target")" = 0:1:600:25769803776
test "$(stat -c %u:%h:%a:%s "$cow")" = 0:1:600:536870912
test "$(stat -c %d "$target")" = "$(stat -c %d /userdata)"
test "$(stat -c %d "$cow")" = "$(stat -c %d .)"
pidof m12-a64-qemu >/dev/null
printf 'target_KiB=%s overlay_disk_KiB=%s free_KiB=%s ' \
    "$(($(stat -c %b "$target")/2))" "$(($(stat -c %b "$cow")/2))" \
    "$(df -k /userdata | awk 'END{print $4}')"
awk '/^progress [0-9]+ [0-9]+ [0-9]+ [0-9]+ [0-9]+$/ {rd=$5;wr=$6}
     END{printf "reads=%d writes=%d\n",rd,wr}' "$trial/counts"
