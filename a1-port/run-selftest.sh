#!/bin/sh
# Count mode switches in a pipe. Never write raw exception or register traces.
set -eu
umask 077
ulimit -c 0
cd "$(dirname "$0")"
test "$#" = 1
unset A1_LAB_DEVICE
case "$1" in original) exe=rtc/a1-qemu; sha=rtc/build.sha;; rebuilt) exe=rtc/a1-rebuilt; sha=rtc/rebuilt.sha;; *) exit 2;; esac
test -f "$exe" && test ! -L "$exe" || exit 1
sum=$(sha256sum "$exe")
test "$sum" = "$(cat "$sha")"
echo "$1 $sum"
test "$(uname -m)" = aarch64
for d in . rtc usb-run; do test "$(stat -f -c %T "$d")" = tmpfs; done
test "$(sha256sum transitions.bin | cut -d' ' -f1)" = df7367c29e0693aef42404ab176d4b2aa11a4030c238b3f41b08d2a50be315d8
(cd usb-run && sha256sum -c SHA256SUMS >/dev/null)
chmod 700 "$exe"
out=$(mktemp -d ./elcount.XXXXXX)

count() {
    (
        rc=0
        LD_LIBRARY_PATH="$PWD/usb-run" timeout -k 2 "$limit" "$exe" \
            -d int -machine virt,virtualization=on,gic-version=3,highmem=off \
            -cpu max,pauth=on,pauth-impdef=off,pauth-qarma5=on,pauth-qarma3=off,cntfrq=62500000,sme=off \
            -accel tcg,thread=single -m "$mb" -smp 1 -nodefaults -nographic \
            -monitor none -nic none -no-reboot "$@" || rc=$?
        echo "$rc" >"$out/$name.rc"
    ) 2>&1 | LC_ALL=C awk '
    /^Exception return from AArch64 EL2 to AArch64 EL1 PC / {boot++}
    /^Exception return from AArch64 EL1 to AArch64 EL1 PC / {kernel++}
    /^Exception return from AArch64 EL1 to AArch64 EL0 PC / {user++}
    /^Taking exception / {svc=($0 ~ /\[SVC\]/)}
    /^\.\.\.from EL0 to EL1/ {back++; if (svc) calls++; svc=0}
    END {printf "EL2_EL1=%d EL1_EL1=%d EL1_EL0=%d EL0_EL1=%d EL0_SVC=%d\n",boot,kernel,user,back,calls}' >"$out/$name.counts"
    echo "$name limit=$limit rc=$(cat "$out/$name.rc") $(cat "$out/$name.counts")"
    test "$(cat "$out/$name.rc")" = 124
}
name=control
mb=128M
limit=2
count -serial null -device loader,file=transitions.bin,addr=0x40200000,cpu-num=0,force-raw=on
grep -qx 'EL2_EL1=1 EL1_EL1=0 EL1_EL0=3 EL0_EL1=3 EL0_SVC=3' "$out/control.counts"
