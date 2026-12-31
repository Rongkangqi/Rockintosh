#!/bin/sh
# SPDX-License-Identifier: MIT
# Sourced for the local System disk only after install-readback checks the immutable base.
case "$mode:$media:$restore" in
    layout-write:yes:no|layout-read:yes:no|layout-boot:no:no|seal-dry:yes:no|seal-meta:yes:no|seal-apply:yes:no|seal-tree:yes:no) ;;
    *) exit 2 ;;
esac
test "$(stat -f -c %T "$out")" = tmpfs
test "$(df -k .|awk 'END{print $4}')" -gt 1048576
case "$mode" in
    layout-write)
        test ! -e layout-stage && test ! -L layout-stage || exit 2
        filecheck empty.qcow2 c1b06086b173c86242dab51cbc7c3196079e00c91767270785b7669c518c4437
        layer="$out/layout.qcow2"
        test ! -e "$layer" && test ! -L "$layer" || exit 2
        cp empty.qcow2 "$layer"
        chmod 600 "$layer"
        filecheck "$layer" c1b06086b173c86242dab51cbc7c3196079e00c91767270785b7669c518c4437
        test "$(stat -c %s "$layer")" = 196992
        layer_ro=off
        echo "$out" >layout-stage ;;
    layout-read|layout-boot|seal-dry|seal-meta|seal-apply|seal-tree)
        test -f layout-stage && test ! -L layout-stage || exit 2
        writer_dir=$(cat layout-stage)
        test "$(printf '%s' "$writer_dir"|wc -c)" = 13
        echo "$writer_dir" | grep -Eq '^\./test\.[a-zA-Z0-9]{6}$'
        test -d "$writer_dir" && test ! -L "$writer_dir" || exit 2
        test "$(stat -c %u:%a "$writer_dir")" = 0:700
        test "$(cat "$writer_dir/checked")" = identical
        test "$(cat "$writer_dir/rc")" = 0
        test "$(cat "$writer_dir/base-sha")" = "$expected"
        test "$(cat "$writer_dir/access")" = "base=ro delta_ro=off"
        grep -q '^A1PUT-0-1027' "$writer_dir/serial"
        grep -q '^A1GET-0-1106' "$writer_dir/serial"
        grep -q '^A1DATAU-0-1185' "$writer_dir/serial"
        grep -q '^A1CHECK-0-1343' "$writer_dir/serial"
        grep -q '^A1END-889' "$writer_dir/serial"
        layer="$writer_dir/layout.qcow2"
        layer_hash=$(cat "$writer_dir/layer-sha")
        filecheck "$layer" "$layer_hash"
        layer_ro=on ;;
    *) exit 2 ;;
esac
test "$(stat -c %d "$layer")" = "$(stat -c %d .)"
test "$(stat -c %u:%h:%a "$layer")" = 0:1:600
test "$(stat -c %s "$layer")" -lt 268435456
if test "$mode" = seal-dry || test "$mode" = seal-meta || test "$mode" = seal-apply || test "$mode" = seal-tree; then
    original_layer=$layer
    if test "$mode" = seal-apply || test "$mode" = seal-tree; then
        # Source files already checked. Only the new regular file may be opened writable.
        test "$(df -k /userdata | awk 'END{print $4}')" -gt 16777216
        copydir=$(mktemp -d /userdata/.a1-seal.XXXXXX)
        test "$(readlink -f "$copydir")" = "$copydir"
        test "$(stat -c %u:%a:%F "$copydir")" = 0:700:directory
        test "$(stat -c %d "$copydir")" = "$(stat -c %d /userdata)"
        echo "$copydir" >"$out/copydir"
        layer="$copydir/layout.qcow2"
    else
        layer="$out/layout.qcow2"
    fi
    test ! -e "$layer" && test ! -L "$layer" || exit 2
    cp "$original_layer" "$layer"
    chmod 600 "$layer"
    test "$(stat -c %u:%h:%a "$layer")" = 0:1:600
    filecheck "$layer" "$layer_hash"
    echo "$layer_hash" >"$out/source-sha"
    layer_ro=off
fi
layer_id=$(stat -c %d:%i "$layer")
echo "$expected" >"$out/base-sha"
set -- "$@" -S \
    -blockdev "driver=file,filename=$disk,node-name=basefile,read-only=on,cache.direct=on" \
    -blockdev driver=raw,file=basefile,node-name=base,read-only=on \
    -blockdev "driver=file,filename=$layer,node-name=deltafile,read-only=$layer_ro" \
    -blockdev "driver=qcow2,file=deltafile,backing=base,node-name=combined,read-only=$layer_ro" \
    -device usb-storage,bus=xhci.0,port=1,drive=combined,serial=A1LAYOUT
limit=10800

# Guest starts paused. Only continue after inspecting QEMU's actual file descriptors.
layer_access() {
    q=$(pidof m12-a64-qemu) || return 1
    test "$(readlink -f /proc/"$q"/cwd)" = "$PWD" || return 1
    test "$(readlink -f /proc/"$q"/exe)" = "$PWD/m12-a64-qemu" || return 1
    base_open=no
    delta_open=no
    for fd in /proc/"$q"/fd/*; do
        object=$(stat -L -c %d:%i "$fd" 2>/dev/null) || continue
        if test "$object" = "$(cat "$trial/identity")"; then
            perm=0
            base_open=yes
        elif test "$object" = "$layer_id"; then
            perm=2
            if test "$layer_ro" = on; then perm=0; fi
            delta_open=yes
        else
            continue
        fi
        flags=$(awk '/^flags:/{print $2}' /proc/"$q"/fdinfo/"${fd##*/}") || return 1
        case "$flags" in *[0-7]) test "$((flags & 3))" = "$perm" || return 1 ;; *) return 1 ;; esac
    done
    test "$base_open:$delta_open" = yes:yes
}

layer_start() {
    i=0
    while test "$i" -lt 25; do
        sleep 1
        if layer_access; then
            echo "base=ro delta_ro=$layer_ro" >"$out/access"
            echo '{"execute":"cont"}' >&3
            return 0
        fi
        i=$((i+1))
    done
    echo refused >"$out/access"
    echo '{"execute":"quit"}' >&3
    return 1
}

layer_done() {
    test -f "$layer" && test ! -L "$layer" || exit 2
    test "$(stat -c %d:%i "$layer")" = "$layer_id"
    test "$(stat -c %u:%h:%a "$layer")" = 0:1:600
    if test "$mode" = seal-apply || test "$mode" = seal-tree; then
        sync
        test "$(stat -c %s "$layer")" -lt 6442450944
        stat -c %d:%i "$layer" >"$out/copy-id"
    else
        test "$(stat -c %s "$layer")" -lt 268435456
    fi
    test "$(cat "$out/access")" = "base=ro delta_ro=$layer_ro"
    if test "$mode" = seal-dry || test "$mode" = seal-meta || test "$mode" = seal-apply || test "$mode" = seal-tree; then filecheck "$original_layer" "$layer_hash"; fi
    if test "$layer_ro" = on; then filecheck "$layer" "$layer_hash"; fi
    sha256sum "$layer" | cut -c1-64 >"$out/layer-sha"
}

layout_step() {
    send_line "$1"
    await_reply "^$2-[0-9]+-$3"
    grep -q "^$2-0-$3" "$out/serial"
}


layout_guest() {
    layout_step 'echo A1DEV /dev/disk*;test -b /dev/md0 && test -b /dev/disk1s1 && test -b /dev/disk1s2 && test ! -e /dev/disk2;echo A1DEVOK-$?-$((79*2))' A1DEVOK 158 || return 1
    layout_step '/sbin/mount_apfs -o rdonly /dev/disk1s2 /mnt8;echo A1SYSRO-$?-$((79*3))' A1SYSRO 237 || return 1
    layout_step '/sbin/mount;cat /mnt8/System/Library/CoreServices/SystemVersion.plist;echo A1VERS-$?-$((79*4))' A1VERS 316 || return 1
    layout_step '/sbin/umount /mnt8;echo A1SYSU-$?-$((79*5))' A1SYSU 395 || return 1
    grep -Fq '/dev/disk1s2 on /mnt8 (apfs, local, read-only, journaled)' "$out/serial" || return 1
    grep -Fq '<string>21G115</string>' "$out/serial" || return 1
    if test "$mode" = layout-write; then
        layout_step 'test ! -e /dev/disk1s3 && /sbin/newfs_apfs -A -v A1Data -R d /dev/disk1;echo A1DATA-$?-$((79*6))' A1DATA 474 || return 1
        layout_step '/sbin/newfs_apfs -A -v Preboot -R b /dev/disk1;echo A1PRE-$?-$((79*7))' A1PRE 553 || return 1
        layout_step '/sbin/newfs_apfs -A -v Recovery -R r /dev/disk1;echo A1REC-$?-$((79*8))' A1REC 632 || return 1
        layout_step '/sbin/newfs_apfs -A -v VM -R v /dev/disk1;echo A1VM-$?-$((79*9))' A1VM 711 || return 1
    fi
    layout_step 'echo A1POST /dev/disk*;test -b /dev/disk1s3 && test -b /dev/disk1s4 && test -b /dev/disk1s5 && test -b /dev/disk1s6 && test ! -e /dev/disk1s7;echo A1MAP-$?-$((79*10))' A1MAP 790 || return 1
    if test "$mode" = layout-write; then
        layout_step '/sbin/mount_apfs /dev/disk1s3 /mnt8;echo A1DATAM-$?-$((79*11))' A1DATAM 869 || return 1
    else
        layout_step '/sbin/mount_apfs -o rdonly /dev/disk1s3 /mnt8;echo A1DATAM-$?-$((79*11))' A1DATAM 869 || return 1
    fi
    layout_step '/sbin/mount;echo A1PROOF-$?-$((79*12))' A1PROOF 948 || return 1
    if test "$mode" = layout-write; then
        grep -Fq '/dev/disk1s3 on /mnt8 (apfs, local, journaled)' "$out/serial" || return 1
        layout_step '(umask 077;set -C;test ! -e /mnt8/.a1-data && echo A1-RK3576-DATA-21G115 >/mnt8/.a1-data);echo A1PUT-$?-$((79*13))' A1PUT 1027 || return 1
    else
        grep -Fq '/dev/disk1s3 on /mnt8 (apfs, local, read-only, journaled)' "$out/serial" || return 1
    fi
    layout_step 'test "$(cat /mnt8/.a1-data)" = A1-RK3576-DATA-21G115;echo A1GET-$?-$((79*14))' A1GET 1106 || return 1
    layout_step 'cd /;/sbin/umount /mnt8;echo A1DATAU-$?-$((79*15))' A1DATAU 1185 || return 1
    if test "$mode" = layout-write; then
        layout_step '/sbin/fsck_apfs -n /dev/rdisk0;echo A1CHECK-$?-$((79*17))' A1CHECK 1343 || return 1
    fi
}
