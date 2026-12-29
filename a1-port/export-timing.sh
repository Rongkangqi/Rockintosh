#!/bin/sh
# SPDX-License-Identifier: MIT
# Save only fixed labels and bounded aggregate counters, never the raw serial.
set -eu
umask 077
cd "$(dirname "$0")"
test "$#" = 5
for d in "$@"; do
    echo "$d" | grep -Eq '^(\./)?cpu\.[a-zA-Z0-9]{6}$'
    test ! -L "$d"
    test "$(stat -c %u:%a:%F "$d")" = 0:700:directory
    test ! -e "$d/root.img"
    test "$(cat "$d/status")" = 124
    test "$(cat "$d/watch")" = index=2
    grep -Fxq gicv3_redist_write "$d/events"
    case "$(cat "$d/settings")" in
        'cpus=timers tcg=single') n=4; control=yes ;;
        'cpus=2 tcg=single') n=2; control=no ;;
        'cpus=4 tcg=single') n=4; control=no ;;
        *) exit 2 ;;
    esac
    cat "$d/settings"
    grep -Ex 'time=(wall|ic2|ic5)' "$d/time-mode"
    echo 'index=2 timeout=124'
    if [ "$control" = yes ]; then
        grep -Fx 'A1TIMER el1=4 cntv=32 cntp=32 fiq=64 sgi=6 early=0 pass' "$d/serial"
    else
        if grep -Eq 'panic\(|^\[VIRT\] (stop|unsupported|entropy source failed)' "$d/serial"; then exit 1; fi
        grep -aoE 'ApplePSCI - (PSCI version 1\.1|started)|PCI configuration end|disk1s1 mount-complete volume ramdisk|Darwin Kernel Version 27\.2\.0|BSD root: disk1s1' "$d/serial"
    fi
    for f in counts gic; do
        tail -n "$((n+1))" "$d/$f" | grep -E '^[a-z0-9= ]+$'
    done
    grep -E '^(cpu=[0-3] exception=[0-9]+ count=[0-9]+ last=[0-9]+|unparsed=[0-9]+)$' "$d/exceptions"
    grep -E '^(A1CORE [0-3] [A-Za-z0-9_]+ [0-9]+ [0-9]+ [0-9]+|A1CORE end [24] 32 [0-9]+|GIC cpu=[0-3] [a-z0-9= ]+)$' "$d/cores"
    echo end
done
