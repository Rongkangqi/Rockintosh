#!/bin/bash
# SPDX-License-Identifier: MIT
# Guest write + FLUSH + fresh process readback on one disposable eMMC file.
# Does not open any Apple material or pass a host device into the VM.
set -euo pipefail
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$#" = 0
test "$(id -u)" = 0
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test "$(stat -c %u:%a:%F .)" = 0:700:directory
test "$(stat -c %u:%a:%F /userdata)" = 0:755:directory
test "$(cat /sys/block/mmcblk0/device/type)" = MMC
test "$(cat /sys/class/block/mmcblk0p8/dev)" = '179:8'
test "$(cat /sys/class/block/mmcblk0p8/partition)" = 8
mount_id=$(awk '$5=="/userdata" {n++; if ($3=="179:8" && $4=="/" && $6~/^rw,/ &&
    $7=="-" && $8=="ext4" && $9=="/dev/mmcblk0p8") {ok++; id=$1}}
    END {if (ok==1 && n==1) print id; else exit 1}' /proc/self/mountinfo)
test "$(df -k /userdata | awk 'END {print $4}')" -gt 2097152
for d in . volume usb-run; do
    test ! -L "$d"
    test "$(stat -f -c %T "$d")" = tmpfs
done
sha256sum -c witness.sha >/dev/null
test "$(df -k . | awk 'END {print $4}')" -gt 262144
test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -gt 524288
unset A1_LAB_DEVICE
out=$(mktemp -d ./witness.XXXXXX)
echo "result=$out"
out=$(realpath "$out")
scratch=$(mktemp -d /userdata/.a1-write.XXXXXX)
img="$scratch/probe.raw"
vm=
cleanup() {
    if [ -n "$vm" ]; then
        kill -TERM "$vm" 2>/dev/null || :
        wait "$vm" || :
    fi
    rm -f "$out/cmd" "$out/pid" "$img"
    rmdir "$scratch"
    test ! -e "$scratch"
    echo cleanup=verified >>"$out/report"
}
trap cleanup EXIT
trap 'exit 130' HUP INT TERM
test "$(readlink -f "$scratch")" = "$scratch"
test "$(stat -c %u:%a:%F "$scratch")" = 0:700:directory
test "$(stat -c %d "$scratch")" = "$(stat -c %d /userdata)"
ulimit -f 524288
truncate -s 375390208 "$img"
printf 'A1-BLOCK-BEGIN-v1\n' | dd of="$img" bs=4096 conv=notrunc status=none
test "$(stat -c %u:%h:%s:%F "$img")" = '0:1:375390208:regular file'
partial=47eeb70022cd2fd2c3f9e618a602696c5ffe672df22291f86fad62b55fe75491
first=f562fb7d750d1cded4a66c883d789d4887406d319625574c6e8963a6dd148822
last=7a92b76a494bf56229c0270f613930255cf65b619232e2ec387c001ccced351f
test "$(sha256sum "$img" | cut -d' ' -f1)" = "$partial"
echo "size=375390208 mount=179:8 type=ext4 partial=$partial" >"$out/report"
export HOME="$out" TMPDIR="$out"
for mode in guard rw ro; do
    if [ "$mode" = rw ]; then
        printf 'A1-BLOCK-END-v1\n' | dd of="$img" bs=4096 seek=91647 conv=notrunc status=none
        test "$(sha256sum "$img" | cut -d' ' -f1)" = "$first"
        echo "first=$first" >>"$out/report"
    fi
    if [ "$mode" = ro ]; then ro=on; access=0; chmod 400 "$img"; else ro=off; access=2; fi
    sub=$out/$mode
    mkdir -m 700 "$sub"
    mkfifo "$out/cmd"
    exec 3<>"$out/cmd"
    LD_LIBRARY_PATH=./usb-run timeout -k 2 20 ./volume/input-qemu \
        -machine virt,virtualization=on,gic-version=3,highmem=off,msi=gicv2m \
        -cpu max,cntfrq=62500000 -m 128M -smp 1 -accel tcg,thread=single -nodefaults \
        -nographic -no-reboot -nic none -monitor none -qmp stdio -pidfile "$out/pid" \
        -serial "file:$sub/serial" -global arm-gicv2m.x-apple-frame=on \
        -drive "if=none,id=drive0,file=$img,format=raw,readonly=$ro,cache=none" \
        -device vmapple-virtio-blk-pci,id=a1disk,bus=pcie.0,addr=2,drive=drive0,variant=root,disable-legacy=on,logical_block_size=512,physical_block_size=512,x-a1-order=on \
        -device loader,file=block-test.bin,addr=0x40200000,cpu-num=0,force-raw=on \
        -trace enable=virtio_blk_handle_read -trace enable=virtio_blk_handle_write \
        -trace enable=virtio_blk_req_complete <"$out/cmd" 3>&- >"$sub/qmp" 2>"$sub/trace" &
    vm=$!
    for ((i=0;i<90;i++)); do
        if grep -q '^A1BLK ' "$sub/serial" 2>/dev/null; then break; fi
        kill -0 "$vm"
        sleep 0.1
    done
    if [ "$mode" = guard ]; then
        grep -Fx 'A1BLK guard failed' "$sub/serial" >>"$out/report"
    else
        grep -E "^A1BLK $mode reads=" "$sub/serial" >>"$out/report"
    fi
    pid=$(cat "$out/pid")
    test "$(readlink /proc/"$pid"/exe)" = "$PWD/volume/input-qemu"
    test "$(awk '/^Max file size/ {print $4}' "/proc/$pid/limits")" -ge 375390208
    found=0
    for f in /proc/"$pid"/fd/*; do
        if [ "$(readlink "$f")" = "$img" ]; then
            test "$(stat -Lc %d:%i "$f")" = "$(stat -c %d:%i "$img")"
            info="/proc/$pid/fdinfo/${f##*/}"
            test "$(awk '$1=="mnt_id:"{print $2}' "$info")" = "$mount_id"
            flags=$(awk '$1=="flags:"{print $2}' "$info")
            test "$((flags & 0200003))" = "$((0200000|access))"
            echo "mode=$mode flags=$flags mount=verified inode=verified" >>"$out/report"
            found=$((found+1))
        fi
    done
    test "$found" = 1
    case "$mode" in
        guard) guardpid=$pid ;;
        rw) test "$pid" != "$guardpid"; previous=$pid ;;
        ro) test "$pid" != "$previous"; test "$pid" != "$guardpid" ;;
    esac
    printf '%s\n' '{"execute":"qmp_capabilities","id":"caps"}' \
        '{"execute":"stop","id":"pause"}' '{"execute":"query-block","id":"disk"}' \
        '{"execute":"x-query-virtio-status","arguments":{"path":"/machine/peripheral/a1disk/virtio-backend"},"id":"device"}' \
        '{"execute":"query-blockstats","id":"after"}' '{"execute":"quit","id":"quit"}' >&3
    wait "$vm"
    vm=
    exec 3>&-
    rm "$out/cmd"
    test ! -e "/proc/$pid/exe"
    grep -q '"id": "quit"' "$sub/qmp"
    if grep -q '"error":' "$sub/qmp"; then exit 1; fi
    awk '/^virtio_blk_handle_(read|write) / {print ($1=="virtio_blk_handle_read"?"R":"W"),$7,$9}
         /^virtio_blk_req_complete / {done++; if ($NF!=0) errors++}
         END {printf "done=%d errors=%d\n",done,errors}' "$sub/trace" >"$sub/io"
    rm "$sub/trace"
    sync "$img"
    expect=$last
    if [ "$mode" = guard ]; then expect=$partial; fi
    test "$(sha256sum "$img" | cut -d' ' -f1)" = "$expect"
    echo "after=$expect" >>"$out/report"
done
echo 'separate_processes=verified' >>"$out/report"
cat "$out/report"
