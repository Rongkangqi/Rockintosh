#!/bin/sh
# SPDX-License-Identifier: MIT
# Sourced by run-a64.sh only after the read-only source and new ASR target.
test "$mode" = install-shadow && test "$restore" = yes && test "$media" = yes || exit 2
test "$(stat -f -c %T "$out")" = tmpfs
test "$(df -k . | awk 'END {print $4}')" -gt 1048576
cow="$out/cow.raw"
test ! -e "$cow" && test ! -L "$cow" || exit 2
truncate -s 536870912 "$cow"
test "$(stat -c %u:%h:%a:%s:%b "$cow")" = 0:1:600:536870912:0
{
    printf '%s' A1-Rockintosh-COW-ONLY-21G115
    i=0
    while test "$i" -lt 483; do printf '\n'; i=$((i+1)); done
} >"$out/cow-tag"
test "$(wc -c <"$out/cow-tag")" -eq 512
dd if="$out/cow-tag" of="$cow" bs=512 count=1 conv=notrunc 2>/dev/null
test "$(stat -c %s "$cow")" = 536870912
set -- "$@" -drive "if=none,format=raw,id=cow,file=$cow" \
    -device usb-storage,bus=xhci.0,port=3,drive=cow,serial=A1COW

# Literal-only commands. Wait for a shell result, never for a possible echo.
shadow_step() {
    send_line "$1"
    await_reply "^$2-[0-9]+-$3"
    grep -q "^$2-0-$3" "$out/serial"
}

shadow_source() {
    shadow_step 'test "$(/bin/dd if=/dev/rdisk$h bs=512 count=1)" = A1-Rockintosh-COW-ONLY-21G115 && /sbin/newfs_hfs -v A1Shadow /dev/rdisk$h;echo A1FMT-$?-$((47*11))' A1FMT 517 || return 1
    shadow_step '/sbin/mount_hfs /dev/disk$h /mnt7;echo A1BUF-$?-$((47*13))' A1BUF 611 || return 1
    shadow_step 'test -w /mnt7 && test ! -e /mnt7/A1.shadow && /usr/sbin/hdik /mnt8/System.dmg -nomount -shadow /mnt7/A1.shadow;echo A1HD-$?-$((41*23))' A1HD 943 || return 1
    send_line 'echo A1DISKS /dev/disk*;echo A1MAP-$((41*29))'
    await_reply '^A1MAP-1189'
    grep -q '^A1DISKS .* /dev/disk4s2 /dev/disk5 /dev/disk5s1' "$out/serial" || return 1
    shadow_step '/sbin/mount_apfs /dev/disk5s1 /mnt9;echo A1AP-$?-$((41*31))' A1AP 1271 || return 1
    shadow_step '/sbin/mount;/usr/bin/stat -f "A1BEFORE %z" /mnt7/A1.shadow;echo A1VIEW-$?-$((47*17))' A1VIEW 799 || return 1
    grep -q '^/dev/disk5s1 on /mnt9 (apfs,' "$out/serial" || return 1
    # ASR decides whether a mounted source is suitable. Keep all default checks.
    shadow_step '/usr/sbin/asr restore --source /mnt9 --target /dev/disk3 --verbose;echo A1ASR-$?-$((43*23))' A1ASR 989 || :
    shadow_step 'echo A1POST /dev/disk*;/sbin/mount;echo A1LIST-$?-$((43*29))' A1LIST 1247
}

shadow_target() {
    shadow_step '/sbin/mount;/usr/bin/stat -f "A1SIZE %z" /mnt8/System.dmg;echo A1SZ-$?-$((41*19))' A1SZ 779 || return 1
    grep -q '^A1SIZE 12513842166' "$out/serial" || return 1
    grep -q '^/dev/disk[012] on /mnt8 (hfs, local, read-only)' "$out/serial" || return 1
    shadow_step 'test "$(/bin/dd if=/dev/rdisk$d bs=512 count=1)" = A1-Rockintosh-ASR-ONLY-21G115 && /sbin/newfs_apfs -v A1Target /dev/rdisk$d;echo A1DST-$?-$((43*17))' A1DST 731 || return 1
    shadow_step 'test -b /dev/disk3 && test -b /dev/disk3s1 && test ! -e /dev/disk4 && test ! -e /dev/disk3s2;echo A1NX-$?-$((43*19))' A1NX 817 || return 1
    shadow_source
}

run_shadow() {
    send_line 'd=x;h=x;for n in 0 1 2;do case "$(/bin/dd if=/dev/rdisk$n bs=512 count=1)" in A1-Rockintosh-ASR-ONLY-21G115)d=$n;;A1-Rockintosh-COW-ONLY-21G115)h=$n;;esac;done;echo A1TAG-$d-$h-$((43*11))'
    await_reply '^A1TAG-[x012]-[x012]-473'
    if grep -q '^A1TAG-[012]-[012]-473' "$out/serial" &&
       shadow_step 's=$((3-d-h));test "$d" != "$h" && test -b /dev/md0 && test ! -e /dev/disk3 && /sbin/mount_hfs -o rdonly /dev/disk$s /mnt8;echo A1SRC-$?-$((43*13))' A1SRC 559; then
        shadow_target || :
        if grep -q '^A1AP-0-1271' "$out/serial"; then
            shadow_step '/sbin/umount /mnt9;echo A1UA-$?-$((41*43))' A1UA 1763 || :
        fi
        if grep -q '^A1HD-0-943' "$out/serial"; then
            shadow_step '/usr/sbin/hdik -e /dev/disk4;echo A1EJ-$?-$((41*47))' A1EJ 1927 || :
        fi
        if grep -q '^A1BUF-0-611' "$out/serial"; then
            shadow_step '/usr/bin/stat -f "A1AFTER %z" /mnt7/A1.shadow;echo A1FILE-$?-$((47*19))' A1FILE 893 || :
            shadow_step '/sbin/umount /mnt7;echo A1UB-$?-$((47*23))' A1UB 1081 || :
        fi
        if grep -q '^A1DST-0-731' "$out/serial"; then
            shadow_step '/sbin/fsck_apfs -n /dev/rdisk$d;echo A1CHECK-$?-$((43*31))' A1CHECK 1333 || :
        fi
        shadow_step '/sbin/umount /mnt8;echo A1UH-$?-$((41*59))' A1UH 2419 || :
    fi
    send_line 'echo A1END-$((7*127))'
}
