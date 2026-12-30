#!/bin/sh
# SPDX-License-Identifier: MIT
# Run in the SDK working area with a completed build-contexts.sh tree.
set -eu
umask 077
test "$#" = 1
test ! -e "$1/build-m12-a64"
here=$(dirname "$(realpath "$0")")
export A1_PROFILE="$here/a64_profile.py"
script=$(mktemp)
trap 'rm -f "$script"' EXIT
sed -e 's/m12-io/m12-a64/g' \
    -e '/^cp -a qemu-11\.1\.4 build-m12-a64\/src$/a python3 -B "$A1_PROFILE" build-m12-a64/src' \
    "$here/build-m12-io.sh" >"$script"
grep -q '^python3 -B .*build-m12-a64/src$' "$script"
sh "$script" "$1"
