#!/bin/bash
# SPDX-License-Identifier: MIT
# Isolated, sparse eMMC file. Never give a host block device to the guest.
set -euo pipefail
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$#" = 4
kind=$1
sector=$2
extra=$3
utc=$4
case "$kind" in
    match|absent) fw=select.bin ;;
    named|resource) fw=volume/msi.bin ;;
    *) exit 2 ;;
esac
case "$sector:$extra" in 512:0|512:1|4096:0|4096:1) ;; *) exit 2 ;; esac
echo "$utc" | grep -Eq '^20[0-9]{2}-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]$'
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test "$(id -u)" = 0
for d in . select; do test "$(stat -c %u:%a:%F "$d")" = 0:700:directory; done
for d in . select storage recovery usb-run volume guest; do
    test ! -L "$d"
    test "$(stat -f -c %T "$d")" = tmpfs
done
for f in $(awk '{print $2}' select.sha); do
    test -f "$f" && test "$(readlink -f "$f")" = "$PWD/$f" || exit 2
done
sha256sum -c select.sha >/dev/null
test "$(stat -c %u:%a:%F /userdata)" = 0:755:directory
test "$(cat /sys/block/mmcblk0/device/type)" = MMC
test "$(cat /sys/class/block/mmcblk0p8/dev)" = 179:8
mount_id=$(awk '$5=="/userdata" {n++; if ($3=="179:8" && $4=="/" && $6~/^rw,/ &&
    $7=="-" && $8=="ext4" && $9=="/dev/mmcblk0p8") {ok++; id=$1}}
    END {if (ok==1 && n==1) print id; else exit 1}' /proc/self/mountinfo)
test "$(df -k /userdata | awk 'END {print $4}')" -gt 2097152
test "$(df -k . | awk 'END {print $4}')" -gt 262144
test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -gt 6291456
if pidof input-qemu index-qemu >/dev/null; then exit 3; fi
unset A1_LAB_DEVICE
out=$(mktemp -d ./pick.XXXXXX)
echo "result=$out"
export HOME="$PWD/$out" TMPDIR="$PWD/$out"
scratch=$(mktemp -d /userdata/.a1-select.XXXXXX)
img=$scratch/test.raw
vm=
reader=
cleanup() {
    if [ -n "$vm" ]; then kill -TERM "$vm" 2>/dev/null || :; wait "$vm" || :; fi
    if [ -n "$reader" ]; then kill -TERM "$reader" 2>/dev/null || :; wait "$reader" || :; fi
    rm -f "$img" "$out/io" "$out/extra" "$out/pid" "$out/serial"
    rmdir "$scratch"
    test ! -e "$scratch"
    echo cleanup=verified >>"$out/report"
}
trap cleanup EXIT
trap 'exit 130' HUP INT TERM
test "$(readlink -f "$scratch")" = "$scratch"
test "$(stat -c %u:%a:%F "$scratch")" = 0:700:directory
test "$(stat -c %d "$scratch")" = "$(stat -c %d /userdata)"
size=34359738368
truncate -s "$size" "$img"
put() { dd if="$1" of="$img" bs=1M skip="$2" count="$3" seek="$4" conv=notrunc status=none; }
put "select/front.$sector" 0 1 0
put storage/empty.img 1 30 1
put recovery/restore.img 0 356 31744
put "select/back.$sector" 0 1 32767
chmod 400 "$img"
sync "$img"
verify_file() {
    test "$(stat -c %u:%a:%h:%s:%F "$img")" = "0:400:1:$size:regular file"
    test "$(stat -c %b "$img")" -le 1048576
    cmp -n 1048576 "$img" "select/front.$sector"
    cmp -n 31457280 "$img" storage/empty.img 1048576 1048576
    dd if="$img" bs=1M skip=31744 count=356 status=none | cmp - recovery/restore.img
    dd if="$img" bs=1M skip=32767 count=1 status=none | cmp - "select/back.$sector"
}
verify_file
echo "selector=$kind sector=$sector extra=$extra bytes=$size allocated512=$(stat -c %b "$img")" >"$out/report"
slot=2
args=()
if [ "$extra" = 1 ]; then
    truncate -s 67108864 "$out/extra"
    chmod 400 "$out/extra"
    args=(-drive "if=none,id=first,file=$out/extra,format=raw,readonly=on"
          -device virtio-blk-pci-non-transitional,bus=pcie.0,addr=2,drive=first,x-a1-order=on)
    slot=3
fi
mkfifo "$out/io"
ulimit -f 32768
LC_ALL=C awk -v seq="$out/reads" '
/^virtio_blk_handle_read / {
    if ($2!="vdev" || $4!="req" || $6!="sector" || $8!="nsectors" ||
        $7!~/^[0-9]+$/ || $9!~/^[1-9][0-9]*$/ || pending[$3,$5]) bad++
    else {
        if (!drive[$3]) drive[$3]=++ndev
        pending[$3,$5]=1
        print drive[$3],$7,$9 >seq
        bytes+=512*$9; reads++; if ($7>=65011712) high++
    }
}
/^virtio_blk_handle_write / {writes++}
/^virtio_blk_rw_complete / {
    if (pending[$3,$5]!=1 || $6!="ret" || $NF!=0) bad++
    pending[$3,$5]=2; rw++
}
/^virtio_blk_req_complete / {
    if (pending[$3,$5]==2) paired++
    else if (pending[$3,$5]) bad++
    else other++
    delete pending[$3,$5]
    done++; if ($6!="status" || $NF!=0) errors++
}
/^Exception return from AArch64 EL1 to AArch64 EL0 PC / {el0++}
/^Taking exception / {svc=($0~/\[SVC\]/)}
/^\.\.\.from EL0 to EL1/ {back++; if (svc) calls++}
/^A1ROOT state / {if ($6=="block=1") block++; if ($7=="root=1") root++}
/^A1ROOT api IOFindBSDRoot / {find=$4}
/^A1ROOT api vfs_init_io_attributes / {vfs=$4}
/^A1ROOT end / {finish++; ms=$3; split($4,s,"="); split($6,e,"=")}
END {
    for (i in pending) bad++
    printf "reads=%d bytes=%d high=%d writes=%d done=%d errors=%d bad=%d\n",reads,bytes,high,writes,done,errors,bad
    printf "drives=%d rw=%d paired=%d other=%d\n",ndev,rw,paired,other
    printf "end=%d ms=%d samples=%d failed=%d find=%d vfs=%d block=%d root=%d el0=%d back=%d svc=%d\n",
        finish,ms,s[2],e[2],find,vfs,block,root,el0,back,calls
}' <"$out/io" >"$out/stats" &
reader=$!
LD_LIBRARY_PATH=./usb-run timeout -k 3 100 ./volume/input-qemu \
    -machine virt,virtualization=on,gic-version=3,highmem=on,highmem-mmio=off,highmem-ecam=off,highmem-redists=off,msi=gicv2m \
    -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
    -accel tcg,thread=single -m 4672M -smp 1 -nodefaults -nographic -no-reboot -nic none -monitor none \
    -pidfile "$out/pid" -serial "file:$out/serial" -plugin ./root.so \
    -device "loader,file=$fw,addr=0x40200000,cpu-num=0,force-raw=on" \
    -device loader,file=guest/KernelCache.raw,addr=0x63004000,force-raw=on \
    -device "loader,file=select/$kind.adt,addr=0x68000000,force-raw=on" \
    -device "loader,file=select/$kind.args,addr=0x68040000,force-raw=on" \
    -rtc "base=$utc,clock=vm" -global arm-gicv2m.x-apple-frame=on \
    -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,conditional-intr-mapping=on,msi=off,msix=off \
    "${args[@]}" -drive "if=none,id=bootdisk,file=$img,format=raw,readonly=on,cache=none" \
    -device "vmapple-virtio-blk-pci,bus=pcie.0,addr=$slot,drive=bootdisk,variant=root,disable-legacy=on,logical_block_size=$sector,physical_block_size=$sector,x-a1-order=on" \
    -trace enable=virtio_blk_handle_read -trace enable=virtio_blk_handle_write \
    -trace enable=virtio_blk_req_complete -trace enable=virtio_blk_rw_complete -d int </dev/null >"$out/io" 2>&1 &
vm=$!
for ((i=0;i<100;i++)); do
    if [ -s "$out/pid" ] && [ -e "$out/serial" ]; then break; fi
    kill -0 "$vm"
    sleep .1
done
pid=$(cat "$out/pid")
[[ "$pid" =~ ^[1-9][0-9]*$ ]]
test "$(readlink "/proc/$pid/exe")" = "$PWD/volume/input-qemu"
test "$(awk '/^PPid:/{print $2}' "/proc/$pid/status")" = "$vm"
found=0
for fd in /proc/"$pid"/fd/*; do
    [ "$(readlink "$fd")" = "$img" ] || continue
    test "$(stat -Lc %d:%i "$fd")" = "$(stat -c %d:%i "$img")"
    info=/proc/$pid/fdinfo/${fd##*/}
    test "$(awk '$1=="mnt_id:"{print $2}' "$info")" = "$mount_id"
    flags=$(awk '$1=="flags:"{print $2}' "$info")
    test "$((flags & 0200003))" -eq "$((0200000))"
    found=$((found+1))
done
test "$found" = 1
echo 'media=179:8 ext4=1 direct=1 readonly=1' >>"$out/report"
rc=0
wait "$vm" || rc=$?
vm=
wait "$reader"
reader=
test "$rc" = 124
cat "$out/stats" >>"$out/report"
awk '
/Darwin Kernel Version 27\.2\.0/ {darwin++}
/vm_page_bootstrap: [0-9]+ free pages, [0-9]+ wired pages/ {pages=$2+$5}
/Waiting for boot volume with UUID/ {resource++}
/Waiting on / && /IOMedia/ && /IOPropertyMatch/ && /UUID/ {prop++}
/device_handle block size 4096 block count 91136/ {containers++}
/Got boot device = / {devices++}
/BSD root: disk[0-9]+s[0-9]+/ {roots++; if(match($0,/disk[0-9]+s[0-9]+/)) rootname=substr($0,RSTART,RLENGTH)}
/mount-complete volume ramdisk/ {mounts++; if(rootname && index($0,rootname" mount-complete")) same++}
/panic\(|^\[VIRT\] (stop|unsupported|no image)/ {fatal++}
END {
    printf "darwin=%d pages=%d resource=%d property=%d containers=%d devices=%d roots=%d name=%s mounts=%d same=%d fatal=%d\n",
        darwin,pages,resource,prop,containers,devices,roots,(rootname?rootname:"none"),mounts,same,fatal
}' "$out/serial" >>"$out/report"
verify_file
sha256sum -c select.sha >/dev/null
echo 'status=124 regions=4 inputs=verified' >>"$out/report"
cat "$out/report"
