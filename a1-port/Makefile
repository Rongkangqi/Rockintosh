SDK ?= $(HOME)/100ask-rk3576_SDK
CROSS_COMPILE ?= $(firstword $(wildcard $(SDK)/prebuilts/gcc/linux-x86/aarch64/*/bin/aarch64-none-linux-gnu-gcc))
CC_PREFIX := $(patsubst %gcc,%,$(CROSS_COMPILE))
CC := $(CC_PREFIX)gcc
OBJCOPY := $(CC_PREFIX)objcopy
OBJDUMP := $(CC_PREFIX)objdump
FLAGS := -nostdlib -static -ffreestanding -march=armv8-a -mgeneral-regs-only -fno-stack-protector -fno-pie -no-pie -Wl,--build-id=none

.PHONY: all
all: build/context-test.bin build/monterey-os.bin
all: build/monterey.bin build/monterey-vm.bin build/monterey-ctx.bin build/walk.bin build/pages.bin build/user-pages.bin build/sound-relay.elf build/sound.cpio build/wait-control.bin \
     build/probe.bin build/shadow.bin build/vm.bin build/cache.bin build/irq.bin build/boot.bin build/virt.bin build/pci.bin build/cpuid.elf build/transitions.bin build/rtc.bin build/model.bin build/msi.bin build/frame-peer.elf build/net-peer.elf \
     build/offline.elf build/wire-peer.elf build/arp-peer.elf build/arp-wire.elf build/hdmi-input.elf build/block-test.bin build/loop.cpio build/loop-peer.elf build/sched-control.bin build/origin-control.bin build/select.bin smp

build:
	mkdir -p $@

build/probe.elf: probe.S | build
	$(CC) $(FLAGS) -Wl,-Ttext=0 -o $@ $<

build/cache.elf: cache.S | build
	$(CC) $(FLAGS) -Wl,-Ttext=0 -o $@ $<

build/cpuid.elf: cpuid.S | build
	$(CC) $(FLAGS) -s -Wl,-z,noseparate-code -o $@ $<

build/virt.elf: virt.S a1vm.h | build
	$(CC) $(FLAGS) -Wl,-Ttext=0x40200000 -o $@ $<

build/block-test.elf: block-entry.S block-test.c | build
	$(CC) $(FLAGS) -O2 -Wall -Wextra -Werror -Wl,-Ttext=0x40200000 -o $@ $^

build/sched-control.elf: sched-control.S | build
	$(CC) $(FLAGS) -Wl,-Ttext=0x40200000 -o $@ $<

build/origin-control.elf: sched-control.S | build
	$(CC) $(FLAGS) -DA1_ORIGIN -Wl,-Ttext=0x40200000 -o $@ $<

build/wait-control.elf: sched-control.S | build
	$(CC) $(FLAGS) -DA1_ORIGIN -DA1_WAIT -Wl,-Ttext=0x40200000 -o $@ $<

build/wait.so: OBSERVE_ORIGIN=-DA1_ORIGIN -DA1_WAIT
build/wait.so: origin.h wait_trace.h
build/origin.so: OBSERVE_ORIGIN=-DA1_ORIGIN
build/origin.so: origin.h
build/sched.so build/origin.so build/wait.so: sched_watch.c build/qemu-plugin.h | build
	printf '%s\n' '335d4e472067e914add598b60d1f7cf0dc029cd48f62f66656d6a88c54d8d9f9  build/qemu-plugin.h' | sha256sum -c -
	$(CC) $(OBSERVE_ORIGIN) -O2 -Wall -Wextra -Werror -Wno-unused-parameter -Ibuild $$(pkg-config --cflags glib-2.0) -shared -fPIC -fvisibility=hidden -o $@ $<

build/transitions.elf: transitions.S | build
	$(CC) $(FLAGS) -Wl,-Ttext=0x40200000 -o $@ $<

build/pages.elf: pages-entry.S pages.c | build
	$(CC) $(FLAGS) -O2 -Wall -Wextra -Werror -Wl,-Ttext=0x40200000 -o $@ $^

build/user-pages.bin: runtime_layout.py runtime.log inventory.py recovery.py handoff.py | build
	python3 -B runtime_layout.py --plan $@

build/pci.elf: virt.S a1vm.h | build
	$(CC) $(FLAGS) -DVIRT_ADT_SIZE=166976 -Wl,-Ttext=0x40200000 -o $@ $<

build/rtc.elf: virt.S a1vm.h | build
	$(CC) $(FLAGS) -DVIRT_ADT_SIZE=167172 -Wl,-Ttext=0x40200000 -o $@ $<

build/monterey.elf: virt.S a1vm.h | build
	$(CC) $(FLAGS) -DVIRT_MONTEREY -DVIRT_ADT_SIZE=165788 -Wl,-Ttext=0x40200000 -o $@ $<

build/monterey-vm.elf: virt.S a1vm.h | build
	$(CC) $(FLAGS) -DVIRT_MONTEREY -DVIRT_ADT_SIZE=166196 -Wl,-Ttext=0x40200000 -o $@ $<

build/monterey-ctx.elf: virt.S a1vm.h | build
	$(CC) $(FLAGS) -DVIRT_MONTEREY -DVIRT_CONTEXT -DVIRT_ADT_SIZE=166196 -Wl,-Ttext=0x40200000 -o $@ $<

build/monterey-os.elf: virt.S a1vm.h | build
	$(CC) $(FLAGS) -DVIRT_MONTEREY -DVIRT_CONTEXT -DVIRT_ADT_SIZE=166440 -Wl,-Ttext=0x40200000 -o $@ $<

build/a64-test.elf: a64-test.S | build
	$(CC) $(FLAGS) -Wl,-Ttext=0x40200000 -o $@ $<

build/context-test.elf: virt.S a1vm.h context-test.S | build
	$(CC) $(FLAGS) -DVIRT_MONTEREY -DVIRT_CONTEXT -DVIRT_CONTEXT_TEST -Wl,-Ttext=0x40200000 -o $@ $<

build/msi.elf: virt.S a1vm.h | build
	$(CC) $(FLAGS) -DVIRT_ADT_SIZE=167212 -Wl,-Ttext=0x40200000 -o $@ $<

build/select.elf: virt.S a1vm.h | build
	$(CC) $(FLAGS) -DVIRT_ADT_SIZE=167420 -Wl,-Ttext=0x40200000 -o $@ $<

build/upper.elf: virt.S a1vm.h | build
	$(CC) $(FLAGS) -DVIRT_ADT_SIZE=167212 -DVIRT_UPPER -Wl,-Ttext=0x40200000 -o $@ $<

.PHONY: smp
smp: build/smp2.bin build/smp4.bin build/smp-test.bin build/smp-probe.bin build/smp-timers.bin

build/smp-timers.elf: smp-probe.S a1vm.h | build
	$(CC) $(FLAGS) -DA1_TIMER_PROBE -Wl,-Ttext=0x63004000 -o $@ $<

build/smp2.elf: virt.S a1vm.h smp-psci.h | build
	$(CC) $(FLAGS) -DA1_CPUS=2 -DVIRT_ADT_SIZE=167912 -Wl,-Ttext=0x40200000 -o $@ $<

build/smp4.elf: virt.S a1vm.h smp-psci.h | build
	$(CC) $(FLAGS) -DA1_CPUS=4 -DVIRT_ADT_SIZE=169312 -Wl,-Ttext=0x40200000 -o $@ $<

build/smp-test.elf: virt.S a1vm.h smp-psci.h | build
	$(CC) $(FLAGS) -DA1_CPUS=4 -DA1_SMP_TEST -Wl,-Ttext=0x40200000 -o $@ $<

build/smp-probe.elf: smp-probe.S a1vm.h | build
	$(CC) $(FLAGS) -Wl,-Ttext=0x63004000 -o $@ $<

build/frame-peer.elf: frame_peer.c | build
	$(CC) -O2 -Wall -Wextra -Werror -Wl,--build-id=none -s -o $@ $<

build/arp-wire.elf: wire_peer.c arp-frames.h loop-peer.h | build
	$(CC) -DA1_LOOP -DA1_XNU -O2 -Wall -Wextra -Werror -static -Wl,--build-id=none -s -o $@ $<

build/arp-peer.elf: arp_peer.c arp-frames.h | build
	$(CC) -O2 -Wall -Wextra -Werror -static -Wl,--build-id=none -s -o $@ $<

build/net-peer.elf: frame_peer.c | build
	$(CC) -DA1_RX_TRIAL -O2 -Wall -Wextra -Werror -Wl,--build-id=none -s -o $@ $<

build/wire-peer.elf: wire_peer.c | build
	$(CC) -O2 -Wall -Wextra -Werror -Wl,--build-id=none -s -o $@ $<

build/sound-relay.elf: sound-relay.c | build
	$(CC) -O2 -Wall -Wextra -Werror -Wl,--build-id=none -s -o $@ $<

build/sound.cpio: sound-init.c | build
	mkdir -p build/sound
	$(CC) -O2 -Wall -Wextra -Werror -static -Wl,--build-id=none -s -o build/sound/init $<
	cd build/sound && chmod 755 init && touch -d @0 init && printf 'init\n' | cpio --quiet -o -H newc --reproducible --owner=0:0 >../sound.cpio

build/writer/media-job.h build/reader/media-job.h: a64_jobs.py | build
	mkdir -p $(@D)
	python3 -B $< $(notdir $(@D)) >$@.tmp
	mv $@.tmp $@

build/writer.cpio build/reader.cpio: HFS_FLAGS=-DA1_MEDIA -I$(@:.cpio=)
build/scratch.cpio: HFS_FLAGS=-DA1_SCRATCH
build/direct.cpio: HFS_FLAGS=-DA1_SCRATCH -DA1_DIRECT
build/hfs.cpio build/scratch.cpio build/direct.cpio build/writer.cpio build/reader.cpio: hfs-init.c | build
	mkdir -p $(@:.cpio=)
	$(CC) $(HFS_FLAGS) -O2 -Wall -Wextra -Werror -static -Wl,--build-id=none -s -o $(@:.cpio=)/init $<
	cd $(@:.cpio=) && chmod 755 init && touch -d @0 init && printf 'init\n' | cpio --quiet -o -H newc --reproducible --owner=0:0 >../$(@F)

build/writer.cpio: build/writer/media-job.h
build/reader.cpio: build/reader/media-job.h

build/loop.cpio: loop-init.c | build
	$(CC) -O2 -Wall -Wextra -Werror -static -Wl,--build-id=none -s -o build/init $<
	cd build && chmod 755 init && touch -d @0 init && printf 'init\n' | cpio --quiet -o -H newc --reproducible --owner=0:0 >loop.cpio

build/loop-peer.elf: wire_peer.c loop-peer.h | build
	$(CC) -DA1_LOOP -O2 -Wall -Wextra -Werror -Wl,--build-id=none -s -o $@ $<

build/hdmi-input.elf: hdmi-input.c rx-common.h | build
	$(CC) -O2 -Wall -Wextra -Werror -Wl,--build-id=none -s -o $@ $<

build/model.elf: virt.S a1vm.h | build
	$(CC) $(FLAGS) -DVIRT_ADT_SIZE=167580 -Wl,-Ttext=0x40200000 -o $@ $<

# Local-only observer. Generated labels are specific to a private kernel image.
build/root.so: root_watch.c
build/core-watch.so: core_watch.c build/core_labels.h build/qemu-plugin.h | build
	printf '%s\n' '335d4e472067e914add598b60d1f7cf0dc029cd48f62f66656d6a88c54d8d9f9  build/qemu-plugin.h' 'fc6d25c3c7899d34fe059820c5e0defd7f4e25a3ac6105bb4890e60a71c206f9  build/core_labels.h' | sha256sum -c -
	$(CC) -O2 -Wall -Wextra -Werror -Wno-unused-parameter -Ibuild $$(pkg-config --cflags glib-2.0) -shared -fPIC -fvisibility=hidden -o $@ $<
build/vfs-flow.so: vfs_flow.c
build/root.so build/vfs-flow.so: build/root_labels.h build/qemu-plugin.h | build
	printf '%s\n' '335d4e472067e914add598b60d1f7cf0dc029cd48f62f66656d6a88c54d8d9f9  build/qemu-plugin.h' '76ee876718369d7c15ed89b4ebc008ff275f9962f0948612f38122011f922de5  build/root_labels.h' | sha256sum -c -
	$(CC) -O2 -Wall -Wextra -Werror -Wno-unused-parameter -Ibuild $$(pkg-config --cflags glib-2.0) -shared -fPIC -fvisibility=hidden -o $@ $(filter %.c,$^)

build/net.so: net_trace.c build/net_labels.h build/qemu-plugin.h | build
	printf '%s\n' '335d4e472067e914add598b60d1f7cf0dc029cd48f62f66656d6a88c54d8d9f9  build/qemu-plugin.h' 'b9e7fafd2d101153f8a5ba5d29b7f779e933abd2b91f2d56bbff8051ef7cb765  build/net_labels.h' | sha256sum -c -
	$(CC) -O2 -Wall -Wextra -Werror -Wno-unused-parameter -Ibuild $$(pkg-config --cflags glib-2.0) -shared -fPIC -fvisibility=hidden -o $@ net_trace.c

build/quad-hid.so: HID_FLAGS=-DA1_QUAD
build/hid.so build/quad-hid.so: hid_trace.c build/hid_labels.h build/qemu-plugin.h | build
	printf '%s\n' '335d4e472067e914add598b60d1f7cf0dc029cd48f62f66656d6a88c54d8d9f9  build/qemu-plugin.h' | sha256sum -c -
	$(CC) $(HID_FLAGS) -O2 -Wall -Wextra -Werror -Wno-unused-parameter -Ibuild $$(pkg-config --cflags glib-2.0) -shared -fPIC -fvisibility=hidden -o $@ hid_trace.c

build/paired.so: PROFILE_CFLAGS=-DA1_PAIR
build/paired.so: startup_pair.h
build/startup.so build/paired.so: startup_trace.c build/boot_labels.h build/qemu-plugin.h | build
	printf '%s\n' '335d4e472067e914add598b60d1f7cf0dc029cd48f62f66656d6a88c54d8d9f9  build/qemu-plugin.h' | sha256sum -c -
	$(CC) $(PROFILE_CFLAGS) -O2 -Wall -Wextra -Werror -Wno-unused-parameter -Ibuild $$(pkg-config --cflags glib-2.0) -shared -fPIC -fvisibility=hidden -o $@ startup_trace.c

WL_LIB ?= ./libwayland-client.so.0
WL_HEADERS ?= /usr/include
WL_PROTO ?= /usr/share/wayland-protocols/stable
OUTPUT_XML ?= /usr/share/wayland-protocols/unstable/xdg-output/xdg-output-unstable-v1.xml
build/focus.elf: VIEW_FLAGS=-DA1_FOCUS
build/focus.elf: focus.h
build/bootview.elf: VIEW_FLAGS=-DA1_BOOTVIEW
build/monterey-view.elf: VIEW_FLAGS=-DA1_BOOTVIEW -DA1_MONTEREY_VIEW
build/local.elf: VIEW_FLAGS=-DA1_FOCUS -DA1_LOCAL
build/local.elf: focus.h
MALI_LIB ?= $(SDK)/external/libmali/lib/aarch64-linux-gnu/libmali-bifrost-g52-g13p0-wayland-gbm.so
GL_HEADERS ?= /usr/include
RGA_DIR ?= $(SDK)/external/linux-rga
RGA_LIB ?= ./librga.so.2
RGA_FLAGS := -I$(RGA_DIR)/im2d_api -I$(RGA_DIR)/include -Ibuild/rga -Wall -Wextra -Werror -O2 -Wl,--allow-shlib-undefined
build/rga/linux/dma-heap.h: $(SDK)/kernel/include/uapi/linux/dma-heap.h | build
	mkdir -p build/rga/linux
	cp $< $@

build/raster-test.elf: raster-test.c raster-bars.h raster.h $(RGA_LIB) build/rga/linux/dma-heap.h
	$(CC) $(RGA_FLAGS) -o $@ $< $(RGA_LIB)

build/rx-view.elf: screen.c rx-view.h rx-common.h raster.h raster-bars.h $(RGA_LIB) $(WL_LIB) build/rga/linux/dma-heap.h build/screen/.generated
	$(CC) $(RGA_FLAGS) -DA1_RX -Ibuild/screen -Wno-unused-parameter -o $@ screen.c build/screen/xdg.c build/screen/present.c build/screen/output.c $(WL_LIB) $(RGA_LIB)

build/raster-panel.elf: screen.c raster.h raster-panel.h screen_io.h focus.h $(RGA_LIB) $(WL_LIB) build/rga/linux/dma-heap.h build/screen/.generated
	$(CC) $(RGA_FLAGS) -DA1_RGA -DA1_LOCAL -DA1_FOCUS -DA1_USB_WAIT -DA1_KEYS -DA1_QUAD -Ibuild/screen -Wno-unused-parameter -o $@ screen.c build/screen/xdg.c build/screen/present.c build/screen/output.c $(WL_LIB) $(RGA_LIB)

build/usb-panel.elf: PANEL_FLAGS=-DA1_USB_WAIT
build/key-panel.elf: PANEL_FLAGS=-DA1_USB_WAIT -DA1_KEYS
build/quad-panel.elf: PANEL_FLAGS=-DA1_USB_WAIT -DA1_KEYS -DA1_QUAD
build/select-panel.elf: PANEL_FLAGS=-DA1_USB_WAIT -DA1_KEYS -DA1_QUAD -DA1_SELECT
build/gpu.elf build/usb-panel.elf build/key-panel.elf build/quad-panel.elf build/select-panel.elf: screen.c screen_io.h focus.h mali.h $(MALI_LIB) $(WL_LIB) build/screen/.generated | build
	mkdir -p build/gles
	cp -R $(GL_HEADERS)/EGL $(GL_HEADERS)/GLES3 $(GL_HEADERS)/KHR build/gles/
	cp $(WL_HEADERS)/wayland-egl*.h build/gles/
	$(CC) -DA1_GPU -DA1_LOCAL -DA1_FOCUS $(PANEL_FLAGS) -Wall -Wextra -Werror -Wno-unused-parameter -O2 -Ibuild/screen -Ibuild/gles -Wl,--allow-shlib-undefined -o $@ screen.c build/screen/xdg.c build/screen/present.c build/screen/output.c $(WL_LIB) $(MALI_LIB)
CAIRO_LIB ?= ./libcairo.so.2
build/cycle.elf: MENU_EXTRA=-DA1_CYCLE
build/m12menu.elf: MENU_EXTRA=-DA1_CYCLE -DA1_MONTEREY_MENU
build/menu.elf build/cycle.elf build/m12menu.elf: screen.c menu.h menu_art.h $(WL_LIB) $(CAIRO_LIB) build/screen/.generated | build
	$(CC) -DA1_MENU $(MENU_EXTRA) -Wall -Wextra -Werror -Wno-unused-parameter -O2 -Ibuild/screen -I/usr/include/cairo -Wl,--allow-shlib-undefined -o $@ screen.c build/screen/xdg.c build/screen/present.c build/screen/output.c $(WL_LIB) $(CAIRO_LIB)

build/residency.elf: residency.c | build
	$(CC) -Wall -Wextra -Werror -O2 -o $@ $<
build/offline.elf: offline.c | build
	$(CC) -Wall -Wextra -Werror -O2 -o $@ $<
build/screen.elf build/focus.elf build/bootview.elf build/local.elf build/monterey-view.elf: screen.c screen_io.h $(WL_LIB) build/screen/.generated | build
	$(CC) $(VIEW_FLAGS) -Wall -Wextra -Werror -Wno-unused-parameter -O2 -Ibuild/screen -Wl,--allow-shlib-undefined -o $@ screen.c build/screen/xdg.c build/screen/present.c build/screen/output.c $(WL_LIB)

build/screen/.generated: $(WL_PROTO)/xdg-shell/xdg-shell.xml $(WL_PROTO)/presentation-time/presentation-time.xml $(OUTPUT_XML) | build
	mkdir -p build/screen
	cp $(WL_HEADERS)/wayland-*.h build/screen/
	wayland-scanner client-header $(WL_PROTO)/xdg-shell/xdg-shell.xml build/screen/xdg.h
	wayland-scanner private-code $(WL_PROTO)/xdg-shell/xdg-shell.xml build/screen/xdg.c
	wayland-scanner client-header $(WL_PROTO)/presentation-time/presentation-time.xml build/screen/present.h
	wayland-scanner private-code $(WL_PROTO)/presentation-time/presentation-time.xml build/screen/present.c
	wayland-scanner client-header $(OUTPUT_XML) build/screen/output.h
	wayland-scanner private-code $(OUTPUT_XML) build/screen/output.c
	touch $@

build/panel.elf: panel.c $(WL_LIB) | build
	mkdir -p build/wl
	cp $(WL_HEADERS)/wayland-*.h build/wl/
	wayland-scanner client-header $(WL_PROTO)/xdg-shell/xdg-shell.xml build/wl/xdg.h
	wayland-scanner private-code $(WL_PROTO)/xdg-shell/xdg-shell.xml build/wl/xdg.c
	wayland-scanner client-header $(WL_PROTO)/presentation-time/presentation-time.xml build/wl/present.h
	wayland-scanner private-code $(WL_PROTO)/presentation-time/presentation-time.xml build/wl/present.c
	$(CC) -Wall -Wextra -Werror -Wno-unused-parameter -O2 -Ibuild/wl -Wl,--allow-shlib-undefined -o $@ panel.c build/wl/xdg.c build/wl/present.c $(WL_LIB)

build/shadow.elf: entry.S shadow.c layout.h lse_common.h | build
	$(CC) $(FLAGS) -Os -std=gnu11 -Wall -Wextra -Werror -ffixed-x18 -fno-jump-tables -fno-unwind-tables -fno-asynchronous-unwind-tables -Wl,-Ttext=0x50800000 -o $@ entry.S shadow.c

build/irq.elf: VM_EXTRA=-DA1_IRQ irq.c
build/irq.elf: irq.c
LLVM_BIN ?= hostllvm/usr/lib/llvm-15/bin
.PHONY: user
user: build/user.bin
build/user.macho: user.s | build
	$(LLVM_BIN)/llvm-mc -triple=arm64-apple-macos13 -mattr=+lse -filetype=obj -o build/user.o $<
	$(LLVM_BIN)/ld64.lld -arch arm64 -platform_version macos 13.0 13.0 -e _start -o $@ build/user.o
build/user.elf: VM_EXTRA=-DA1_USER el0.c
build/user.elf: build/user.macho el0.c lse_common.h
build/vm.elf build/irq.elf build/user.elf: vm_entry.S vm_guest.S vm.c vm.ld a1vm.h a1mmu.c | build
	$(CC) $(FLAGS) -Os -Wall -Wextra -Werror -ffixed-x18 -fno-jump-tables -fno-unwind-tables -fno-asynchronous-unwind-tables -Wl,-Tvm.ld -o $@ vm_entry.S vm_guest.S vm.c a1mmu.c $(VM_EXTRA)

build/vm.bin build/irq.bin build/user.bin: LIMIT=65536
build/walk.elf: BOOT_EXTRA=-DA1_WALK walk.c
build/walk.elf: walk.c
build/boot.elf build/walk.elf: vm_entry.S boot.c a1mmu.c a1vm.h boot.ld | build
	$(CC) $(FLAGS) -DA1_BOOT -Os -Wall -Wextra -Werror -ffixed-x18 -fno-jump-tables -fno-unwind-tables -fno-asynchronous-unwind-tables -Wl,-Tboot.ld -o $@ vm_entry.S boot.c a1mmu.c $(BOOT_EXTRA)
build/boot.bin build/walk.bin: LIMIT=65536
build/pages.bin: LIMIT=65536
LIMIT=12288
build/%.bin: build/%.elf
	$(OBJCOPY) -O binary $< $@
	test "$$(wc -c < $@)" -le $(LIMIT)
	$(OBJDUMP) -d $< > $(@:.bin=.dis)
	sha256sum $@
