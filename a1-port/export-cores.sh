#!/bin/sh
# SPDX-License-Identifier: MIT
# Only emit the counters recorded by the CPU observer and fixed boot labels.
set -eu
cd "$(dirname "$0")"
test "$#" = 6
for d in "$@"; do
    echo "$d" | grep -Eq '^(\./)?cpu\.[a-zA-Z0-9]{6}$'
    test ! -L "$d"
    test "$(stat -c %u:%a:%F "$d")" = 0:700:directory
    test ! -e "$d/root.img"
    test "$(cat "$d/status")" = 124
    grep -Fxq gicv3_redist_write "$d/events"
    case "$(cat "$d/settings")" in
        'cpus=timers tcg=single'|'cpus=timers tcg=multi') n=4 ;;
        'cpus=1 tcg=single') n=1 ;;
        'cpus=2 tcg=single'|'cpus=2 tcg=multi') n=2 ;;
        *) exit 2 ;;
    esac
    cat "$d/settings"
    grep -Ex 'index=[12]' "$d/watch"
    echo "timeout=124"
    if [ "$n" = 4 ]; then
        grep -Fx 'A1TIMER el1=4 cntv=32 cntp=32 fiq=64 sgi=6 early=0 pass' "$d/serial"
    else
        if grep -Eq 'panic\(|^\[VIRT\] (stop|unsupported|entropy source failed)' "$d/serial"; then exit 1; fi
        grep -aoE 'ApplePSCI - (PSCI version 1\.1|started)|PCI configuration end|disk1s1 mount-complete volume ramdisk|Darwin Kernel Version 27\.2\.0|BSD root: disk1s1' "$d/serial"
    fi
    for f in counts gic; do
        tail -n "$((n+1))" "$d/$f" | grep -E '^[a-z0-9= ]+$'
    done
    grep -E '^(A1CORE [0-3] [A-Za-z0-9_]+ [0-9]+ [0-9]+ [0-9]+|A1CORE end [124] 32 [0-9]+|GIC cpu=[0-3] [a-z0-9= ]+)$' "$d/cores"
    echo end
done
