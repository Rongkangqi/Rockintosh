#!/bin/sh
# Offline build on x86_64 Ubuntu with an RK3576 SDK. No install or sudo.
set -eu
umask 077
profile=clock
if [ "${1-}" = --monterey ]; then profile=monterey; shift; fi
if [ "${1-}" = --block ]; then profile=block; shift; fi
if [ "$profile" = clock ] && [ "${1-}" = --frame ]; then profile=frame; shift; fi
inputs=0
if [ "$profile" = clock ] && [ "${1-}" = --input ]; then profile=frame; inputs=1; shift; fi
test "$#" = 2 || { echo 'usage: sh build-emulator.sh [--block|--frame|--input|--monterey] INPUTS NEW_DIRECTORY' >&2; exit 2; }
here=$(dirname "$(realpath "$0")")
input=$(realpath "$1")
mkdir -m 700 -- "$2"
cd "$2"
case "$PWD" in *[!a-zA-Z0-9_./-]*) echo "use a simple build path" >&2; exit 2;; esac
mkdir pkgs hostdeps libs gpg
while read -r digest file; do
    cp -L "$input/$file" "$file"
done <"$here/model-build.lock"
sha256sum -c "$here/model-build.lock"
export GNUPGHOME=$PWD/gpg
gpg --batch --import "$input/qemu.pub"
gpg --batch --status-fd 1 --verify "$input/qemu-11.1.4.tar.xz.sig" qemu-11.1.4.tar.xz >sig.log
grep -q '^\[GNUPG:\] VALIDSIG CEACC9E15534EBABB82D3FA03353C9CEF108B584 ' sig.log
tar -xf qemu-11.1.4.tar.xz
if [ "$profile" = monterey ]; then
    export PYTHONHASHSEED=0
    python3 -B "$here/monterey_machine.py" qemu-11.1.4
elif [ "$profile" != clock ]; then
    # Keep decodetree's Python set iteration stable at a given toolchain and path.
    export PYTHONHASHSEED=0
    # A separate build. Stock QEMU device sources, just select the PCI storage models.
    printf 'CONFIG_%s=y\n' ARM_VIRT GENERIC_LOADER VIRTIO_PCI VIRTIO_BLK VMAPPLE_VIRTIO_BLK \
        USB_XHCI_NEC USB_HID USB_STORAGE_CLASSIC >qemu-11.1.4/configs/devices/aarch64-softmmu/default.mak
    if [ "$profile" = frame ]; then
        python3 -B "$here/prepare_msi.py" qemu-11.1.4
        printf 'CONFIG_%s=y\n' VIRTIO_NET USB_NETWORK >>qemu-11.1.4/configs/devices/aarch64-softmmu/default.mak
        if [ "$inputs" = 1 ]; then
            echo 'CONFIG_VIRTIO_INPUT=y' >>qemu-11.1.4/configs/devices/aarch64-softmmu/default.mak
        fi
    fi
else
    python3 -B "$here/prepare_model.py" qemu-11.1.4
fi
python3 -m venv --without-pip --system-site-packages host
PYTHONPATH=$(echo "$PWD"/pkgs/pip-*.whl) ./host/bin/python -m pip install --no-index --no-deps --disable-pip-version-check pkgs/*.whl
for pkg in hostdeps/*.deb clang-libc.deb; do
    dpkg-deb -x "$pkg" cross-tools
done
base=$PWD
sysroot=$base/sdkroot
arch=aarch64-linux-gnu
lib=$sysroot/usr/lib/$arch
mkdir -p "$lib"
for p in pkgs/*.deb; do dpkg-deb -x "$p" "$sysroot"; done
for p in libs/lib*.so.*; do
    leaf=$(basename "$p")
    cp -L "$p" "$lib/$leaf"
    ln -sfn "$leaf" "$lib/$(echo "$leaf" | sed 's/\.so\..*$/.so/')"
done
cat >env.sh <<'EOF'
base=$PWD
sdk=${SDK:-$HOME/100ask-rk3576_SDK}
bin=$(echo "$sdk"/prebuilts/gcc/linux-x86/aarch64/*/bin)
cross=$bin/aarch64-none-linux-gnu-
sysroot=$base/sdkroot
lib=$sysroot/usr/lib/aarch64-linux-gnu
export PATH=$base/host/bin:$bin:$PATH
export PKG_CONFIG_SYSROOT_DIR=$sysroot PKG_CONFIG_LIBDIR=$lib/pkgconfig:$sysroot/usr/share/pkgconfig
export PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_INDEX=1 PIP_FIND_LINKS=$base/pkgs
export PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
export XDG_CACHE_HOME=$base/cache
EOF
. ./env.sh
for d in glib-2.0 gmodule-2.0 pixman-1 zlib nettle; do pkg-config --modversion "$d"; done

pwd_root=$(realpath "$bin/..")
ld=$base/cross-tools/usr/lib/x86_64-linux-gnu
cp "$base/cross-tools/usr/lib/llvm-15/bin/clang" "$base/host-clang"
patchelf --set-interpreter "$ld/ld-linux-x86-64.so.2" --force-rpath --set-rpath "$ld" "$base/host-clang"
cat >cross-clang <<EOF
#!/bin/sh
exec "$base/host-clang" --driver-mode=gcc -resource-dir="$base/cross-tools/usr/lib/llvm-15/lib/clang/15.0.7" --target=aarch64-none-linux-gnu --gcc-toolchain="$pwd_root" --sysroot="$pwd_root/aarch64-none-linux-gnu/libc" -B"$bin" "\$@"
EOF
chmod 700 cross-clang
./cross-clang --version

export PKG_CONFIG=/usr/bin/pkg-config
src=$base/qemu-11.1.4
mkdir -p build-a1
cd build-a1
"$src"/configure --prefix="$base/out" --target-list=aarch64-softmmu \
    --cross-prefix="$cross" --cc="$base/cross-clang" --without-default-devices --python="$base/host/bin/python" \
    --host-cc=/usr/bin/gcc --ninja="$base/host/bin/ninja" \
    --extra-cflags="-I$sysroot/usr/include -O2" \
    --extra-ldflags="-L$lib -Wl,--allow-shlib-undefined" \
    --without-default-features --disable-werror --disable-docs --disable-download --disable-user \
    --disable-debug-info --disable-tools --disable-guest-agent --disable-strip \
    --enable-system --enable-tcg --enable-plugins --enable-pixman --enable-nettle --enable-fdt=system \
    > outer.log 2>&1 || { tail -28 outer.log; exit 1; }
tail -18 outer.log
ninja -j6 qemu-system-aarch64 > make-a1.log 2>&1 || { grep -E 'FAILED|error:|undefined reference' make-a1.log | head -16 | cut -c1-215; tail -3 make-a1.log | cut -c1-150; exit 1; }
"$cross"strip --strip-unneeded -o ../a1-qemu qemu-system-aarch64
sha256sum ../a1-qemu
"$cross"readelf -d ../a1-qemu | grep NEEDED
file ../a1-qemu
cd ..
if [ "$profile" = monterey ]; then
    mv a1-qemu monterey-qemu
    sha256sum monterey-qemu > monterey-qemu.sha
elif [ "$profile" = frame ]; then
    mv a1-qemu frame-qemu
    sha256sum frame-qemu | sed 's/  frame-qemu$/  volume\/frame-qemu/' > frame.sha
elif [ "$profile" = block ]; then
    sha256sum a1-qemu | sed 's/  a1-qemu$/  volume\/a1-qemu/' > build.sha
else
    sha256sum a1-qemu | sed 's/  a1-qemu$/  rtc\/a1-qemu/' > build.sha
fi
