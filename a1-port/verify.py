"""Check DshanPi A1 console evidence, binaries and optional local ADT inputs."""
import argparse
from pathlib import Path
import re
import struct
import zlib
import handoff as h
import ram
import check_boot
import check_storage
import check_devices
import check_screen
import check_platform
import check_clock
import check_io
import check_hidpath
import check_volume
import check_network
import check_arp
import check_ecm
import check_monterey
import check_monterey_local
import check_m12_io
import check_recovery_tools
import monterey_volumes
import check_a64
import check_m12_mount
import check_install
import check_install_boot
import check_groups
import check_layout
import check_registry
import check_release
import check_canonical
import check_tree
import check_local
import check_wire
import check_loop
import check_root
import check_mali
import check_restart
import check_smp
import check_cores
import check_disk
import check_sched
import check_origin
import check_panel
import check_panel_rx
import check_pages
import check_sound
import check_wait
import check_combo
import check_menu
import check_highmem
import check_timing
import check_quad
import check_raster
import check_select
import check_hotplug
import check_walk
import check_cycle

def check(ok, msg):
    if not ok:
        raise ValueError(msg)

def verify_log(log):
    def runs(addr):
        return [s.split("\n=> go ",1)[0] for s in log.split(f"=> go {addr:x}\n")[1:]]
    probe=runs(0x50000000)
    checks=runs(0x50800000)
    check(len(probe)>=2 and len(checks)>=3, "missing iterations")
    snapshots=[ram.read_words(s,0x50000200,24) for s in probe]
    check(len(set(snapshots))==1,"probe register mismatch")
    el,midr,_,freq,mmfr,isar=struct.unpack_from('<6Q',snapshots[0])
    check((el,midr,freq)==(8,0x410fd034,24000000),"unexpected A1 boot core")
    check((mmfr>>20&15,isar>>20&15)==(0,0),"unexpected granule or LSE")
    for s in checks:
        check("[A1] EL1 remap + 6 LSE traps OK" in s and "terminated, rc = 0x0" in s,"exit")
        v=struct.unpack('<16Q',ram.read_words(s,0x50803000,32))
        check(v[:3]==(0x4131524b,4,0x5a000013),"guest did not complete")
        check(v[4]>>26==0x24 and v[4]&127==0x4f and v[5]==0x5080e008,"stage-2 abort")
        check(v[6:8]==(0xa103a102a101a100,0xb203b202b201b200),"stale translation")
        check(v[8:12]==(0,0,0,4) and v[12:15]==(0x51,0x52,6),"guest registers")
    print(f"EL2 probe snapshots match. EL1 remap and atomic test: {len(checks)} runs passed")

def verify_dynamic(log,profile):
    runs=log.split('=> go 50c00000\n')[1:]
    check(len(runs)>=3 and '=> go 50010000\n' in log,profile+' iterations')
    for run in runs:
        check('[A1] EL1 high VA reached' in run and '128 remaps OK' in run and
              'terminated, rc = 0x0\n' in run,profile+' completion')
        v=struct.unpack('<32Q',ram.read_words(run,0x50c18000,64))
        hvc,call,stage={'vm':(3,0x23,7),'irq':(4,0x24,10),'user':(75,0x25,11)}[profile]
        check(v[:3]==(0x4131564d,0x55,0x5a000000+call),'monitor exit')
        check(v[4:13]==(0x63018000,0x63018000,hvc,397,131,261,3,127,0),'MMU events')
        check(v[14:20]==(0xfffffe0007004094,0x2b1113511,128,1,0x27111b511,0),'guest state')
        check(v[21:24]==(0,stage,128) and v[28:30]==(0x96000007,0x32000000),'EL1 recovery')
        if profile=='vm': continue
        u=struct.unpack('<16Q',ram.read_words(run,0x50c18100,32))
        if profile=='irq':
            check('[EL1] UART0 via stage 2' in run and '16 timer IRQs -> GICV -> EL1 + restore OK' in run,'IRQ banner')
            check(u[:6]==(0x41314952,0,16,16,27,27),'GIC acknowledge')
            check(24000<=u[6]<24000*32 and 384000<=u[7]<384000*32,'timer interval')
            check(u[8:]==(25,25,27,5,0x1000001b,0xbfff,0xbfff,1),'UART or GIC restore')
        elif profile=='user':
            check('[EL0] Mach-O on RK3576' in run and '67 LSE traps OK' in run,'EL0 banner')
            check(u[:9]==(0x41315553,0,0x1000002a0,16880,2,67,3,0,0x56000080),'EL0 state')
            check(u[11:]==(0x9200000f,0x9200004f,0x8200000f,0x135,0x246),'EL0 protections and LSE')
    if profile=='irq':
        before,after=log.split('=> crc32 50c00000',1)
        for addr,n in [(0x2a701100,1),(0x2a701200,1),(0x2a701300,1),(0x2a702018,1),
                       (0x2a704000,3),(0x2a704030,2),(0x2a7040f0,1),(0x2a704100,4),(0x2a706000,3)]:
            check(ram.read_words(before,addr,n)==ram.read_words(after,addr,n),'changed GIC register')
    print(f"{profile}: {len(runs)} runs passed")

def verify_binaries(logs,folder):
    for name,addr,limit in [('probe',0x50000000,512),('shadow',0x50800000,12288),
                            ('cache',0x50010000,256),('vm',0x50c00000,65536),
                            ('irq',0x50c00000,65536),('user',0x50c00000,65536)]:
        if name=='user' and not (folder/'user.bin').exists():
            print('user.bin omitted from local build. Run make user for Mach-O binary check.')
            continue
        log=logs[{'probe':'board','shadow':'board','cache':'vm'}.get(name,name)]
        raw=(folder/(name+'.bin')).read_bytes()
        if name=='user':
            image=(folder/'user.macho').read_bytes()
            check(len(image)==16880 and image[:8]==bytes.fromhex('cffaedfe0c000001') and
                  raw.count(image)==1,'embedded ARM64 test Mach-O')
        check(0<len(raw)<=limit, "image size")
        crc=zlib.crc32(raw)
        check(f"crc32 for {addr:x} ... {addr+len(raw)-1:x} ==> {crc:08x}" in log, "CRC mismatch "+name)
        # Replay the serial command stream into a nonzero buffer to check every
        # byte, including vector padding, before it reaches a board.
        replica=bytearray([255])*((len(raw)+3)&~3)
        for chunk in ram.chunks(raw,addr):
            check(len(chunk)<=72,"serial line too long")
            for cmd in chunk.split(';'):
                check(re.fullmatch(r'mw\.l [0-9a-f]{8} [0-9a-f]+( [0-9a-f]+)?',cmd),"unexpected command")
                args=[int(s,16) for s in cmd.split()[1:]]
                off=args[0]-addr
                data=struct.pack('<I',args[1])*(args[2] if len(args)>2 else 1)
                check(0<=off and off+len(data)<=len(replica),"memory out of bounds")
                replica[off:off+len(data)]=data
        check(replica[:len(raw)]==raw,"serial image mismatch")
        print(name,len(raw),f"CRC32={crc:08x} matches hardware")

def verify_layout(folder):
    raw=(folder/'DeviceTree.raw').read_bytes()
    kc=(folder/'KernelCache.raw').read_bytes()
    check(h.inspect_kernel(kc)==0x65ed0480,"unexpected entry")
    blob=h.make_tree(raw)
    dt=h.DeviceTree(blob)
    check(dt.children[h.ROOT+'/cpus']==[h.CPU],"CPU count")
    check(dt.children[h.BUS]==[h.BUS+'/gic',h.BUS+'/uart0'],"unexpected peripheral")
    _,io,span=struct.unpack('<3Q',dt.get(h.BUS,'ranges'))
    for node,addresses in [('uart0',[0x2ad40000]),('gic',[0x2a701000,0x2a702000])]:
        parts=list(struct.iter_unpack('<QQ',dt.get(h.BUS+'/'+node,'reg')))
        check([io+off for off,size in parts]==addresses,"bad bus translation")
        check(all(off+size<=span for off,size in parts),"device beyond bus")
    b=h.boot_args(len(blob))
    check(struct.unpack_from('<QI',b,0x60)==(h.DT-h.PA+h.VA,len(blob)),"ADT pointer")
    for fn,bad in [(h.boot_args,0),(h.boot_args,h.BA-h.DT+1),(h.inspect_kernel,kc[:4096])]:
        try: fn(bad)
        except ValueError: continue
        raise ValueError("accepted invalid input")
    print(f"ADT {len(blob)} B, single CPU, GICv2, UART0, PC, boot_args and negative cases OK")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument('--build',type=Path)
    p.add_argument('--inputs',type=Path)
    p.add_argument('--monterey-inputs',type=Path)
    p.add_argument('--log',type=Path,default=Path(__file__).with_name('board.log'))
    args=p.parse_args()
    log=args.log.read_text(encoding='utf8')
    verify_log(log)
    logs={'board':log}
    for name in ['vm','irq','user']:
        logs[name]=args.log.with_name(name+'.log').read_text(encoding='utf8')
        verify_dynamic(logs[name],name)
    if args.build: verify_binaries(logs,args.build)
    if args.inputs: verify_layout(args.inputs)
    check_boot.check_native(args.log.with_name('xnu.log').read_text(encoding='utf8'),args.build,args.inputs)
    check_boot.check_virt(args.log.with_name('virt.log').read_text(encoding='utf8'),args.build,args.inputs)
    check_storage.verify(args.build,args.inputs)
    check_devices.verify(args.inputs)
    check_screen.verify(args.build)
    check_platform.verify(args.build)
    check_clock.verify(args.build,args.inputs)
    check_io.verify()
    check_hidpath.verify(args.build,args.inputs)
    check_volume.verify(args.build,args.inputs)
    check_network.verify(args.build,args.inputs)
    check_local.verify(args.build,args.inputs)
    check_wire.verify(args.build)
    check_loop.verify(args.build)
    check_root.verify(args.inputs)
    check_mali.verify(args.build)
    check_restart.verify()
    check_smp.verify(args.build,args.inputs)
    check_cores.verify(args.build,args.inputs)
    check_disk.verify(args.build)
    check_sched.verify(args.build,args.inputs)
    check_origin.verify(args.build,args.inputs)
    check_panel.verify(args.build)
    check_panel_rx.verify()
    check_pages.verify(args.build)
    check_sound.verify(args.build)
    check_wait.verify(args.build,args.inputs)
    check_combo.verify()
    check_menu.verify(args.build)
    check_highmem.verify(args.build,args.inputs)
    check_timing.verify()
    check_quad.verify(args.build,args.inputs)
    check_raster.verify(args.build)
    check_select.verify(args.build,args.inputs)
    check_hotplug.verify()
    check_walk.verify(args.build)
    check_cycle.verify(args.build)
    check_arp.verify(args.build,args.inputs)
    check_ecm.verify()
    check_monterey.verify(args.build,args.monterey_inputs)
    check_monterey_local.verify(args.build)
    check_m12_io.verify(args.monterey_inputs)
    check_recovery_tools.verify(args.build,args.monterey_inputs)
    monterey_volumes.verify()
    check_a64.verify(args.build)
    check_m12_mount.verify()
    check_install.verify()
    check_install_boot.verify()
    check_groups.verify()
    check_layout.verify()
    check_registry.verify()
    check_release.verify()
    check_canonical.verify()
    check_tree.verify()
