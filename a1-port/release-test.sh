#!/bin/sh
# SPDX-License-Identifier: MIT
# Two unmodified release payloads and their original ticket on a private HFS+ disk.
test "$media" = yes && test "$restore" = no || exit 2
release_hash=7d404aca2c937e1d013475c78fa66ae27cfa6ed1a9aaaa75ba3c7f9a4cc771cd
release_disk=release.hfs
release_bytes=33554432
if test "$mode" = seal-meta || test "$mode" = seal-apply || test "$mode" = seal-tree; then
    release_disk=metadata.hfs
    release_bytes=134217728
    release_hash=3088bd5d5d28888009c3c7acc9f3bf742f42826c6ba40ec7c76a03a3a11af136
fi
filecheck "$release_disk" "$release_hash"
test "$(stat -c %u:%h:%s "$release_disk")" = "0:1:$release_bytes"
set -- "$@" -drive if=none,id=delivery,file="$release_disk",format=raw,readonly=on \
    -device usb-storage,bus=xhci.0,port=2,drive=delivery,serial=A1RELEASE
limit=28800
if test "$mode" = seal-dry || test "$mode" = seal-meta || test "$mode" = seal-apply; then limit=129600; fi
if test "$mode" = seal-apply || test "$mode" = seal-tree; then limit=345600; fi

release_step() {
    send_line "$1"
    await_reply "^$2-[0-9]+-$3"
    grep -q "^$2-0-$3" "$out/serial"
}

release_open() {
    release_step 'echo A1NODES /dev/disk*;test -b /dev/md0 && test -b /dev/disk2 && test ! -e /dev/disk3 && cd /System/Library/Filesystems/apfs.fs/Contents/Resources;echo A1DEV-$?-$((97*2))' A1DEV 194 || return 1
    # Find the read-only HFS medium independently of USB enumeration.
    release_step 'h=x;for n in 0 1 2;do if test ! -e /dev/disk${n}s1 && /sbin/mount_hfs -o rdonly /dev/disk$n /mnt8;then h=$n;break;fi;done;test "$h" != x;echo A1HFS-$?-$((97*3))' A1HFS 291 || return 1
    release_step '/sbin/mount;/usr/bin/stat -f "A1FILE %z %N" /mnt8/Base.img4 /mnt8/System.img4;echo A1FILES-$?-$((97*4))' A1FILES 388 || return 1
    grep -Eq '^/dev/disk[012] on /mnt8 \(hfs, local, read-only\)' "$out/serial" || return 1
    grep -q '^A1FILE 4319 /mnt8/Base.img4' "$out/serial" || return 1
    grep -q '^A1FILE 4319 /mnt8/System.img4' "$out/serial" || return 1
}

release_base() {
    # In this two-device configuration the synthesized node follows its physical store.
    release_step 's=x;for n in 0 1 2;do if test -b /dev/disk${n}s1;then s=$n;fi;done;test "$s" != x && test "$s" != "$h" && test ! -e /dev/disk${s}s2;echo A1BASE-$?-$((97*5))' A1BASE 485 || return 1
    release_step '/sbin/mount_apfs -o rdonly /dev/disk${s}s1 /mnt9;echo A1M-$?-$((97*6))' A1M 582 || return 1
    release_step '/sbin/mount;cat /mnt9/System/Library/CoreServices/SystemVersion.plist;echo A1VERS-$?-$((97*7))' A1VERS 679 || return 1
    grep -Eq '^/dev/disk[12]s1 on /mnt9 \(apfs, sealed, local, read-only, journaled\)' "$out/serial" || return 1
    grep -Fq '<string>21G115</string>' "$out/serial" || return 1
    release_step './apfs_checkdigest -q /mnt9/sbin/launchd;echo A1INIT-$?-$((97*8))' A1INIT 776 || :
    release_step './apfs_checkdigest -q /mnt9/usr/libexec/configd;echo A1NET-$?-$((97*9))' A1NET 873 || :
    release_step '/sbin/umount /mnt9;echo A1UM-$?-$((97*10))' A1UM 970 || return 1
    release_step './apfs_checkseal -I /mnt8/Base.img4 /dev/rdisk${s}s1;echo A1SIGNED-$?-$((97*11))' A1SIGNED 1067 || :
    release_step './apfs_checkseal /dev/rdisk${s}s1;echo A1LOCAL-$?-$((97*12))' A1LOCAL 1164 || :
}

# Only Apple's mtree may produce the dictionary. Both input mounts remain read-only.
release_tree() {
    release_step '/usr/bin/stat -f "A1TABLE %z" /mnt8/mtree.txt;echo A1META-$?-$((97*17))' A1META 1649 || return 1
    grep -q '^A1TABLE 88467854' "$out/serial" || return 1
    release_step 'umask 077;/sbin/mount_tmpfs -s 128m /mnt7;echo A1TMP-$?-$((97*20))' A1TMP 1940 || return 1
    release_step '/sbin/mount | /usr/bin/grep /mnt7;test ! -e /mnt7/map.plist && test ! -e /mnt7/log;echo A1NEW-$?-$((97*21))' A1NEW 2037 || return 1
    grep -Eq ' on /mnt7 \(tmpfs[,)]' "$out/serial" || return 1
    release_step '(set -C;/usr/sbin/mtree -m /mnt7/map.plist -f /mnt8/mtree.txt -p /mnt9 >/mnt7/log 2>&1);echo A1BUILD-$?-$((97*22))' A1BUILD 2134 || {
        release_step '/usr/bin/head -c 600 /mnt7/log;echo;echo A1DIAG-$?-$((97*23))' A1DIAG 2231 || :
        return 1
    }
    release_step 'test -s /mnt7/map.plist && /usr/bin/stat -f "A1MAP %z" /mnt7/map.plist && /usr/bin/plutil -lint /mnt7/map.plist;echo A1LINT-$?-$((97*24))' A1LINT 2328 || return 1
    grep -Eq '^A1MAP [1-9][0-9]*' "$out/serial" || return 1
    grep -q '^/mnt7/map.plist: OK' "$out/serial" || return 1
    release_step '/sbin/umount /mnt9;echo A1UM-$?-$((97*10))' A1UM 970 || return 1
    release_step './apfs_sealvolume -y -S -p -T -R /mnt7/map.plist -I /mnt8/System.img4 /dev/rdisk${s}s2;echo A1SEAL-$?-$((97*25))' A1SEAL 2425 || return 1
    release_step './apfs_checkseal -I /mnt8/System.img4 /dev/rdisk${s}s2;echo A1VERIFY-$?-$((97*19))' A1VERIFY 1843 || return 1
}

release_system() {
    # The only APFS store is a fresh delta over the SHA-checked restored disk.
    release_step 's=x;for n in 0 1 2;do if test -b /dev/disk${n}s6;then s=$n;fi;done;test "$s" != x && test "$s" != "$h" && test ! -e /dev/disk${s}s7;echo A1LAY-$?-$((97*14))' A1LAY 1358 || return 1
    release_step '/sbin/mount_apfs -o rdonly /dev/disk${s}s2 /mnt9;echo A1M-$?-$((97*6))' A1M 582 || return 1
    release_step '/sbin/mount;cat /mnt9/System/Library/CoreServices/SystemVersion.plist;echo A1VERS-$?-$((97*7))' A1VERS 679 || return 1
    grep -Eq '^/dev/disk[12]s2 on /mnt9 \(apfs, local, read-only, journaled\)' "$out/serial" || return 1
    grep -Fq '<string>21G115</string>' "$out/serial" || return 1
    if test "$mode" = seal-tree; then
        release_tree || :
        if ! grep -q '^A1UM-' "$out/serial"; then
            release_step '/sbin/umount /mnt9;echo A1UM-$?-$((97*10))' A1UM 970 || return 1
        fi
        if grep -q '^A1TMP-0-1940' "$out/serial"; then
            release_step '/sbin/umount /mnt7;echo A1FREE-$?-$((97*26))' A1FREE 2522 || return 1
        fi
        return 0
    fi
    release_step '/sbin/umount /mnt9;echo A1UM-$?-$((97*10))' A1UM 970 || return 1
    if test "$mode" = seal-meta || test "$mode" = seal-apply; then
        release_step '/usr/bin/stat -f "A1TABLE %z" /mnt8/mtree.txt;echo A1META-$?-$((97*17))' A1META 1649 || return 1
        grep -q '^A1TABLE 88467854' "$out/serial" || return 1
        if test "$mode" = seal-apply; then
            # Only the unmodified mtree and expected Apple Image4 accompany this check.
            release_step './apfs_sealvolume -y -S -p -T -R /mnt8/mtree.txt -I /mnt8/System.img4 /dev/rdisk${s}s2;echo A1APPLY-$?-$((97*18))' A1APPLY 1746 || return 1
            release_step './apfs_checkseal -I /mnt8/System.img4 /dev/rdisk${s}s2;echo A1VERIFY-$?-$((97*19))' A1VERIFY 1843 || return 1
            return 0
        fi
        release_step './apfs_sealvolume -n -p -T -R /mnt8/mtree.txt -I /mnt8/System.img4 /dev/rdisk${s}s2;echo A1DRY-$?-$((97*15))' A1DRY 1455 || :
    else
        release_step './apfs_sealvolume -n -p -T -I /mnt8/System.img4 /dev/rdisk${s}s2;echo A1DRY-$?-$((97*15))' A1DRY 1455 || :
    fi
    release_step './apfs_checkseal /dev/rdisk${s}s2;echo A1AFTER-$?-$((97*16))' A1AFTER 1552 || :
}

release_guest() {
    release_open || return 1
    case "$mode" in
        release-check) release_base || : ;;
        seal-dry|seal-meta|seal-apply|seal-tree) release_system || : ;;
        *) return 1 ;;
    esac
    release_step 'cd /;/sbin/umount /mnt8;echo A1CLOSE-$?-$((97*13))' A1CLOSE 1261 || return 1
}
