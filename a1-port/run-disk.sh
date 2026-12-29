#!/bin/bash
# SPDX-License-Identifier: MIT
# Compare two independent RAM copies. Never pass the source or a block node to QEMU.
set -euo pipefail
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$#" = 3
fs=$1
mode=$2
utc=$3
case $mode in ro) ro=on ;; rw) ro=off ;; *) exit 2 ;; esac
case $fs in
    apfs) args=volume/msi.args; size=375390208
        expected=4fbcfe0b8c4b556617eb7a573d3ec277f70ec4f6395e9cb06b78a7e2fe7b133b ;;
    hfs) args=hfs-msi.args; size=33554432
        expected=54077f0fe90dbc1c81090b95adcc4fa78d67e1443188d20858decd338f1093f2 ;;
    *) exit 2 ;;
esac
echo "$utc" | grep -Eq '^20[0-9]{2}-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]$'
test "$(uname -rm)" = '6.1.75 aarch64'
test "$(tr -d '\000' </proc/device-tree/model)" = 'Rockchip RK3576 DshanPi A1 Board'
test "$(stat -c %u:%a .)" = 0:700
for d in . volume guest usb-run storage recovery; do
    test ! -L "$d"
    test "$(stat -f -c %T "$d")" = tmpfs
done
test "$(df -k . | awk 'END {print $4}')" -gt 1048576
test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -gt 3145728
sha256sum -c disk.sha >/dev/null
unset A1_LAB_DEVICE
observe=()
case ${A1_SCHED:-0} in
    0) ;;
    1)
        test "$mode" = ro
        test ! -L sched.map && test ! -L sched.so || exit 2
        sha256sum -c sched.sha >/dev/null
        observe=(-plugin ./sched.so,mode=mount) ;;
    *) exit 2 ;;
esac
out=$(mktemp -d ./disk.XXXXXX)
echo "result=$out"
out=$(realpath "$out")
img="$out/copy.raw"
qmp="$out/qmp"
vm=
counter=
cleanup() {
    if [ -n "$vm" ]; then
        kill -TERM "$vm" 2>/dev/null || :
        wait "$vm" || :
    fi
    if [ -n "$counter" ]; then wait "$counter" || :; fi
    rm -f "$img" "$out/cmd" "$out/trace" "$out/pid"
}
trap cleanup EXIT
trap 'exit 130' HUP INT TERM
case $fs in
    apfs) cat volume/front-512 recovery/restore.img volume/back-512 >"$img" ;;
    hfs) cat storage/empty.img >"$img" ;;
esac
if [ "$mode" = ro ]; then chmod 400 "$img"; fi
test "$(stat -c %u:%h:%s:%F "$img")" = "0:1:$size:regular file"
test "$(sha256sum "$img" | cut -d' ' -f1)" = "$expected"
echo "fs=$fs mode=$mode size=$size" >"$out/report"
printf '%s\n' virtio_blk_handle_read virtio_blk_handle_write virtio_blk_req_complete >"$out/events"
mkfifo "$out/cmd" "$out/trace"
ulimit -f 524288
LC_ALL=C awk -v api="$out/api" -v io="$out/io" -v sched="$out/sched" '
/^A1ROOT / {print $0 >api; fflush(api)}
/^A1SCHED / {print $0 >sched; fflush(sched)}
/^virtio_blk_handle_(read|write) / {
    if ($6!="sector" || $8!="nsectors") bad++
    print ($1=="virtio_blk_handle_read"?"R":"W"),$7,$9 >io
    fflush(io)
}
/^virtio_blk_req_complete / {done++; if ($NF!=0) errors++}
/^Exception return from AArch64 EL2 to AArch64 EL1 PC / {boot++}
/^Exception return from AArch64 EL1 to AArch64 EL1 PC / {kern++}
/^Exception return from AArch64 EL1 to AArch64 EL0 PC / {user++}
/^Taking exception / {svc=($0 ~ /\[SVC\]/)}
/^\.\.\.from EL0 to EL1/ {back++; if (svc) calls++; svc=0}
END {
    printf "done=%d errors=%d bad=%d boot=%d kern=%d user=%d back=%d svc=%d\n",
        done,errors,bad,boot,kern,user,back,calls
}' <"$out/trace" >"$out/counts" &
counter=$!
exec 3<>"$out/cmd"
export HOME="$out" TMPDIR="$out"
LD_LIBRARY_PATH=./usb-run timeout -k 3 155 ./volume/input-qemu \
    -machine virt,virtualization=on,gic-version=3,highmem=off,msi=gicv2m \
    -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
    -accel tcg,thread=single -m 1792M -smp 1 -nodefaults -nographic -no-reboot \
    -S -nic none -monitor none -qmp stdio -pidfile "$out/pid" -serial "file:$out/serial" \
    -device loader,file=volume/msi.bin,addr=0x40200000,cpu-num=0,force-raw=on \
    -device loader,file=guest/KernelCache.raw,addr=0x63004000,force-raw=on \
    -device loader,file=volume/msi.adt,addr=0x68000000,force-raw=on \
    -device "loader,file=$args,addr=0x68040000,force-raw=on" \
    -rtc "base=$utc,clock=vm" -global arm-gicv2m.x-apple-frame=on \
    -drive "if=none,id=drive0,file=$img,format=raw,readonly=$ro" \
    -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,conditional-intr-mapping=on,msi=off,msix=off \
    -device vmapple-virtio-blk-pci,id=a1disk,bus=pcie.0,addr=2,drive=drive0,variant=root,disable-legacy=on,logical_block_size=512,physical_block_size=512,x-a1-order=on \
    -trace "events=$out/events" -d int -plugin ./root.so "${observe[@]}" <"$out/cmd" 3>&- >"$qmp" 2>"$out/trace" &
vm=$!
q() {
    local id=$1 req=$2 a= i
    if [ "$req" = x-query-virtio-status ]; then
        a=',"arguments":{"path":"/machine/peripheral/a1disk/virtio-backend"}'
    fi
    printf '{"execute":"%s","id":"%s"%s}\n' "$req" "$id" "$a" >&3
    for ((i=0; i<80; i++)); do
        if grep -Fq "\"id\": \"$id\"" "$qmp" 2>/dev/null; then
            if grep -q '"error":' "$qmp"; then return 1; fi
            return 0
        fi
        sleep 0.1
    done
    return 1
}
q caps qmp_capabilities
q ready query-status
q disk query-block
q before query-blockstats
q offered x-query-virtio-status
pid=$(cat "$out/pid")
test "$(readlink /proc/"$pid"/exe)" = "$PWD/volume/input-qemu"
cap=$(awk '/^Max file size/ {print $4}' "/proc/$pid/limits")
test "$cap" -ge "$size"
echo "file_limit=$cap" >>"$out/report"
fdcount=0
for f in /proc/"$pid"/fd/*; do
    if [ "$(readlink "$f")" = "$img" ]; then
        test "$(stat -Lc %d:%i "$f")" = "$(stat -c %d:%i "$img")"
        flags=$(awk '$1=="flags:"{print $2}' "/proc/$pid/fdinfo/${f##*/}")
        access=$((flags & 3))
        if [ "$mode" = rw ]; then test "$access" = 2; else test "$access" = 0; fi
        echo "fd=$access tmpfs=1 isolated_copy=1" >>"$out/report"
        fdcount=$((fdcount+1))
    fi
done
test "$fdcount" = 1
q go cont
q live query-status
sleep 120
q pause stop
q stopped query-status
q device x-query-virtio-status
q after query-blockstats
q quit quit
exec 3>&-
wait "$vm"
vm=
wait "$counter"
counter=
after=$(sha256sum "$img" | cut -d' ' -f1)
if [ "$expected" = "$after" ]; then changed=0; else changed=1; fi
test "$(stat -c %u:%h:%s "$img")" = "0:1:$size"
rm "$img"
sha256sum -c disk.sha >/dev/null
if [ "${A1_SCHED:-0}" = 1 ]; then
    sha256sum -c sched.sha >/dev/null
    grep '^A1SCHED end ' "$out/sched"
fi
echo "changed=$changed original=verified removed=1" >>"$out/report"
grep -q 'Darwin Kernel Version 27.2.0:' "$out/serial"
if grep -Eq 'panic\(|^\[VIRT\] (unsupported|stop)' "$out/serial"; then exit 1; fi
if [ "$fs" = apfs ]; then
    grep -q 'BSD root: disk1s1' "$out/serial"
    grep -q 'disk1s1 mount-complete volume ramdisk' "$out/serial"
    echo 'root=disk1s1 volume=ramdisk panic=0' >>"$out/report"
else
    grep -q 'BSD root: disk0s1' "$out/serial"
    grep -q 'hfs: mounted A1EMPTY' "$out/serial"
    echo 'root=disk0s1 volume=A1EMPTY panic=0' >>"$out/report"
fi
cat "$out/report" "$out/counts"
echo complete
