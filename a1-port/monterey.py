"""Prepare a private 21G115 VMA2 tree and boot arguments for QEMU virt on RK3576."""
from pathlib import Path
from hashlib import sha256
import struct
import argparse

import handoff as h
import virt_tree as virt

KERNEL='e884882d333d0f2dd7d5eed9dbfaf635c041cad51330cee516db6892b64b659b'
TREE='01c07ac12b45086e351fa1933ec554c3d5ca961e0ef5bfc3b452f4709acdac5e'
ENTRY=0x6359d488
CHOSEN=h.ROOT+'/chosen'
FREQ=62500000


def make(raw):
    h.check(sha256(raw).hexdigest()==TREE,'wrong 21G115 tree')
    tree=h.DeviceTree(raw)
    tree.resolve_placeholders()
    cpu=h.CPU
    gic,uart,rtc,pci=[h.BUS+'/'+n for n in ('gic','uart0','rtc','pcie')]
    h.check(tree.get(rtc,'compatible')==b'ARM,pl031\0' and
            b'ARM,gicv3' in tree.get(gic,'compatible') and
            tree.get(CHOSEN,'random-seed')==bytes(64),'original guest hardware')
    tree.children[h.BUS]=[uart,gic,rtc,pci]
    tree.children[h.ROOT+'/cpus']=[cpu]
    tree.set_u32(h.ROOT,'clock-frequency',FREQ)
    tree.set_u32(cpu,'reg',0)
    tree.set_u32(cpu,'cpu-id',0)
    tree.set(cpu,'state',b'running\0')
    for key in ('timebase-frequency','fixed-frequency','clock-frequency'):
        tree.put_u64(cpu,key,FREQ)
    tree.put_u64(CHOSEN,'dram-base',h.PA)
    tree.put_u64(CHOSEN,'dram-size',h.SIZE)
    tree.set(h.ROOT+'/memory','reg',struct.pack('<QQ',h.PA,h.SIZE))
    tree.set(h.BUS,'ranges',struct.pack('<QQQ',0,0x08000000,0x38000000))
    tree.set(gic,'reg',struct.pack('<4Q',0,0x10000,0xa0000,0xf60000))
    tree.set(uart,'reg',struct.pack('<QQ',0x1000000,0x1000))
    tree.set(uart,'compatible',b'arm,pl011\0')
    tree.set(rtc,'reg',struct.pack('<QQ',0x1010000,0x1000))
    tree.set(pci,'reg',struct.pack('<QQ',0x37000000,0x01000000))
    tree.set(pci,'ranges',struct.pack('<IQQQ',0x02000000,0x10000000,0x08000000,0x2eff0000))
    tree.set(pci,'bus-range',struct.pack('<II',0,15))
    tree.set_u32(pci,'interrupt-base',35)
    tree.set_u32(CHOSEN,'nvram-bank-size',virt.BANK)
    tree.set_u32(CHOSEN,'nvram-bank-count',1)
    tree.set_u32(CHOSEN,'nvram-current-bank',0)
    tree.set_u32(CHOSEN,'nvram-raw',0)
    tree.set(CHOSEN,'nvram-proxy-data',virt.fresh_bank())
    blob,index=tree.serialize_indexed()
    h.check(h.DeviceTree(blob).serialize()==blob and len(blob)<h.BA-h.DT,'ADT range')
    validate_tree(blob,index)
    return blob


def validate_tree(blob,index):
    h.check(len(blob)==165788 and index[CHOSEN+'/random-seed']==(3276,64)
            and blob[3276:3340]==bytes(64),'21G115 entropy slot')


RAM_BYTES=167546880
RAM_SHA='10e50ead175ee1a5ef68af02f696c00fa09a5cbffff43aabd92ec4fd8d28d426'


def boot(size,root):
    h.check(root in ('disk1s1','disk0','md0'),'unknown root')
    # XNU 8020: char CommandLine[608], then two aligned uint64_t fields.
    args=bytearray(virt.args_for_panel(size))
    struct.pack_into('<Q',args,0x478,0)
    struct.pack_into('<Q',args,0x2d8,h.SIZE)
    cmd=b'-v serial=3 rd='+root.encode('ascii')+b'\0'
    if root=='md0':
        end=(h.FIRST_FREE+RAM_BYTES+0x3fff)&~0x3fff
        h.check(end<h.PA+h.SIZE,'ramdisk out of range')
        struct.pack_into('<Q',args,32,end)
    args[108:108+len(cmd)]=cmd
    return bytes(args)


def peripheral(raw,base):
    source=h.DeviceTree(raw)
    tree=h.DeviceTree(base)
    node=h.BUS+'/aes'
    h.check(not source.children[node] and source.get(node,'compatible')==b'aes,s8000\0'
            and source.get(node,'interrupt-parent')==tree.get(h.BUS+'/gic','AAPL,phandle')
            and not any(v.placeholder for v in source.nodes[node].values()),'VMApple device')
    tree.children[h.BUS].append(node)
    tree.children[node]=[]
    tree.nodes[node]=source.nodes[node].copy()
    tree.set(node,'reg',struct.pack('<4Q',0x2100000,0x4000,0x2110000,0x4000))
    tree.set(node,'interrupts',struct.pack('<2I',43,1))
    blob,index=tree.serialize_indexed()
    back=h.DeviceTree(blob)
    back.children[h.BUS].remove(node)
    h.check(back.serialize()==base and len(blob)==166196 and
            index[CHOSEN+'/random-seed']==(3276,64),'VMApple layout')
    return blob


def large_memory(raw, args):
    # Guest visible DRAM starts at h.PA, above virt RAM base and framebuffer.
    size=2 << 30
    h.check(h.PA+size <= 0x40000000+2816*(1<<20), 'large RAM span')
    dt=h.DeviceTree(raw)
    h.check(dt.get(CHOSEN,'dram-size')==struct.pack('<Q',h.SIZE)
            and dt.get(h.ROOT+'/memory','reg')==struct.pack('<QQ',h.PA,h.SIZE),
            'original memory tree')
    dt.put_u64(CHOSEN,'dram-size',size)
    dt.set(h.ROOT+'/memory','reg',struct.pack('<QQ',h.PA,size))
    tree,index=dt.serialize_indexed()
    h.check(len(tree)==len(raw) and index[CHOSEN+'/random-seed']==(3276,64),'large ADT')
    bootargs=bytearray(args)
    for offset in (24,0x2d8):
        h.check(struct.unpack_from('<Q',args,offset)==(h.SIZE,), 'original boot memory')
        struct.pack_into('<Q',bootargs,offset,size)
    return tree,bytes(bootargs)


def prepare(inputs):
    kern=(inputs/'KernelCache.raw').read_bytes()
    h.check(sha256(kern).hexdigest()==KERNEL and h.inspect_kernel(kern)==ENTRY,'21G115 kernel')
    raw=(inputs/'DeviceTree.raw').read_bytes()
    tree=make(raw)
    img=inputs/'restore.img'
    h.check(img.stat().st_size==RAM_BYTES and sha256(img.read_bytes()).hexdigest()==RAM_SHA,
            '21G115 restore image')
    dt=h.DeviceTree(tree)
    maps=CHOSEN+'/memory-map'
    h.check(dt.get(maps,'MemoryMapReserved-0')==bytes(16),'RAMDisk slot')
    del dt.nodes[maps]['MemoryMapReserved-0']
    dt.set(maps,'RAMDisk',struct.pack('<QQ',h.FIRST_FREE,RAM_BYTES))
    ram,index=dt.serialize_indexed()
    validate_tree(ram,index)
    vma=peripheral(raw,tree)
    recovery=peripheral(raw,ram)
    return {'vm.adt':vma,'vm.args':boot(len(vma),'disk1s1'),
            'vm-ram.adt':recovery,'vm-ram.args':boot(len(recovery),'md0'),
            'boot.adt':tree,'boot.args':boot(len(tree),'disk1s1'),
            'usb.args':boot(len(tree),'disk0'),
            'ram.adt':ram,'ram.args':boot(len(ram),'md0')}


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('inputs',type=Path)
    p.add_argument('output',type=Path)
    opts=p.parse_args()
    images=prepare(opts.inputs)
    opts.output.mkdir(mode=0o700)
    for k,v in images.items():
        (opts.output/k).write_bytes(v)
