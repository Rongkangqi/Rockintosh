#!/bin/bash
# SPDX-License-Identifier: MIT
# Build a tiny filesystem preparation VM from a private copy of the A1 Linux SDK.
set -euo pipefail
umask 077
here=$(dirname "$(realpath "$0")")
test "$#" = 1
config=$(mktemp)
trap 'rm -f "$config"' EXIT
sed '/^CONFIG_DEVTMPFS=y$/a CONFIG_BLOCK=y\nCONFIG_BLK_DEV=y\nCONFIG_MISC_FILESYSTEMS=y\nCONFIG_VIRTIO_BLK=y\nCONFIG_HFSPLUS_FS=y\nCONFIG_NLS=y\nCONFIG_NLS_UTF8=y' \
    "$here/build-loop.sh" >"$config"
A1_GUEST=loop bash "$config" "$1"
mv "$1/loop.Image" "$1/hfs.Image"
