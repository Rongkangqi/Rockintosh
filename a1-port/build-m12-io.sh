#!/bin/sh
# SPDX-License-Identifier: MIT
# Build a second emulator in a dedicated --monterey tree after build-contexts.sh.
set -eu
umask 077
test "$#" = 1
cd "$1"
test ! -e m12-io-qemu
test ! -L m12-io-qemu
sha256sum -c context-qemu.sha
cfg=qemu-11.1.4/configs/devices/aarch64-softmmu/default.mak
test "$(sha256sum "$cfg" | cut -d' ' -f1)" = d8861fc8db4635236329fd56e1610425e0c3f63831f2dbf6b16de3a0000ea1c9
. ./env.sh
export PYTHONHASHSEED=0
mkdir build-m12-io
cp -a qemu-11.1.4 build-m12-io/src
test ! -e m12-io-clangxx && test ! -L m12-io-clangxx
sed 's/--driver-mode=gcc/--driver-mode=g++/' cross-clang >m12-io-clangxx
chmod 700 m12-io-clangxx
export PKG_CONFIG=/usr/bin/pkg-config
cd build-m12-io
src=$PWD/src
cfg=$src/configs/devices/aarch64-softmmu/default.mak
printf 'CONFIG_%s=y\n' VIRTIO_PCI VIRTIO_NET VIRTIO_INPUT VIRTIO_BLK VIRTIO_SND >>"$cfg"
mkdir out
cd out
"$src"/configure --prefix="$base/io-out" --target-list=aarch64-softmmu \
    --cross-prefix="$cross" --cc="$base/cross-clang" --cxx="$base/m12-io-clangxx" --without-default-devices --python="$base/host/bin/python" \
    --host-cc=/usr/bin/gcc --ninja="$base/host/bin/ninja" \
    --extra-cflags="-I$sysroot/usr/include -O2" \
    --extra-ldflags="-L$lib -Wl,--allow-shlib-undefined" \
    --without-default-features --disable-werror --disable-docs --disable-download --disable-user \
    --disable-debug-info --disable-tools --disable-guest-agent --disable-strip \
    --enable-system --enable-tcg --enable-plugins --enable-pixman --enable-nettle --enable-fdt=system \
    > outer.log 2>&1 || { tail -28 outer.log; exit 1; }
ninja -j6 qemu-system-aarch64
for feature in VIRTIO_PCI VIRTIO_NET VIRTIO_INPUT VIRTIO_BLK VIRTIO_SND; do
    grep -qx "CONFIG_$feature=y" aarch64-softmmu-config-devices.mak
done
cd ../..
"$cross"strip --strip-unneeded -o m12-io-qemu build-m12-io/out/qemu-system-aarch64
sha256sum m12-io-qemu >m12-io-qemu.sha
cat m12-io-qemu.sha
