#!/bin/sh
# SPDX-License-Identifier: MIT
# Standalone local-session.sh for an isolated recovery tools test (21G115).
# Called directly for preflight and through offline.elf for execution.
set -eu
umask 077
ulimit -c 0
test "$(id -u)" = 0 && test "$(stat -c %u:%a .)" = 0:700 || exit 2
test "$(stat -f -c %T .)" = tmpfs
test "$(pwd -P)" = "$PWD"
test "$(basename "$PWD")" = m12
test "$(cat ../port)" = A1-COM8-LIVE
filecheck() {
    test -f "$1" && test ! -L "$1" && test "$(sha256sum "$1"|cut -d' ' -f1)" = "$2"
}
if test "$1" != scripted; then
    case "$1" in
        old-probe|new-probe|old-ctx|new-ctx|terminal|survey|tree-help|apfs-help|registry|registry-audio|registry-link|registry-repeat|roles|role-small|role-store|role-pair|role-case|os-read|base-read|release-check|os-tools|install-info|install-target|install-volume|install-shadow|prep-writer|prep-reader) test "$#" = 2 ;;
        install-readback|group-tools|layout-write|layout-read|seal-dry|seal-meta|seal-apply|seal-tree|layout-boot|install-boot)
            test "$#" = 4
            echo "$3" | grep -Eq '^\./test\.[a-zA-Z0-9]{6}$'
            echo "$4" | grep -Eq '^[a-f0-9]{64}$' ;;
        reader)
            test "$#" = 4
            echo "$3" | grep -Eq '^[a-f0-9]{64}$'
            echo "$4" | grep -Eq '^[a-f0-9]{64}$' ;;
        stock|a64|writer) test "$#" = 3; echo "$3" | grep -Eq '^[a-f0-9]{64}$' ;;
        *) exit 2 ;;
    esac
    echo "$2" | grep -Eq '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}$'
    filecheck ../offline.elf f7b5d811428317278b4c25b0dbcfef7226db3749ea97ca04fbc5559e2134e4dc
    filecheck ../usb-run/SHA256SUMS 0681cfecb76a9c236b256b97c98fc82a4905e58b2bea44e61f88c9c36affcaf8
    (cd ../usb-run && sha256sum -c SHA256SUMS >/dev/null)
    mkdir active
    trap 'rm -f active/mode active/time active/digest active/disk; rmdir active' EXIT
    echo "$1" >active/mode
    echo "$2" >active/time
    echo "${3-}" >active/digest
    echo "${4-}" >active/disk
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
case "$mode" in
    old-probe|old-ctx|stock|prep-writer|prep-reader)
        exe=./m12-io-qemu
        filecheck "$exe" c4cdeb1ae53ceda7a9291fba97448dd508766fb2e67aeed51abe8651acfa4df5 ;;
    new-probe|new-ctx|terminal|survey|tree-help|apfs-help|registry|registry-audio|registry-link|registry-repeat|roles|role-small|role-store|role-pair|role-case|os-read|base-read|release-check|os-tools|install-info|install-target|install-volume|install-shadow|install-readback|group-tools|layout-write|layout-read|seal-dry|seal-meta|seal-apply|seal-tree|layout-boot|install-boot|a64|reader|writer)
        exe=./m12-a64-qemu
        filecheck "$exe" 4585318821691c698e9dc011be5b230e4f33beca205a9d631c56d6453363966b ;;
    *) exit 2 ;;
esac
out=$(mktemp -d ./test.XXXXXX)
echo "$out"
export HOME="$PWD/$out" TMPDIR="$PWD/$out"
case "$mode" in
    *-probe|*-ctx)
        case "$mode" in
            *-probe) fw=a64-test.bin; filecheck "$fw" 7e57e71647ad77db2f1ae2a2532b04e4bae7efe4b6c10e6749ab2b256c2da42a ;;
            *-ctx) fw=context-test.bin; filecheck "$fw" a20a975136f567e7123598d196ce5857801081d0002ecfa37697c54906603485 ;;
        esac
        ulimit -f 8192
        LD_LIBRARY_PATH=../usb-run timeout -k 3 12 "$exe" \
            -machine virt,virtualization=on,gic-version=3,highmem=off \
            -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
            -accel tcg,thread=single -m 256M -smp 1 -nodefaults -nographic -no-reboot \
            -nic none -monitor none -serial "file:$out/serial" \
            -device "loader,file=$fw,addr=0x40200000,cpu-num=0,force-raw=on" \
            </dev/null >"$out/stdout" 2>"$out/errors"
        grep -E 'A1SCTLR|A1CTX' "$out/serial"
        exit 0 ;;
esac
if test "$mode" = prep-writer || test "$mode" = prep-reader; then
    filecheck restore.img 10e50ead175ee1a5ef68af02f696c00fa09a5cbffff43aabd92ec4fd8d28d426
    filecheck hfs.Image f2ceb908c6477d185b6648b254c9722189983eec1cdb8705f33be23a91156ea2
    if test "$mode" = prep-writer; then
        image=writer.img
        init=writer.cpio
        filecheck "$init" 0fe7f924c0a5d38a324861e52d3a96965794d8a03f16af3dd5758ce8739e7560
    else
        image=reader.img
        init=reader.cpio
        filecheck "$init" 6b89e04b36f1af7975e7241ff7272d25f513d4edc6e49d032b6b341830457807
    fi
    test "$(df -k . | awk 'END {print $4}')" -gt 512000
    cp restore.img "$out/$image"
    chmod 600 "$out/$image"
    test "$(stat -c %u:%h:%a "$out/$image")" = 0:1:600
    LD_LIBRARY_PATH=../usb-run timeout -k 3 90 ./m12-io-qemu \
        -machine virt,gic-version=3,msi=its,virtualization=on,highmem=off \
        -cpu cortex-a53 -m 384M -smp 1 -accel tcg,thread=single -nodefaults \
        -nographic -no-reboot -nic none -monitor none -serial "file:$out/serial" \
        -kernel hfs.Image -initrd "$init" -append "console=ttyAMA0 rdinit=/init" \
        -drive "if=none,format=raw,id=work,file=$out/$image" \
        -device virtio-blk-pci-non-transitional,drive=work,bus=pcie.0,addr=1 \
        </dev/null >"$out/stdout" 2>"$out/errors"
    grep -Fq 'A1HFS unmounted' "$out/serial"
    filecheck restore.img 10e50ead175ee1a5ef68af02f696c00fa09a5cbffff43aabd92ec4fd8d28d426
    sha256sum "$out/$image" | cut -c1-64 >"$out/derived"
    echo "prepared"
    exit 0
fi
filecheck monterey.sha d0615e4366528c7aa10f68dfc787a001d50ef88342750bff4835b7a1e26cfbcb
for f in ctx.bin large.adt large.args KernelCache.raw recovery.tc paired.so; do
    filecheck "$f" "$(awk -v f="$f" '$2==f {print $1}' monterey.sha)"
done
registry=no
xhci_slot=1
nic_slot=4
case "$mode" in
    registry) registry=yes ;;
    registry-audio|registry-link|registry-repeat) registry=yes; xhci_slot=4; nic_slot=5 ;;
esac
direct=no
case "$mode" in install-boot|layout-boot) direct=yes ;; esac
layered=no
case "$mode" in layout-write|layout-read|seal-dry|seal-meta|seal-apply|seal-tree|layout-boot) layered=yes ;; esac
media=no
scratch=no
restore=no
case "$mode" in install-target|install-volume|install-shadow) restore=yes ;; esac
case "$mode" in roles|role-small|role-store|role-pair|role-case) scratch=yes ;; esac
case "$mode" in os-read|base-read|release-check|os-tools|install-info|install-target|install-volume|install-shadow|install-readback|group-tools|layout-write|layout-read|seal-dry|seal-meta|seal-apply|seal-tree) media=yes ;; esac
tree=large.adt
if test "$direct" = yes; then
    # Verified ASR disk, optionally with an immutable overlay. No RAM root.
    set -- -serial "file:$out/serial"
    filecheck install-readback.sh acb64c3e0d5939265bd834c52719de5a9bb4ed82725f9b3abab9297e1e0c85dc
    . ./install-readback.sh
    for f in mapped.adt mapped.args mapped.payload system.tc; do
        filecheck "$f" "$(awk -v f="$f" '$2==f {print $1}' monterey.sha)"
    done
    tree=mapped.adt
    args=restored.args
    filecheck "$args" ac7c35cfe6c1263a69cd35d58c01c8542af65852cc374e0c84cdf510b92fd7eb
    limit=1800
    ulimit -f 16384
elif test "$mode" = terminal || test "$mode" = survey || test "$mode" = tree-help || test "$mode" = apfs-help || test "$registry" = yes || test "$scratch" = yes || test "$media" = yes; then
    # Original Apple RAM disk and single-user args. Some trials add separately guarded disks.
    image=restore.img
    args=tty.args
    filecheck "$image" 10e50ead175ee1a5ef68af02f696c00fa09a5cbffff43aabd92ec4fd8d28d426
    filecheck "$args" 9bc89ed530cd349a4b9fc79d028440a1a907c8dcfa08464adf6496239942e7d0
    mkfifo "$out/keys.in" "$out/keys.out"
    exec 4<>"$out/keys.in"
    cat "$out/keys.out" >"$out/serial" &
    stream=$!
    set -- -chardev "pipe,id=sio,path=$out/keys" -serial chardev:sio \
        -trace enable=pl011_fifo_rx_put -trace enable=pl011_read_fifo -trace enable=pl011_fifo_rx_full \
        -device virtio-keyboard-pci,id=kbd,bus=pcie.0,addr=2,disable-legacy=on,packed=off
    limit=300
    if test "$mode" = tree-help || test "$mode" = apfs-help; then limit=660; fi
    if test "$registry" = yes; then
        backend="stream,id=private,server=on,addr.type=unix,addr.path=$out/wire"
        if test "$mode" = registry-link; then backend=hubport,id=private,hubid=0; fi
        set -- "$@" -device virtio-mouse-pci,id=ptr,bus=pcie.0,addr=3,disable-legacy=on,packed=off \
            -netdev "$backend" \
            -device virtio-net-pci-non-transitional,id=nic,bus=pcie.0,addr="$nic_slot",netdev=private,romfile=,packed=off,mac=02:35:76:00:00:01
        if test "$mode" != registry; then
            set -- "$@" -audiodev none,id=silent \
                -device virtio-sound-pci,id=snd,audiodev=silent,bus=pcie.0,addr=1,disable-legacy=on,packed=off
        fi
        limit=720
    fi
    if test "$scratch" = yes; then
        test "$(df -k . | awk 'END {print $4}')" -gt 1572864
        capacity=1073741824
        if test "$mode" = roles || test "$mode" = role-pair || test "$mode" = role-case; then
            test "$(df -k . | awk 'END {print $4}')" -gt 1835008
            capacity=1610612736
        fi
        disk="$out/roles.raw"
        test ! -e "$disk" && test ! -L "$disk" || exit 2
        truncate -s "$capacity" "$disk"
        test "$(stat -c %u:%h:%a:%b "$disk")" = 0:1:600:0
        {
            printf '%s' A1-Rockintosh-ROLES-ONLY-21G115
            i=0
            while test "$i" -lt 481; do printf '\n'; i=$((i+1)); done
        } >"$out/tag"
        test "$(wc -c <"$out/tag")" -eq 512
        dd if="$out/tag" of="$disk" bs=512 count=1 conv=notrunc 2>/dev/null
        test "$(stat -c %s "$disk")" = "$capacity"
        set -- "$@" -drive "if=none,format=raw,id=scratch,file=$disk" \
            -device usb-storage,bus=xhci.0,port=1,drive=scratch,serial=A1ROLES
        limit=550
        case "$mode" in role-pair|role-case) limit=1200 ;; esac
    fi
    if test "$media" = yes; then
        if test "$mode" = install-readback || test "$mode" = group-tools || test "$layered" = yes; then
            filecheck install-readback.sh acb64c3e0d5939265bd834c52719de5a9bb4ed82725f9b3abab9297e1e0c85dc
            . ./install-readback.sh
        else
            test -S os.sock
            test -f export && test ! -L export || exit 2
            test "$(stat -c %u:%a export)" = 0:600
            test "$(wc -c < export)" = 32
            grep -Eq '^[a-f0-9]{32}$' export
            set -- "$@" -blockdev "driver=nbd,server.type=unix,server.path=$PWD/os.sock,export=$(cat export),node-name=media,read-only=on" \
                -device usb-storage,bus=xhci.0,port=1,drive=media
            limit=430
            # Base System triggers a long container consistency check over USB.
            if test "$mode" != os-read; then limit=600; fi
        fi
        if test "$mode" = release-check || test "$mode" = seal-dry || test "$mode" = seal-meta || test "$mode" = seal-apply || test "$mode" = seal-tree; then
            filecheck release-test.sh 2bc6e4f194258d8f5cc9b552743a41ab004b8f5384443de3115b4f9584a4a4fa
            . ./release-test.sh
        fi
        if test "$restore" = yes; then
            # One new sparse file. Never expose a physical disk to ASR.
            test "$(stat -c %u:%a:%F /userdata)" = 0:755:directory
            test "$(readlink -f /userdata)" = /userdata
            test "$(awk '$5=="/userdata"{print $3,$(NF-2)}' /proc/self/mountinfo)" = "179:8 ext4"
            test "$(df -k /userdata | awk 'END{print $4}')" -gt 33554432
            test ! -e install-stage && test ! -L install-stage || exit 2
            stage=$(mktemp -d /userdata/.a1-install.XXXXXX)
            echo "$stage" >install-stage
            test "$(readlink -f "$stage")" = "$stage"
            test "$(stat -c %u:%a:%F "$stage")" = 0:700:directory
            test "$(stat -c %d "$stage")" = "$(stat -c %d /userdata)"
            disk="$stage/target.raw"
            test ! -e "$disk" && test ! -L "$disk" || exit 2
            truncate -s 25769803776 "$disk"
            test "$(stat -c %u:%h:%a:%s:%b "$disk")" = 0:1:600:25769803776:0
            {
                printf '%s' A1-Rockintosh-ASR-ONLY-21G115
                i=0
                while test "$i" -lt 483; do printf '\n'; i=$((i+1)); done
            } >"$out/tag"
            test "$(wc -c <"$out/tag")" -eq 512
            dd if="$out/tag" of="$disk" bs=512 count=1 conv=notrunc 2>/dev/null
            test "$(stat -c %s "$disk")" = 25769803776
            stat -c %d:%i "$disk" >"$out/identity"
            echo "179:8 ext4 25769803776 direct" >"$out/medium"
            set -- "$@" -drive "if=none,format=raw,id=dest,file=$disk,cache=none" \
                -device usb-storage,bus=xhci.0,port=2,drive=dest,serial=A1INSTALL
            if test "$mode" = install-shadow; then
                filecheck install-shadow.sh 044838392f7fc88e4071cfd1ecf518168efa6df881d1b628063843729a808812
                . ./install-shadow.sh
            fi
            limit=43200
            if test "$mode" = install-shadow; then limit=129600; fi
        fi
    fi
    (
        while ! grep -q first-user "$out/counts" 2>/dev/null; do sleep 1; done
        printf '\r' >&4
        while ! grep -Fq '*** Single-user boot ***' "$out/serial"; do sleep 1; done
        sleep 20
        send_line() {
            line=$1
            while test -n "$line"; do
                rest=${line#?}
                printf '%s' "${line%"$rest"}" >&4
                line=$rest
                usleep 150000
            done
            printf '\r' >&4
        }
        await_reply() {
            while ! grep -Eq -e "$1" "$out/serial"; do sleep 1; done
        }
        if test "$scratch" = yes; then
            send_line 'test -b /dev/md0 && test ! -e /dev/disk1 && test -c /dev/rdisk0 && test "$(/bin/dd if=/dev/rdisk0 bs=512 count=1)" = A1-Rockintosh-ROLES-ONLY-21G115;echo A1GUARD-$?-$((11*41))'
            await_reply '^A1GUARD-[0-9]+-451'
            if grep -q '^A1GUARD-0-451' "$out/serial"; then
                send_line '/sbin/newfs_apfs -v Preboot -R b /dev/rdisk0;echo A1PRE-$?-$((31*13))'
                await_reply '^A1PRE-[0-9]+-403'
                if grep -q '^A1PRE-0-403' "$out/serial"; then
                    # -A expects the synthesized APFS container. The control
                    # deliberately passes the original scratch store.
                    target=/dev/rdisk0
                    if test "$mode" != role-store; then
                        send_line 'test -b /dev/disk1 && test -b /dev/disk1s1 && test ! -e /dev/disk2;echo A1NX-$?-$((13*41))'
                        await_reply '^A1NX-[0-9]+-533'
                        target=
                        if grep -q '^A1NX-0-533' "$out/serial"; then target=/dev/disk1; fi
                    fi
                    if test "$mode" = role-pair || test "$mode" = role-case; then
                        if test "$target" = /dev/disk1; then
                            # Never attach any non-scratch disk to these role probes.
                            sysrole=S
                            datarole=D
                            if test "$mode" = role-case; then sysrole=s; datarole=d; fi
                            send_line '/sbin/newfs_apfs -A -v A1System -R '"$sysrole"' /dev/disk1;echo A1SYS-$?-$((53*11))'
                            await_reply '^A1SYS-[0-9]+-583'
                            send_line '/sbin/newfs_apfs -A -v A1Data -R '"$datarole"' /dev/disk1;echo A1DATA-$?-$((53*13))'
                            await_reply '^A1DATA-[0-9]+-689'
                            send_line 'echo A1DISKS /dev/disk*;echo A1MAP-$((53*17))'
                            await_reply '^A1MAP-901'
                        fi
                    elif test -n "$target"; then
                        send_line '/sbin/newfs_apfs -A -v Recovery -R r '"$target"';echo A1REC-$?-$((31*17))'
                        await_reply '^A1REC-[0-9]+-527'
                        send_line '/sbin/newfs_apfs -A -v VM -R v '"$target"';echo A1VM-$?-$((31*19))'
                        await_reply '^A1VM-[0-9]+-589'
                    fi
                    send_line '/sbin/fsck_apfs -n /dev/rdisk0;echo A1CHECK-$?-$((31*23))'
                    await_reply '^A1CHECK-[0-9]+-713'
                fi
            fi
            send_line 'echo A1END-$((31*29))'
        elif test "$mode" = release-check || test "$mode" = seal-dry || test "$mode" = seal-meta || test "$mode" = seal-apply || test "$mode" = seal-tree; then
            release_guest || :
            send_line 'echo A1END-$((7*127))'
        elif test "$layered" = yes; then
            layout_guest || :
            send_line 'echo A1END-$((7*127))'
        elif test "$mode" = install-shadow; then
            run_shadow
        elif test "$restore" = yes; then
            # Disk enumeration can change. Select the new file by its sector tag.
            send_line 'd=x;for n in 0 1;do test "$(/bin/dd if=/dev/rdisk$n bs=512 count=1)" = A1-Rockintosh-ASR-ONLY-21G115 && d=$n;done;echo A1TAG-$d-$((43*11))'
            await_reply '^A1TAG-[x01]-473'
            if grep -q '^A1TAG-[01]-473' "$out/serial"; then
                send_line 's=$((1-d));test -b /dev/md0 && test ! -e /dev/disk2 && /sbin/mount_hfs -o rdonly /dev/disk$s /mnt8;echo A1SRC-$?-$((43*13))'
                await_reply '^A1SRC-[0-9]+-559'
                if grep -q '^A1SRC-0-559' "$out/serial"; then
                    send_line '/sbin/mount;/usr/bin/stat -f "A1SIZE %z" /mnt8/System.dmg;echo A1SZ-$?-$((41*19))'
                    await_reply '^A1SZ-[0-9]+-779'
                    if grep -q '^A1SIZE 12513842166' "$out/serial" &&
                       grep -q '^/dev/disk[01] on /mnt8 (hfs, local, read-only)' "$out/serial"; then
                        send_line 'test "$(/bin/dd if=/dev/rdisk$d bs=512 count=1)" = A1-Rockintosh-ASR-ONLY-21G115 && /sbin/newfs_apfs -v A1Target /dev/rdisk$d;echo A1DST-$?-$((43*17))'
                        await_reply '^A1DST-[0-9]+-731'
                        if grep -q '^A1DST-0-731' "$out/serial"; then
                            send_line 'test -b /dev/disk2 && test -b /dev/disk2s1 && test ! -e /dev/disk3 && test ! -e /dev/disk2s2;echo A1NX-$?-$((43*19))'
                            await_reply '^A1NX-[0-9]+-817'
                            if grep -q '^A1NX-0-817' "$out/serial"; then
                                source=/mnt8/System.dmg
                                if test "$mode" = install-volume; then
                                    source=
                                    send_line '/usr/sbin/hdik /mnt8/System.dmg -nomount;echo A1HD-$?-$((41*23))'
                                    await_reply '^A1HD-[0-9]+-943'
                                    send_line 'echo A1DISKS /dev/disk*;echo A1MAP-$((41*29))'
                                    await_reply '^A1MAP-1189'
                                    if grep -q '^A1HD-0-943' "$out/serial" &&
                                       grep -q '^A1DISKS .* /dev/disk3s2 /dev/disk4 /dev/disk4s1' "$out/serial"; then
                                        send_line '/sbin/mount_apfs -o rdonly /dev/disk4s1 /mnt9;echo A1AP-$?-$((41*31))'
                                        await_reply '^A1AP-[0-9]+-1271'
                                        if grep -q '^A1AP-0-1271' "$out/serial"; then
                                            send_line '/sbin/mount;echo A1RO-$?-$((43*37))'
                                            await_reply '^A1RO-[0-9]+-1591'
                                            if grep -q '^/dev/disk4s1 on /mnt9 (apfs, local, read-only, journaled)' "$out/serial"; then
                                                source=/mnt9
                                            fi
                                        fi
                                    fi
                                fi
                                # Create a new volume. Leave all ASR checks enabled.
                                if test -n "$source"; then
                                    send_line '/usr/sbin/asr restore --source '"$source"' --target /dev/disk2 --verbose;echo A1ASR-$?-$((43*23))'
                                    await_reply '^A1ASR-[0-9]+-989'
                                    send_line 'echo A1POST /dev/disk*;/sbin/mount;echo A1LIST-$?-$((43*29))'
                                    await_reply '^A1LIST-[0-9]+-1247'
                                fi
                                if test "$mode" = install-volume; then
                                    if grep -q '^A1AP-0-1271' "$out/serial"; then
                                        send_line '/sbin/umount /mnt9;echo A1UA-$?-$((41*43))'
                                        await_reply '^A1UA-[0-9]+-1763'
                                    fi
                                    if grep -q '^A1HD-0-943' "$out/serial"; then
                                        send_line '/usr/sbin/hdik -e /dev/disk3;echo A1EJ-$?-$((41*47))'
                                        await_reply '^A1EJ-[0-9]+-1927'
                                    fi
                                fi
                            fi
                            send_line '/sbin/fsck_apfs -n /dev/rdisk$d;echo A1CHECK-$?-$((43*31))'
                            await_reply '^A1CHECK-[0-9]+-1333'
                        fi
                    fi
                    send_line '/sbin/umount /mnt8;echo A1UH-$?-$((41*59))'
                    await_reply '^A1UH-[0-9]+-2419'
                fi
            fi
            send_line 'echo A1END-$((7*127))'
        elif test "$mode" = install-info; then
            send_line '/sbin/mount_hfs -o rdonly /dev/disk0 /mnt8;echo A1HFS-$?-$((41*17))'
            await_reply '^A1HFS-[0-9]+-697'
            if grep -q '^A1HFS-0-697' "$out/serial"; then
                send_line '/sbin/mount;/usr/bin/stat -f "A1SIZE %z" /mnt8/System.dmg;echo A1SZ-$?-$((41*19))'
                await_reply '^A1SZ-[0-9]+-779'
                if grep -q '^A1SIZE 12513842166' "$out/serial"; then
                    send_line '/usr/sbin/hdik /mnt8/System.dmg -nomount;echo A1HD-$?-$((41*23))'
                    await_reply '^A1HD-[0-9]+-943'
                    send_line 'echo A1DISKS /dev/disk*;echo A1MAP-$((41*29))'
                    await_reply '^A1MAP-1189'
                    if grep -q '^A1HD-0-943' "$out/serial"; then
                        send_line '/sbin/mount_apfs -o rdonly /dev/disk2s1 /mnt9;echo A1AP-$?-$((41*31))'
                        await_reply '^A1AP-[0-9]+-1271'
                        if grep -q '^A1AP-0-1271' "$out/serial"; then
                            send_line '/sbin/mount;cat /mnt9/System/Library/CoreServices/SystemVersion.plist;echo A1VER-$?-$((41*37))'
                            await_reply '^A1VER-[0-9]+-1517'
                            send_line '/sbin/umount /mnt9;echo A1UA-$?-$((41*43))'
                            await_reply '^A1UA-[0-9]+-1763'
                        fi
                        send_line '/usr/sbin/hdik -e /dev/disk1;echo A1EJ-$?-$((41*47))'
                        await_reply '^A1EJ-[0-9]+-1927'
                    fi
                    send_line '/usr/sbin/asr info --source /mnt8/System.dmg;echo A1INFO-$?-$((41*53))'
                    await_reply '^A1INFO-[0-9]+-2173'
                fi
                send_line '/sbin/umount /mnt8;echo A1UH-$?-$((41*59))'
                await_reply '^A1UH-[0-9]+-2419'
            fi
            send_line 'echo A1END-$((7*127))'
        elif test "$media" = yes; then
            send_line 'echo A1DEV /dev/disk*'
            if test "$mode" = install-readback || test "$mode" = group-tools; then
                send_line 'test -b /dev/md0 && test -b /dev/disk1s1 && test ! -e /dev/disk2 && /sbin/mount_apfs -o rdonly /dev/disk1s2 /mnt8;echo A1M-$?-$((17*13))'
            else
                send_line '/sbin/mount_apfs -o rdonly /dev/disk1s1 /mnt8;echo A1M-$?-$((17*13))'
            fi
            await_reply '^A1M-[0-9]+-221'
            if grep -q '^A1M-0-221' "$out/serial"; then
                send_line '/sbin/mount;cd /mnt8;echo A1CD-$?-$((17*19))'
                await_reply '^A1CD-[0-9]+-323'
                if grep -q '^A1CD-0-323' "$out/serial"; then
                    if test "$mode" = group-tools; then
                        # Read-only inventory. Always use the genuine release tool from its original path.
                        send_line 'test ! -e /usr/sbin/diskutil && test -x /mnt8/usr/sbin/diskutil && /usr/bin/stat -f "A1TOOL %z" /mnt8/usr/sbin/diskutil;echo A1PATH-$?-$((59*11))'
                        await_reply '^A1PATH-[0-9]+-649'
                        if grep -q '^A1PATH-0-649' "$out/serial" &&
                           grep -q '^A1TOOL 1143776' "$out/serial" &&
                           grep -q '^/dev/disk1s2 on /mnt8 (apfs, local, read-only, journaled)' "$out/serial"; then
                            send_line '/mnt8/usr/sbin/diskutil apfs listVolumeGroups disk1;echo A1GROUP-$?-$((59*13))'
                            await_reply '^A1GROUP-[0-9]+-767'
                        fi
                        send_line '/System/Library/Filesystems/apfs.fs/Contents/Resources/apfs.util -p /dev/disk1s2;r=$?;echo;echo A1PROBE-$r-$((59*17))'
                        await_reply '^A1PROBE-[0-9]+-1003'
                    elif test "$mode" = os-tools; then
                        send_line '/usr/bin/cksum usr/bin/uname usr/bin/sw_vers;echo A1CRC-$?-$((17*31))'
                        await_reply '^A1CRC-[0-9]+-527'
                        send_line 'cd /;/usr/sbin/chroot /mnt8 /usr/bin/uname -srm;echo A1X-$?-$((23*31))'
                        await_reply '^A1X-[0-9]+-713'
                        send_line '/usr/sbin/chroot /mnt8 /usr/bin/sw_vers;echo A1V-$?-$((19*31))'
                        await_reply '^A1V-[0-9]+-589'
                    else
                        send_line '/usr/bin/stat -f "A1STAT %z %N" sbin/launchd usr/lib/dyld usr/libexec/configd;echo A1L-$?-$((23*11))'
                        await_reply '^A1L-[0-9]+-253'
                        send_line 'cd System/Library;cat CoreServices/SystemVersion.plist;echo A1PL-$?-$((23*17))'
                        await_reply '^A1PL-[0-9]+-391'
                        if test "$mode" = os-read || test "$mode" = install-readback; then
                            send_line '/usr/bin/stat -f "A1STAT %z %N" CoreServices/{Finder,loginwindow}.app/Contents/MacOS/* PrivateFrameworks/SkyLight.framework/Versions/A/Resources/WindowServer;echo A1D-$?-$((19*23))'
                            await_reply '^A1D-[0-9]+-437'
                        else
                            send_line 'echo A1APP /mnt8/Applications/*.app /mnt8/System/Applications/*.app;echo A1B-$((19*17))'
                            await_reply '^A1B-323'
                        fi
                    fi
                fi
                send_line 'cd /;/sbin/umount /mnt8;echo A1U-$?-$((13*29))'
                await_reply '^A1U-[0-9]+-377'
                if test "$mode" = group-tools && grep -q '^A1U-0-377' "$out/serial"; then
                    # Only the stock verifier, with its default checks, on an unmounted read-only disk.
                    send_line '/System/Library/Filesystems/apfs.fs/Contents/Resources/apfs_checkseal /dev/rdisk1s2;echo A1SEAL-$?-$((59*19))'
                    await_reply '^A1SEAL-[0-9]+-1121'
                fi
            fi
            send_line 'echo A1END-$((7*127))'
        elif test "$registry" = yes; then
            send_line 'test -b /dev/md0 && test ! -e /dev/disk0 && test -x /usr/sbin/ioreg;echo A1GUARD-$?-$((83*2))'
            await_reply '^A1GUARD-[0-9]+-166'
            if grep -q '^A1GUARD-0-166' "$out/serial"; then
                send_line '/usr/sbin/ioreg -p IOService -w 0;echo A1TREE-$?-$((83*3))'
                await_reply '^A1TREE-[0-9]+-249'
                send_line '/usr/sbin/ioreg -r -c IONetworkInterface -w 0;echo A1NET-$?-$((83*4))'
                await_reply '^A1NET-[0-9]+-332'
                send_line '/usr/sbin/ioreg -r -c IOHIDDevice -w 0;echo A1HID-$?-$((83*5))'
                await_reply '^A1HID-[0-9]+-415'
                send_line '/usr/sbin/ioreg -r -c IOAudioEngine -w 0;echo A1SND-$?-$((83*6))'
                await_reply '^A1SND-[0-9]+-498'
                if test "$mode" != registry; then
                    send_line '/usr/sbin/ioreg -r -c IONetworkInterface -l -w 0 -d 1;echo A1ATTR-$?-$((83*8))'
                    await_reply '^A1ATTR-[0-9]+-664'
                    send_line '/usr/sbin/ioreg -r -c AppleVirtIONetwork -l -w 0 -d 1;echo A1LINK-$?-$((83*9))'
                    await_reply '^A1LINK-[0-9]+-747'
                fi
                if test "$mode" = registry-repeat; then
                    send_line '/usr/sbin/ioreg -p IOService -w 0;echo A1LATE-$?-$((83*10))'
                    await_reply '^A1LATE-[0-9]+-830'
                    send_line '/usr/sbin/ioreg -r -c IOAudioEngine -w 0;echo A1ENGINE-$?-$((83*11))'
                    await_reply '^A1ENGINE-[0-9]+-913'
                    send_line '/usr/sbin/ioreg -r -c AppleVirtIOSound -w 0 -d 1;echo A1CARD-$?-$((83*12))'
                    await_reply '^A1CARD-[0-9]+-996'
                fi
            fi
            send_line 'echo A1END-$((83*7))'
        elif test "$mode" = tree-help; then
            send_line 'test -b /dev/md0 && test ! -e /dev/disk0;echo A1GUARD-$?-$((101*2))'
            await_reply '^A1GUARD-[0-9]+-202'
            if grep -q '^A1GUARD-0-202' "$out/serial"; then
                send_line '/usr/sbin/mtree -h;echo A1USAGE-$?-$((101*3))'
                await_reply '^A1USAGE-[0-9]+-303'
                send_line '/sbin/mount_tmpfs -h;echo A1TMP-$?-$((101*4))'
                await_reply '^A1TMP-[0-9]+-404'
                send_line 'ls /usr/bin/{head,plutil,wc,stat,shasum} /sbin/*tmp* /usr/sbin/*tree*;echo A1LOC-$?-$((101*5))'
                await_reply '^A1LOC-[0-9]+-505'
            fi
            send_line 'echo A1END-$((101*7))'
        elif test "$mode" = apfs-help; then
            send_line 'test -b /dev/md0 && test ! -e /dev/disk0 && cd /System/Library/Filesystems/apfs.fs/Contents/Resources;echo A1TOOLS-$?-$((89*2))'
            await_reply '^A1TOOLS-[0-9]+-178'
            if grep -q '^A1TOOLS-0-178' "$out/serial"; then
                send_line './apfs_checkdigest -h;echo A1DIGEST-$?-$((89*3))'
                await_reply '^A1DIGEST-[0-9]+-267'
                send_line './apfs_sealvolume -h;echo A1MAKE-$?-$((89*4))'
                await_reply '^A1MAKE-[0-9]+-356'
                send_line './apfs_checkseal -h;echo A1SEAL-$?-$((89*5))'
                await_reply '^A1SEAL-[0-9]+-445'
                send_line './apfs_boot_util -h;echo A1BOOT-$?-$((89*6))'
                await_reply '^A1BOOT-[0-9]+-534'
            fi
            send_line 'echo A1END-$((89*7))'
        elif test "$mode" = survey; then
            send_line 'uname -srm;echo A1ENV-$((14*29))'
            await_reply A1ENV-406
            send_line '/usr/sbin/asr help;echo A1ASR-$?-$((24*27))'
            await_reply '^A1ASR-[0-9]+-648'
            send_line '/sbin/newfs_apfs;echo A1NEW-$?-$((13*31))'
            await_reply '^A1NEW-[0-9]+-403'
            send_line 'echo A1END-$((17*43))'
        else
            send_line 'echo A1SUM-$((173+246));uname -srm;echo A1OK-$((97-42))'
        fi
        echo sent >"$out/sent"
    ) &
    sender=$!
    if test "$restore" = yes; then ulimit -f 50331648
    elif test "$mode" = seal-apply || test "$mode" = seal-tree; then ulimit -f 12582912
    elif test "$layered" = yes; then ulimit -f 524288
    elif test "$scratch" = yes; then ulimit -f 3145728
    else ulimit -f 16384; fi
else
    args=large.args
    image=direct.img
    case "$mode" in
        writer|reader) image=$mode.img ;;
    esac
    filecheck "$image" "$(cat active/digest)"
    disk="$out/data.img"
    cache=
    if test "$mode" = writer || test "$mode" = reader; then
        test "$(stat -c %u:%a:%F /userdata)" = 0:755:directory
        test "$(readlink -f /userdata)" = /userdata
        test "$(awk '$5=="/userdata"{print $3,$(NF-2)}' /proc/self/mountinfo)" = "179:8 ext4"
        if test "$mode" = writer; then
            test ! -e a64-stage && test ! -L a64-stage || exit 2
            test "$(df -k /userdata | awk 'END{print $4}')" -gt 3145728
            stage=$(mktemp -d /userdata/.a1-disk.XXXXXX)
            echo "$stage" >a64-stage
        else
            test -f a64-stage && test ! -L a64-stage || exit 2
            stage=$(cat a64-stage)
        fi
        echo "$stage" | grep -Eq '^/userdata/\.a1-disk\.[a-zA-Z0-9]{6}$'
        test "$(readlink -f "$stage")" = "$stage"
        test "$(stat -c %u:%a:%F "$stage")" = 0:700:directory
        test "$(stat -c %d "$stage")" = "$(stat -c %d /userdata)"
        disk="$stage/data.img"
        cache=,cache=none
        echo "179:8 ext4 direct" >"$out/medium"
    fi
    if test "$mode" = reader; then
        filecheck "$disk" "$(cat active/disk)"
        test "$(stat -c %u:%h:%s "$disk")" = 0:1:1073741824
        set -- -drive "if=none,format=raw,id=scratch,file=$disk$cache,readonly=on" \
            -device usb-storage,bus=xhci.0,port=1,drive=scratch,serial=A1REPLAY
    else
        test "$(df -k . | awk 'END {print $4}')" -gt 1572864
        test ! -e "$disk" && test ! -L "$disk" || exit 2
        truncate -s 1073741824 "$disk"
        test "$(stat -c %u:%h:%a:%b "$disk")" = 0:1:600:0
        set -- -drive "if=none,format=raw,id=scratch,file=$disk$cache" \
            -device usb-storage,bus=xhci.0,port=1,drive=scratch,serial=A1EMPTY
        # The guest checks this disposable disk tag before creating a filesystem.
        {
            printf '%s' A1-Rockintosh-TEST-ONLY-20261230
            i=0
            while test "$i" -lt 480; do printf '\n'; i=$((i+1)); done
        } >"$out/tag"
        test "$(wc -c <"$out/tag")" -eq 512
        dd if="$out/tag" of="$disk" bs=512 count=1 conv=notrunc 2>/dev/null
        test "$(stat -c %s "$disk")" = 1073741824
    fi
    limit=530
    if test "$mode" = stock; then limit=220; fi
    ulimit -f 2097152
    set -- "$@" -serial "file:$out/serial"
fi
# No HMP reply or register value is saved. Keep only state and equality flags.
mkfifo "$out/in" "$out/replies"
exec 3<>"$out/in"
awk '
function reg(name,  p) {
    p=index($0,name "=")
    return p ? tolower(substr($0,p+length(name)+1,16)) : ""
}
function control(a,b,    x,y,d) {
    d="0123456789abcdef"
    x=index(d,substr(a,15,1))-1
    y=index(d,substr(b,15,1))-1
    return length(a)==16 && length(b)==16 && substr(a,1,14)==substr(b,1,14) &&
           substr(a,16)==substr(b,16) && (x==8 || x==9 || x==12 || x==13) && x-y==6
}
/"error":/ {print "query-error";fflush()}
/PSTATE=/ {
    pc=reg("PC")
    el=($0~/ EL1t / ? 1 : ($0~/ EL0t / ? 0 : 2))
    mask=substr(reg("PSTATE"),14)=="3c4"
    same=(length(pc)==16 && pc==last)
    pair=el==1 && mask && control(reg("X01"),reg("X04"))
    print "sample",++n,el,mask+0,same+0,pair+0
    last=pc
    fflush()
}' <"$out/replies" >"$out/samples" &
filter=$!
(
    echo '{"execute":"qmp_capabilities"}' >&3
    if test "$layered" = yes; then layer_start || exit 1; fi
    while sleep 5; do
        if test "$direct" = yes && grep -q 'panic(cpu' "$out/serial"; then
            sleep 10
            echo '{"execute":"quit"}' >&3
            break
        fi
        # Stop only on a final guest response or operator request for a stalled disposable trial.
        if { test "$restore" = yes && test -f "$out/stop"; } ||
           { test "$mode" = reader &&
             grep -q 'A1FILE-unmounted' "$out/serial" &&
             grep -q 'org[.]rockintosh[.]reader .*exited due to exit(0)' "$out/serial"; } ||
           { test "$mode" = terminal &&
             grep -q 'A1SUM-419' "$out/serial" && grep -q 'A1OK-55' "$out/serial"; } ||
           { test "$scratch" = yes && grep -q '^A1END-899' "$out/serial"; } ||
           { test "$media" = yes && grep -q '^A1END-889' "$out/serial"; } ||
           { test "$registry" = yes && grep -q '^A1END-581' "$out/serial"; } ||
           { test "$mode" = tree-help && grep -q '^A1END-707' "$out/serial"; } ||
           { test "$mode" = apfs-help && grep -q '^A1END-623' "$out/serial"; } ||
           { test "$mode" = survey && grep -q 'A1END-731' "$out/serial"; }; then
            echo '{"execute":"quit"}' >&3
            break
        fi
        echo '{"execute":"human-monitor-command","arguments":{"command-line":"info registers"}}' >&3
    done
) &
sampler=$!
mkfifo "$out/io"
awk -v mode="$mode" '/^A1PAIR /{print;fflush()}
/^A1API /{if($3=="root_search" || $3=="root_node" || $3=="mount_change" || $4=="/sbin/launchd" || $4=="/usr/lib/dyld"){print;fflush()}}
/^Exception return from AArch64 EL2 to AArch64 EL1 PC / {boot++}
/^Exception return from AArch64 EL1 to AArch64 EL1 PC / {kernel++}
/^Exception return from AArch64 EL1 to AArch64 EL0 PC / {user++;if(user==1){print "first-user";fflush()}}
/^Taking exception / {call=($0 ~ /\[SVC\]/)}
/^\.\.\.from EL0 to EL1/ {back++; if (call) svc++; call=0}
/^pl031_read /{clock++}
/^scsi_disk_dma_command_READ /{rd++;bytes+=512*($NF+0)}
/^scsi_disk_dma_command_WRITE /{wr++}
/^Exception return from AArch64 / {if(++n%1000==0){print "progress",n,user+0,svc+0,rd+0,wr+0;fflush()}}
/^m12-(io|a64)-qemu: / {print;fflush()}
/^pl011_fifo_rx_put /{push++}
/^pl011_read_fifo /{take++}
/^pl011_fifo_rx_full /{full++}
END {if(mode=="terminal" || mode=="survey" || mode=="tree-help" || mode=="apfs-help" || mode=="registry" || mode=="registry-audio" || mode=="registry-link" || mode=="registry-repeat" || mode=="os-read" || mode=="role-small" || mode=="role-store" || mode=="roles" || mode=="role-pair" || mode=="role-case" || mode=="base-read" || mode=="release-check" || mode=="seal-dry" || mode=="seal-meta" || mode=="seal-apply" || mode=="seal-tree" || mode=="os-tools" || mode=="install-info" || mode=="install-target" || mode=="install-volume" || mode=="install-shadow" || mode=="install-readback" || mode=="group-tools" || mode=="layout-write" || mode=="layout-read")print "fifo",push+0,take+0,full+0;print "boot",boot+0,"kernel",kernel+0,"user",user+0,"back",back+0,"svc",svc+0,"clock",clock+0;printf "rd %d bytes %.0f wr %d\n",rd+0,bytes+0,wr+0}' <"$out/io" >"$out/counts" &
reader=$!
if test "$direct" = yes; then
    set -- -device loader,file=system.tc,addr=0x62fac000,force-raw=on \
        -device loader,file=mapped.payload,addr=0x68044000,force-raw=on "$@"
else
    set -- -device "loader,file=$image,addr=0x68400000,force-raw=on" \
        -device loader,file=recovery.tc,addr=0x63000000,force-raw=on "$@"
fi
rc=0
LD_LIBRARY_PATH=../usb-run timeout -k 3 "$limit" "$exe" \
    -machine "virt,virtualization=on,gic-version=3,highmem=off,msi=gicv2m" \
    -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
    -accel tcg,thread=single -m 2816M -smp 1 -nodefaults -nographic -no-reboot -nic none -monitor none \
    -device "loader,file=ctx.bin,addr=0x40200000,cpu-num=0,force-raw=on" \
    -device loader,file=KernelCache.raw,addr=0x63004000,force-raw=on \
    -device "loader,file=$tree,addr=0x68000000,force-raw=on" \
    -device "loader,file=$args,addr=0x68040000,force-raw=on" \
    -rtc "base=$utc,clock=vm" \
    -trace enable=pl031_read -trace enable=scsi_disk_dma_command_READ -trace enable=scsi_disk_dma_command_WRITE \
    -plugin ./paired.so \
    -device nec-usb-xhci,id=xhci,bus=pcie.0,addr="$xhci_slot",conditional-intr-mapping=on,msi=off,msix=off \
    "$@" -qmp stdio -d int <"$out/in" >"$out/replies" 2>"$out/io" || rc=$?
if test "$mode" = terminal || test "$mode" = survey || test "$mode" = tree-help || test "$mode" = apfs-help || test "$registry" = yes || test "$scratch" = yes || test "$media" = yes; then
    kill "$sender" "$stream" 2>/dev/null || :
    wait "$sender" 2>/dev/null || :
    wait "$stream" 2>/dev/null || :
    exec 4>&-
    rm "$out/keys.in" "$out/keys.out"
fi
kill "$sampler" 2>/dev/null || :
wait "$sampler" 2>/dev/null || :
exec 3>&-
wait "$filter"
rm "$out/in" "$out/replies"
wait "$reader"
rm "$out/io"
if test "$registry" = yes && test -S "$out/wire"; then rm "$out/wire"; fi
echo "$rc" >"$out/rc"
if test "$mode" = role-case || test "$mode" = role-pair; then
    test -f "$disk" && test ! -L "$disk" || exit 2
    test "$(stat -c %u:%a:%h:%s "$disk")" = 0:600:1:1610612736
    sha256sum "$disk" | cut -c1-64 >"$out/disk-sha"
fi
if test "$mode" = reader || test "$mode" = writer; then
    dd if="$disk" of="$out/geometry" bs=1 skip=32 count=16 2>/dev/null
fi
if test "$mode" = install-readback || test "$mode" = group-tools || test "$layered" = yes || test "$direct" = yes; then
    test "$(stat -c %d:%i "$disk")" = "$(cat "$trial/identity")"
    test "$(stat -c %b "$disk")" = "$(cat "$trial/sectors")"
    filecheck "$disk" "$expected"
    if test "$layered" = yes; then layer_done; fi
    echo identical >"$out/checked"
elif test "$mode" = reader; then
    filecheck "$disk" "$(cat active/disk)"
    echo identical >"$out/checked"
elif test "$restore" = yes; then
    test "$(stat -c %d:%i "$disk")" = "$(cat "$out/identity")"
    test "$(stat -c %u:%h:%a:%s "$disk")" = 0:1:600:25769803776
    sync
    stat -c %b "$disk" >"$out/sectors"
    dd if="$disk" of="$out/geometry" bs=1 skip=32 count=16 2>/dev/null
    sha256sum "$disk" | cut -c1-64 >"$out/disk-sha"
elif test "$mode" = writer; then
    sync
    sha256sum "$disk" | cut -c1-64 >"$out/disk-sha"
fi
if test "$mode" = release-check || test "$mode" = seal-dry || test "$mode" = seal-meta || test "$mode" = seal-apply || test "$mode" = seal-tree; then
    filecheck "$release_disk" "$release_hash"
    echo identical >"$out/release-check"
fi
echo status="$rc"
case "$mode" in
    terminal|survey|tree-help|apfs-help|registry|registry-audio|registry-link|registry-repeat|roles|role-small|role-store|role-pair|role-case|os-read|base-read|release-check|os-tools|install-info|install-target|install-volume|install-shadow|install-readback|group-tools|layout-write|layout-read|seal-dry|seal-meta|seal-apply|seal-tree|layout-boot|install-boot|reader) test "$rc" = 0 || test "$rc" = 124 ;;
    *) test "$rc" = 124 ;;
esac
