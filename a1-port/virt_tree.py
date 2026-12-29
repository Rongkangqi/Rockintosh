"""A separate Apple device tree for the QEMU 7.2 virt machine on the A1."""
import argparse
from pathlib import Path
import struct
import handoff as h
import pager

FRAMEBUFFER = 0x51000000
WIDTH,HEIGHT = 480,800
BANK = 128 * 1024

def fresh_bank():
    # Empty IONVRAM V3 format. No variables or credentials are preconfigured.
    header=struct.pack('<III4BII',0x4e565633,BANK,1,0,0,1,0,BANK//2,BANK//2)
    return header.ljust(BANK,b'\xff')

def args_for_panel(size):
    args=bytearray(h.boot_args(size))
    h.check(0x40300000<=FRAMEBUFFER and FRAMEBUFFER+WIDTH*HEIGHT*4<h.PA,
            'framebuffer outside reserved space')
    struct.pack_into('<6Q',args,0x28,FRAMEBUFFER,1,WIDTH*4,WIDTH,HEIGHT,32)
    return bytes(args)

def make(raw):
    # Keep the guest's original PL011 and GICv3 device classes.
    dt=h.DeviceTree(h.make_tree(raw))
    original=h.DeviceTree(raw)
    gic=h.BUS+'/gic'
    uart=h.BUS+'/uart0'
    for p in (gic,uart):
        dt.set(p,'compatible',original.get(p,'compatible'))
    for k in ('reg-shift','reg-io-width'):
        dt.nodes[uart].pop(k)
    dt.set_u32(h.ROOT,'clock-frequency',62500000)
    for k in ('clock-frequency','timebase-frequency','fixed-frequency'):
        dt.put_u64(h.CPU,k,62500000)
    dt.set(h.BUS,'ranges',struct.pack('<3Q',0,0x8000000,0x2000000))
    dt.set(gic,'reg',struct.pack('<6Q',0,0x10000,0xa0000,0xf60000,0x80000,0x20000))
    dt.set(uart,'reg',struct.pack('<2Q',0x1000000,0x1000))
    chosen=h.ROOT+'/chosen'
    dt.set_u32(chosen,'nvram-bank-size',BANK)
    dt.set_u32(chosen,'nvram-bank-count',1)
    dt.set_u32(chosen,'nvram-current-bank',0)
    dt.set_u32(chosen,'nvram-raw',0)
    dt.set(chosen,'nvram-proxy-data',fresh_bank())
    out=dt.serialize()
    h.check(h.DeviceTree(out).serialize()==out,'virtual tree round trip')
    name=b'random-seed'.ljust(32,b'\0')+struct.pack('<I',256)
    h.check(len(out)==166428 and out.count(name)==1 and out.index(name)+36==5272
            and out[5272:5528]==bytes(256),'firmware entropy slot')
    return out

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('inputs',type=Path)
    p.add_argument('out',type=Path)
    args=p.parse_args()
    pager.Pages(args.inputs)
    tree=make((args.inputs/'DeviceTree.raw').read_bytes())
    args.out.mkdir(parents=True,exist_ok=False)
    (args.out/'virt.adt').write_bytes(tree)
    (args.out/'virt.args').write_bytes(args_for_panel(len(tree)))
    print('virt ADT',len(tree),'bytes')
