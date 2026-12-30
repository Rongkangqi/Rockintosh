#!/bin/sh
# Copy as local-session.sh in a new private tmpfs stage named m12.
# Called directly for preflight and through offline.elf for execution.
set -eu
umask 077
ulimit -c 0
if test "$1" != panel && test "$1" != panel-local && test "$1" != panel-usb && test "$1" != scripted; then ulimit -f 16384; fi
test "$(id -u)" = 0 && test "$(stat -c %u:%a .)" = 0:700 || exit 2
test "$(stat -f -c %T .)" = tmpfs
test "$(pwd -P)" = "$PWD"
test "$(basename "$PWD")" = m12
test "$(cat ../port)" = A1-COM8-LIVE
filecheck() {
    test -f "$1" && test ! -L "$1" && test "$(sha256sum "$1"|cut -d' ' -f1)" = "$2"
}
if test "$1" != scripted; then
    test "$#" = 2
    case "$1" in empty|ram|ram-observe|usb|system|vm-ram|vm-system|ctx-ram|ctx-system|recovery|os|volume|object|large|panel|panel-local|panel-usb|base|mapped|context-check) ;; *) exit 2;; esac
    echo "$2" | grep -Eq '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}$'
    filecheck ../offline.elf f7b5d811428317278b4c25b0dbcfef7226db3749ea97ca04fbc5559e2134e4dc
    filecheck ../usb-run/SHA256SUMS 0681cfecb76a9c236b256b97c98fc82a4905e58b2bea44e61f88c9c36affcaf8
    (cd ../usb-run && sha256sum -c SHA256SUMS >/dev/null)
    mkdir active
    trap 'rm -f active/mode active/time; rmdir active' EXIT
    echo "$1" >active/mode
    echo "$2" >active/time
    run=$(mktemp -d ./run.XXXXXX)
    echo "$run"
    rc=0
    ../offline.elf scripted </dev/null >"$run/trial" 2>"$run/err" || rc=$?
    cat "$run/trial"
    exit "$rc"
fi
test "$(readlink /proc/self/ns/net)" != "$(readlink /proc/1/ns/net)"
test "$(awk 'NR>2{print $1}' /proc/net/dev)" = lo:
test "$(awk '$1=="NoNewPrivs:" {print $2}' /proc/$$/status)" = 1
mode=$(cat active/mode)
utc=$(cat active/time)
devices=0
panel_limit=109
case "$mode" in
    panel-local) mode=panel; panel_limit=150 ;;
    panel-usb) devices=1; mode=panel; panel_limit=190 ;;
esac
vm=0
memory=1792M
case "$mode" in
    empty) seconds=88; tree=boot; args=boot;;
    ram) seconds=145; tree=ram; args=ram;;
    ram-observe) seconds=155; tree=ram; args=ram;;
    usb) seconds=135; tree=boot; args=usb;;
    system) seconds=210; tree=boot; args=boot;;
    context-check) seconds=12; tree=none; args=none; vm=2;;
    volume|object) seconds=280; tree=$mode; args=volume; vm=2;;
    base|mapped) seconds=215; tree=$mode; args=$mode; vm=2; memory=2816M;;
    panel) seconds=$panel_limit; tree=large; args=large; vm=2; memory=2816M;;
    large) seconds=220; tree=large; args=large; vm=2; memory=2816M;;
    recovery) seconds=200; tree=recovery; args=vm-ram; vm=2;;
    os) seconds=280; tree=system; args=vm; vm=2;;
    ctx-ram) seconds=185; tree=vm-ram; args=vm-ram; vm=2;;
    ctx-system) seconds=280; tree=vm; args=vm; vm=2;;
    vm-ram) seconds=180; tree=vm-ram; args=vm-ram; vm=1;;
    vm-system) seconds=240; tree=vm; args=vm; vm=1;;
    *) exit 2;;
esac
if test "$vm" = 2; then
    exe=./context-qemu
    fw=ctx.bin
elif test "$vm" = 1; then
    exe=./monterey-qemu
    fw=vm.bin
else
    exe=../volume/input-qemu
    fw=boot.bin
fi
verify() {
    hash=$(awk -v f="$1" '$2==f {print $1}' monterey.sha)
    test "$hash" != ""
    filecheck "$1" "$hash"
}
if test "$mode" = context-check; then
    verify "$exe"
    verify context-test.bin
    out=$(mktemp -d ./test.XXXXXX)
    echo "$out"
    export HOME="$PWD/$out" TMPDIR="$PWD/$out"
    ulimit -f 16384
    LD_LIBRARY_PATH=../usb-run timeout -k 3 "$seconds" "$exe" \
        -machine virt,virtualization=on,gic-version=3,highmem=off \
        -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
        -accel tcg,thread=single -m 256M -smp 1 -nodefaults -nographic -no-reboot \
        -nic none -monitor none -serial "file:$out/serial" \
        -device loader,file=context-test.bin,addr=0x40200000,cpu-num=0,force-raw=on \
        </dev/null >"$out/stdout" 2>"$out/err"
    grep -F '[A1CTX] B restore, EL1 restore, EL0 SVC and user A round trip OK' "$out/serial"
    exit 0
fi
case "$mode" in volume|object) fw=os.bin;; esac
for file in "$exe" "$fw" "$tree.adt" "$args.args" KernelCache.raw; do verify "$file"; done
set --
case "$mode" in
    ram*|vm-ram|ctx-ram|recovery|large|panel)
        verify restore.img
        set -- -device loader,file=restore.img,addr=0x68400000,force-raw=on;;
    usb|*system|os|volume|object|base|mapped)
        test -S os.sock
        test "$(stat -c %u:%a export)" = 0:600
        test "$(wc -c < export)" = 32
        grep -Eq '^[a-f0-9]{32}$' export
        set -- -blockdev "driver=nbd,server.type=unix,server.path=$PWD/os.sock,export=$(cat export),node-name=media,read-only=on" \
               -device usb-storage,bus=xhci.0,port=1,drive=media;;
esac
case "$mode" in
    recovery|large|panel)
        verify recovery.tc
        set -- "$@" -device loader,file=recovery.tc,addr=0x63000000,force-raw=on;;
    base)
        verify base.tc
        verify base.payload
        set -- "$@" -device loader,file=base.tc,addr=0x62ffc000,force-raw=on \
                     -device loader,file=base.payload,addr=0x68044000,force-raw=on;;
    mapped)
        verify system.tc
        verify mapped.payload
        set -- "$@" -device loader,file=system.tc,addr=0x62fac000,force-raw=on \
                     -device loader,file=mapped.payload,addr=0x68044000,force-raw=on;;
    os|volume|object)
        verify system.tc
        set -- "$@" -device loader,file=system.tc,addr=0x62fac000,force-raw=on;;
esac
case "$mode" in
    ram-observe|vm-*|ctx-*|system|recovery|os|volume|object|large|panel|base|mapped)
        verify paired.so
        set -- "$@" -plugin ./paired.so;;
esac
if test "$devices" = 1; then
    set -- "$@" -device usb-kbd,id=k1,bus=xhci.0,port=2 -device usb-tablet,id=t1,bus=xhci.0,port=3 \
        -trace enable=usb_xhci_slot_address -trace enable=usb_xhci_ep_enable -trace enable=usb_xhci_slot_disable -trace enable=usb_xhci_ep_disable
fi
out=$(mktemp -d ./test.XXXXXX)
echo "$out"
export HOME="$PWD/$out" TMPDIR="$PWD/$out"
memopt=
if test "$mode" = panel; then
    verify monterey-view.elf
    test -S /var/run/wayland-0
    test "$(df -k . | awk 'END {print $4}')" -gt 2883584
    grep -qx connected /sys/class/drm/card*-DSI-1/status
    # A sparse private RAM file, never copy the guest address space off-board.
    truncate -s 2952790016 "$out/ram"
    trap 'rm -f "$out/ram"' EXIT
    memopt=,memory-backend=ram0
    set -- "$@" -object "memory-backend-file,id=ram0,size=2816M,mem-path=$PWD/$out/ram,share=on"
    (
        for i in $(seq 1 88); do
            if test -s "$out/counts" && grep -qx first-user "$out/counts"; then
                echo "user_seen_s=$i"
                timeout -k 2 19 ./monterey-view.elf view DSI-1 "$out/ram" - "$out/serial" portrait
                exit $?
            fi
            sleep 1
        done
        exit 2
    ) >"$out/view" 2>"$out/view-err" &
    observer=$!
fi
ulimit -f 16384
mkfifo "$out/io"
awk '/^A1PAIR /{print;fflush()}
/^A1API /{if($3=="root_search" || $3=="root_node" || $3=="mount_change" || $4=="/sbin/launchd" || $4=="/usr/lib/dyld"){print;fflush()}}
/^Exception return from AArch64 EL2 to AArch64 EL1 PC / {boot++}
/^Exception return from AArch64 EL1 to AArch64 EL1 PC / {kernel++}
/^Exception return from AArch64 EL1 to AArch64 EL0 PC / {user++;if(user==1){print "first-user";fflush()}}
/^Taking exception / {call=($0 ~ /\[SVC\]/)}
/^\.\.\.from EL0 to EL1/ {back++; if (call) svc++; call=0}
/^pl031_read /{clock++}
/^scsi_disk_dma_command_READ /{rd++;bytes+=512*($NF+0)}
/^scsi_disk_dma_command_WRITE /{wr++}
/^usb_xhci_(slot_address|slot_disable|ep_enable|ep_disable) /{print;fflush()}
/^usb_xhci_slot_address /{port[$3+0]=$5+0;delete live[$3+0]}
/^usb_xhci_slot_disable /{delete port[$3+0];delete live[$3+0]}
/^usb_xhci_ep_enable / && $5+0==3 {live[$3+0]=1}
/^usb_xhci_ep_disable / && $5+0==3 {delete live[$3+0]}
END {for (i in port) {slots++; if (live[i]) ready[port[i]]=1}
     print "slots",slots+0,"keyboard",ready[2]+0,"tablet",ready[3]+0
     print "boot",boot+0,"kernel",kernel+0,"user",user+0,"back",back+0,"svc",svc+0,"clock",clock+0;printf "rd %d bytes %.0f wr %d\n",rd+0,bytes+0,wr+0}' <"$out/io" >"$out/counts" &
reader=$!
rc=0
LD_LIBRARY_PATH=../usb-run timeout -k 3 "$seconds" "$exe" \
    -machine "virt,virtualization=on,gic-version=3,highmem=off$memopt" \
    -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
    -accel tcg,thread=single -m "$memory" -smp 1 -nodefaults -nographic -no-reboot -nic none -monitor none \
    -serial "file:$out/serial" \
    -device "loader,file=$fw,addr=0x40200000,cpu-num=0,force-raw=on" \
    -device loader,file=KernelCache.raw,addr=0x63004000,force-raw=on \
    -device "loader,file=$tree.adt,addr=0x68000000,force-raw=on" \
    -device "loader,file=$args.args,addr=0x68040000,force-raw=on" \
    -rtc "base=$utc,clock=vm" \
    -device nec-usb-xhci,id=xhci,bus=pcie.0,addr=1,conditional-intr-mapping=on,msi=off,msix=off \
    -trace enable=pl031_read -trace enable=scsi_disk_dma_command_READ -trace enable=scsi_disk_dma_command_WRITE \
    "$@" -d int </dev/null >"$out/stdout" 2>"$out/io" || rc=$?
wait "$reader"
if test "$mode" = panel; then wait "$observer"; fi
rm "$out/io"
echo "$rc" >"$out/rc"
echo status="$rc"
case "$rc" in 0|124) ;; *) exit "$rc";; esac
