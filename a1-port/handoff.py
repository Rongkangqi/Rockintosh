"""Offline hardware handoff for the 26B131 VMA2 layout, not a bootable image.

Consume local, already unpacked ADT + Mach-O. No code rewriting or disk access
other than the two input files and the explicitly selected output directory.
"""
import argparse
from pathlib import Path
import struct
from appledt import DeviceTree

# Keep firmware, OP-TEE, U-Boot and the EL2 scratch arena outside the guest.
VA = 0xfffffe0006f04000
PA = 0x62f04000
SIZE = 0x40000000
KC = 0x63004000
DT = 0x68000000
BA = 0x68040000
FIRST_FREE = 0x68400000
IO = 0x20000000
UART = 0x2ad40000
GICD = 0x2a701000
GICC = 0x2a702000
HZ = 24_000_000
ROOT = "/device-tree"
BUS = ROOT + "/arm-io"
CPU = ROOT + "/cpus/cpu0"

def check(condition, reason):
    if not condition:
        raise ValueError(reason)

def inspect_kernel(kc):
    check(len(kc)>=32, "truncated kernel")
    magic, arch, _, kind, count, length, _, _ = struct.unpack_from("<8I",kc)
    check((magic,arch,kind)==(0xfeedfacf,0x0100000c,12),"expected ARM64 fileset")
    end=32+length
    check(32<end<=len(kc) and count<=length//8,"bad load commands")
    pos=32
    entry=None
    executable=None
    last=KC
    for _ in range(count):
        check(pos+8<=end,"missing load command")
        cmd,n=struct.unpack_from("<II",kc,pos)
        check(n>=8 and pos+n<=end,"invalid load command")
        if cmd==0x19:
            check(n>=72,"truncated segment")
            name,virt,sz,off,fs=struct.unpack_from("<16s4Q",kc,pos+8)
            check(off+fs<=len(kc) and sz>=fs,"segment bounds")
            if fs:
                check(virt-VA+PA==KC+off,"non-flat layout")
            if sz:
                check(virt>=VA+KC-PA,"segment underflow")
                last=max(last,virt-VA+PA+sz)
            if name.rstrip(b"\0")==b"__TEXT_EXEC":
                executable=(virt,virt+fs)
        elif cmd==5:
            check(n>=288 and struct.unpack_from("<II",kc,pos+8)==(6,68),"expected ARM_THREAD_STATE64")
            entry=struct.unpack_from("<Q",kc,pos+272)[0]
        pos+=n
    check(pos==end and entry is not None and executable,"missing PC or text")
    check(executable[0]<=entry<executable[1] and entry%4==0,"invalid entry")
    check((VA-PA)%0x2000000==0 and KC%0x4000==0,"bootstrap alignment")
    check(max(last,KC+len(kc))<=DT,"kernel overlaps ADT")
    return entry-VA+PA

def make_tree(raw):
    dt=DeviceTree(raw)
    check(dt.get(BUS+"/uart0","compatible")==b"arm,pl011\0","unexpected UART")
    check(b"ARM,gicv3" in dt.get(BUS+"/gic","compatible"),"unexpected interrupt controller")
    dt.resolve_placeholders()
    # Only expose address ranges we can account for. Other board drivers are
    # not present. Never publish the virtual platform's original MMIO as RK MMIO.
    dt.children[BUS]=[BUS+"/gic",BUS+"/uart0"]
    dt.children[ROOT+"/cpus"]=[CPU]
    dt.children[ROOT]=[p for p in dt.children[ROOT] if p!=ROOT+"/port-virtual-1"]
    dt.set_u32(ROOT,"clock-frequency",HZ)
    dt.set_u32(CPU,"reg",0)
    dt.set_u32(CPU,"cpu-id",0)
    dt.set(CPU,"state",b"running\0")
    for key in ("timebase-frequency","fixed-frequency"):
        dt.put_u64(CPU,key,HZ)
    dt.put_u64(CPU,"clock-frequency",816_000_000) # U-Boot lpll, not a DVFS promise
    dt.put_u64(ROOT+"/chosen","dram-base",PA)
    dt.put_u64(ROOT+"/chosen","dram-size",SIZE)
    dt.set(ROOT+"/memory","reg",struct.pack("<QQ",PA,SIZE))
    dt.set(BUS,"ranges",struct.pack("<3Q",0,IO,0x10000000))
    dt.set(BUS+"/gic","reg",struct.pack("<4Q",GICD-IO,0x1000,GICC-IO,0x2000))
    dt.set(BUS+"/gic","compatible",b"ARM,gicv2\0")
    # A matching serial implementation is required. Do not advertise PL011.
    dt.set(BUS+"/uart0","compatible",b"rockchip,rk3576-uart\0snps,dw-apb-uart\0")
    dt.set(BUS+"/uart0","reg",struct.pack("<QQ",UART-IO,0x100))
    dt.set_u32(BUS+"/uart0","reg-shift",2)
    dt.set_u32(BUS+"/uart0","reg-io-width",4)
    data=dt.serialize()
    check(DT+len(data)<=BA,"ADT overlaps boot_args")
    other=DeviceTree(data)
    check(other.serialize()==data,"ADT round trip")
    check(other.get(CPU,'interrupt-parent')==other.get(BUS+'/gic','AAPL,phandle'),"lost GIC reference")
    return data

def boot_args(dt_size):
    check(0<dt_size<=BA-DT and BA+4096<=FIRST_FREE<PA+SIZE<=0xfb7f9940,"layout")
    args=bytearray(4096)
    struct.pack_into("<HH4x4Q",args,0,2,2,VA,PA,SIZE,FIRST_FREE)
    struct.pack_into("<QI",args,0x60,VA+DT-PA,dt_size)
    cmd=b"-v serial=3\0"
    args[0x6c:0x6c+len(cmd)]=cmd
    struct.pack_into("<Q",args,0x478,SIZE)
    return bytes(args)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("adt",type=Path)
    p.add_argument("kernel",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    entry=inspect_kernel(a.kernel.read_bytes())
    blob=make_tree(a.adt.read_bytes())
    boot=boot_args(len(blob))
    a.out.mkdir(parents=True,exist_ok=False)
    (a.out/"a1.adt").write_bytes(blob)
    (a.out/"boot_args.bin").write_bytes(boot)
    print(f"Offline only. PC={entry:#x}, ADT={len(blob)} B at {DT:#x}, args={BA:#x}")
