#!/bin/sh
# SPDX-License-Identifier: MIT
# Run only via offline.elf. All run-time writes go to private tmpfs.
set -eu
umask 077
ulimit -c 0
profile=$1
case "$1" in
    scripted) mode=scripted; set -- -plugin ./hid.so ;;
    plain) mode=scripted; set -- ;;
    focus) mode=focus; set -- ;;
    *) exit 2 ;;
esac
here=$(pwd -P)
echo "$here" | grep -Eq '^/userdata/\.a1-local\.[A-Za-z0-9]{6}$'
test "$(stat -c %u:%a:%h:%s root.img)" = 0:400:1:375390208
test "$(readlink /proc/self/ns/net)" != "$(readlink /proc/1/ns/net)"
test "$(awk 'NR>2 {print $1}' /proc/net/dev)" = 'lo:'
test "$(readlink /proc/$$/fd/0)" = /dev/null
test "$(awk '$1=="NoNewPrivs:" {print $2}' /proc/$$/status)" = 1
sha256sum -c local.sha >/dev/null
read -r base start gpu display <anchor
viewer=./local.elf
shape=portrait
args=msi.args
tree=msi.adt
loader=msi.bin
runtime=input-qemu
ram=1792
cpus=1
extra=0
root_name=disk1s1
layout=highmem=off
case "$gpu:$display:$profile" in
    0:DSI-1:*) ;;
    1:DSI-1:scripted|1:DSI-1:focus) viewer=./gpu.elf ;;
    1:DSI-1:plain|1:HDMI-A-1:focus) viewer=./gpu.elf; shape=wide; args=wide-msi.args ;;
    2:DSI-1:scripted|2:DSI-1:focus) viewer=./usb-panel.elf; args=panel-test.args ;;
    2:DSI-1:plain)
        # Second USB diagnostic uses a wide guest. Observe both synthetic sessions.
        viewer=./usb-panel.elf; shape=wide; args=usb-wide.args
        set -- -plugin ./hid.so ;;
    3:DSI-1:*)
        test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -gt 6291456
        viewer=./quad-panel.elf; args=quad.args; tree=quad.adt; loader=smp4.bin
        runtime=index-qemu; ram=4672; cpus=4
        layout=highmem=on,highmem-mmio=off,highmem-ecam=off,highmem-redists=off
        set -- -icount shift=0,sleep=off
        if [ "$profile" = plain ]; then shape=wide; args=quad-wide.args; fi
        if [ "$mode" = scripted ]; then
            set -- "$@" -plugin ./quad-hid.so -plugin ./core-watch.so
        fi ;;
    4:DSI-1:*|5:DSI-1:*)
        test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -gt 6291456
        viewer=./quad-panel.elf; args=large.args; tree=high.adt; ram=4672
        if [ "$gpu" = 5 ]; then viewer=./raster-panel.elf; fi
        layout=highmem=on,highmem-mmio=off,highmem-ecam=off,highmem-redists=off
        if [ "$profile" = plain ]; then shape=wide; args=large-wide.args; set -- -plugin ./hid.so; fi ;;
    6:DSI-1:*)
        test "$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)" -gt 6291456
        viewer=./select-panel.elf; args=panel.args; tree=match.adt; loader=select.bin; ram=4672
        layout=highmem=on,highmem-mmio=off,highmem-ecam=off,highmem-redists=off
        if [ "$profile" = plain ]; then
            shape=wide; args=wide.args; extra=1
            set -- -plugin ./hid.so
        fi ;;
    *) exit 2 ;;
esac
if [ "$gpu" -ge 2 ]; then
    slot=$((2+extra))
    set -- "$@" -device usb-kbd,bus=xhci.0,port=2 -device usb-tablet,bus=xhci.0,port=3
else
    slot=3
    set -- "$@" -netdev hubport,id=a1nic,hubid=51 \
        -device virtio-net-pci-non-transitional,netdev=a1nic,bus=pcie.0,addr=2,romfile=,mac=02:35:76:00:00:01,x-a1-order=on
fi
set -- "$@" -device "vmapple-virtio-blk-pci,bus=pcie.0,addr=$slot,drive=apfs,variant=root,disable-legacy=on,logical_block_size=512,physical_block_size=512,x-a1-order=on"
if [ "$gpu" -lt 2 ]; then
    set -- "$@" -device virtio-keyboard-pci,bus=pcie.0,addr=4,x-a1-order=on \
        -device virtio-tablet-pci,bus=pcie.0,addr=5,x-a1-order=on
fi
now=$(cut -d. -f1 /proc/uptime)
test "$now" -ge "$start"
utc=$(date -u -d "@$((base+now-start))" +%Y-%m-%dT%H:%M:%S)
echo "offline=lo stdin=null no_new_privs=1 offset=$((now-start))"
tmp=$(mktemp -d /tmp/a1-session.XXXXXX)
vm=
counter=
cleanup() {
    if [ -n "$vm" ]; then
        kill -TERM "$vm" 2>/dev/null || :
        wait "$vm" || :
    fi
    if [ -n "$counter" ]; then wait "$counter" || :; fi
    rm -f "$tmp/ram" "$tmp/control" "$tmp/serial" "$tmp/trace" "$tmp/counts" "$tmp/events" "$tmp/pid" "$tmp/extra"
    rmdir "$tmp"
    echo volatile=removed
}
trap cleanup EXIT
trap 'exit 130' HUP INT TERM
test "$(stat -f -c %T "$tmp")" = tmpfs
if [ "$extra" = 1 ]; then
    truncate -s 67108864 "$tmp/extra"
    chmod 400 "$tmp/extra"
    set -- -drive "if=none,id=first,file=$tmp/extra,format=raw,readonly=on" \
        -device virtio-blk-pci-non-transitional,bus=pcie.0,addr=2,drive=first,x-a1-order=on "$@"
fi
test "$(df -k "$tmp" | awk 'END{print $4}')" -gt 2031616
ramfile="$tmp/ram"
if [ "$gpu" -ge 3 ]; then
    # offline.elf uses /bin/sh, which counts 512-byte blocks on this board.
    ulimit -f 10485760
    test "$(awk '/^Max file size/ {print $4}' /proc/$$/limits)" = 5368709120
    backend=memory-backend-memfd,id=ram0,size=4672M,share=on,seal=on,dump=off
else
    truncate -s 1879048192 "$ramfile"
    ulimit -f 32000
    backend="memory-backend-file,id=ram0,size=1792M,mem-path=$ramfile,share=on"
fi
printf '%s\n' virtio_blk_handle_read virtio_blk_handle_write virtio_blk_req_complete >"$tmp/events"
if [ "$gpu" = 6 ]; then echo virtio_blk_rw_complete >>"$tmp/events"; fi
mkfifo "$tmp/trace"
awk -v usb="$gpu" '
/^virtio_blk_handle_read / {reads++; bytes+=512*$NF; if (usb==6 && !seen[$3]++) drives++}
/^virtio_blk_rw_complete / {rw++; if ($NF!=0) errors++}
/^virtio_blk_handle_write / {writes++}
/^virtio_blk_req_complete / {completed++; if ($NF!=0) errors++}
/^A1HID init / {plugin++}
/^A1HID [0-9]+ report$/ {reports++}
/^A1HID [0-9]+ send_key_full$/ {key++}
/^A1HID [0-9]+ send_absolute$/ {pointer++}
/^A1HID [0-9]+ dispatch_driver$/ {driver++}
/^A1HID [0-9]+ dispatch_service$/ {service++}
/^A1HID done count=/ {finished++}
/^A1CORE [0-3] high / {high[$2]=$4}
/^A1CORE [0-3] unmask / {unmask[$2]=$4}
/^A1CORE [0-3] PE_cpu_machine_init / {init[$2]=$4}
/^A1CORE [0-3] IOFindBSDRoot / {find[$2]=$4}
/^A1CORE end 4 32 / {observed++}
/^Taking exception .* on CPU [0-3]$/ && /\[(FIQ|IRQ)\]/ {irq[$NF]++}
/^Exception return from AArch64 EL2 to AArch64 EL1 PC / {boot++}
/^Exception return from AArch64 EL1 to AArch64 EL1 PC / {kernel++}
/^Exception return from AArch64 EL1 to AArch64 EL0 PC / {user++}
/^Taking exception / {call=($0 ~ /\[SVC\]/)}
/^\.\.\.from EL0 to EL1/ {back++; if (call) svc++; call=0}
END {
    if (usb==6) printf "drives=%d read_completions=%d\n",drives,rw
    printf "reads=%d bytes=%d completed=%d errors=%d writes=%d\n",reads,bytes,completed,errors,writes
    printf "boot=%d kernel=%d user=%d back=%d svc=%d plugin=%d reports=%d\n",boot,kernel,user,back,svc,plugin,reports
    if (usb>=2 && plugin) printf "key=%d pointer=%d driver=%d service=%d finished=%d\n",key,pointer,driver,service,finished
    if (usb==3 && observed==1) for (i=0;i<4;i++)
        printf "cpu=%d high=%d unmask=%d init=%d find=%d irq=%d\n",i,high[i],unmask[i],init[i],find[i],irq[i]
}' <"$tmp/trace" >"$tmp/counts" &
counter=$!
export HOME="$tmp" TMPDIR="$tmp"
LD_LIBRARY_PATH="$here" "./$runtime" \
    -machine "virt,virtualization=on,gic-version=3,$layout,msi=gicv2m,memory-backend=ram0" \
    -object "$backend" \
    -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
    -accel tcg,thread=single -m "${ram}M" -smp "$cpus" -nodefaults -nographic -no-reboot \
    -nic none -monitor none -pidfile "$tmp/pid" -serial "file:$tmp/serial" \
    -qmp "unix:$tmp/control,server=on,wait=off" \
    -device "loader,file=$loader,addr=0x40200000,cpu-num=0,force-raw=on" \
    -device loader,file=KernelCache.raw,addr=0x63004000,force-raw=on \
    -device "loader,file=$tree,addr=0x68000000,force-raw=on" \
    -device "loader,file=$args,addr=0x68040000,force-raw=on" \
    -rtc "base=$utc,clock=vm" -global arm-gicv2m.x-apple-frame=on \
    -drive "if=none,id=apfs,file=$here/root.img,format=raw,readonly=on,cache=none" \
    -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,conditional-intr-mapping=on,msi=off,msix=off \
    "$@" \
    -d int -trace "events=$tmp/events" </dev/null >/dev/null 2>"$tmp/trace" &
vm=$!
i=0
until [ -S "$tmp/control" ] && [ -s "$tmp/pid" ] && [ -e "$tmp/serial" ]; do
    kill -0 "$vm"
    test "$i" -lt 15
    sleep 1; i=$((i+1))
done
test "$vm" = "$(cat "$tmp/pid")"
test "$(readlink "/proc/$vm/exe")" = "$here/$runtime"
if [ "$gpu" -ge 3 ]; then
    links=0
    for file in /proc/"$vm"/fd/*; do
        if [ "$(readlink "$file")" = '/memfd:memory-backend-memfd (deleted)' ]; then
            links=$((links+1))
            exec 7<"$file"
        fi
    done
    test "$links" = 1
    ramfile=fd7
fi
test "$(readlink "/proc/$vm/ns/net")" = "$(readlink /proc/self/ns/net)"
for lib in libfdt.so.1 libnettle.so.8; do grep -Fq "$here/$lib" "/proc/$vm/maps"; done
mount_id=$(awk '$3=="179:8" && $5=="/userdata" && $8=="ext4" {print $1}' /proc/self/mountinfo)
test -n "$mount_id"
direct=0
for fd in /proc/"$vm"/fd/*; do
    [ "$(readlink "$fd")" = "$here/root.img" ] || continue
    info=/proc/$vm/fdinfo/${fd##*/}
    test "$(stat -Lc %d:%i "$fd")" = "$(stat -c %d:%i root.img)"
    test "$(awk '$1=="mnt_id:" {print $2}' "$info")" = "$mount_id"
    flags=$(awk '$1=="flags:" {print $2}' "$info")
    test "$((flags & 0200003))" -eq "$((0200000))"
    direct=1
done
test "$direct" = 1
echo "part=179:8 fs=ext4 exe=local libs=local flags=$flags"
limit=145
if [ "$gpu" -ge 3 ]; then limit=210; fi
if [ "$mode" = focus ]; then limit=600; fi
view_rc=0
timeout -k 3 "$limit" "$viewer" "$mode" "$display" "$ramfile" "$tmp/control" "$tmp/serial" "$shape" || view_rc=$?
if [ "$gpu" -ge 3 ]; then exec 7<&-; fi
test "$(readlink "/proc/$vm/exe")" = "$here/$runtime"
kill -TERM "$vm"
wait "$vm"
vm=
wait "$counter"
counter=
cat "$tmp/counts"
if [ "$view_rc" != 0 ]; then
    if [ "$gpu" = 3 ] && [ "$mode" = scripted ]; then
        grep -aoE 'Darwin Kernel Version 27\.2\.0|vm_page_bootstrap: [0-9]+ free pages, [0-9]+ wired pages|deferred rematching count [0-9]+|BSD root: disk1s1|disk1s1 mount-complete volume ramdisk' "$tmp/serial" || :
    fi
    echo "viewer_exit=$view_rc"
    exit "$view_rc"
fi
if [ "$gpu" -ge 3 ]; then
    awk '/^vm_page_bootstrap: [0-9]+ free pages, [0-9]+ wired pages/ {total=$2+$5; n++}
         END {if(n!=1 || total!=262144) exit 1; print "pages16k=" total}' "$tmp/serial"
    if [ "$gpu" = 3 ] && [ "$mode" = scripted ]; then
        test "$(grep -c '^cpu=[0-3] high=[1-9]' "$tmp/counts")" = 4
    fi
fi
if [ "$gpu" -ge 2 ] && [ "$mode" = scripted ]; then
    test "$(grep -c 'IOUSBHostHIDDevice.*open by IOHIDEventDriver:' "$tmp/serial")" = 2
    grep -qx 'key=2 pointer=3 driver=5 service=5 finished=1' "$tmp/counts"
fi
grep -q 'Darwin Kernel Version 27.2.0:' "$tmp/serial"
if [ "$gpu" = 6 ]; then
    grep -q 'Waiting on .*IOMedia' "$tmp/serial"
    grep -q 'IOPropertyMatch.*UUID' "$tmp/serial"
    root_name=$(grep -aoE 'BSD root: disk[0-9]+s[0-9]+' "$tmp/serial" | cut -d' ' -f3)
    echo "$root_name" | grep -Eq '^disk[0-9]+s[0-9]+$'
    test "$(echo "$root_name" | wc -l)" = 1
    awk -v n="$((1+extra))" '/^drives=/{a=$1=="drives=" n; rw=substr($2,18)+0}
         /^reads=/ {if (a && rw>0 && rw==substr($1,7)+0) good=1}
         END{exit !good}' "$tmp/counts"
    echo "property=UUID extra=$extra"
fi
grep -Fq "BSD root: $root_name" "$tmp/serial"
grep -Fq "$root_name mount-complete volume ramdisk" "$tmp/serial"
if grep -q 'panic(' "$tmp/serial"; then exit 1; fi
grep -Eq '^reads=[1-9][0-9]* bytes=[1-9][0-9]* completed=[1-9][0-9]* errors=0 writes=0$' "$tmp/counts"
end=$(cut -d. -f1 /proc/uptime)
echo "darwin=27.2.0 root=$root_name mounted=ramdisk panic=0 elapsed=$((end-now))"
