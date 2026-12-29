"""Expand the DRAM description on QEMU virt only. Do not use on native hardware."""
from hashlib import sha256
from pathlib import Path
import struct
import sys

from appledt import DeviceTree
import handoff as h
import volume

BASE=Path(__file__).resolve().parent
TREE='fc1e9171a6dfe1d7a3df879fd351a3e7a1aa54f26c9050e52aaf20f1b7241eae'
ARGS='acfdbd9d9e37e9cefcc4e5d1c999b0c0e0d7e07c838d78c8f507b67366290998'
DRAM=1<<32
MACHINE=4672<<20


def extend(raw,relocated=False):
    h.check(len(raw)==167212 and sha256(raw).hexdigest()==TREE,'expected fixed MSI ADT')
    args=bytearray(volume.args('disk1s1',len(raw)))
    h.check(sha256(args).hexdigest()==ARGS,'regular boot args')
    h.check(h.PA==0x62f04000 and h.PA+DRAM<=0x40000000+MACHINE,'virt placement')
    dt=DeviceTree(raw)
    chosen=h.ROOT+'/chosen'
    mem=h.ROOT+'/memory'
    h.check(dt.get(chosen,'dram-base')==struct.pack('<Q',h.PA) and
            dt.get(chosen,'dram-size')==struct.pack('<Q',h.SIZE) and
            dt.get(mem,'reg')==struct.pack('<QQ',h.PA,h.SIZE),'expected DRAM layout')
    if relocated:
        delta=3<<30
        base=h.PA+delta
        h.check(base>=1<<32 and base+h.SIZE==h.PA+DRAM,'relocated range')
        dt.put_u64(chosen,'dram-base',base)
        dt.set(mem,'reg',struct.pack('<QQ',base,h.SIZE))
        for off,v in [(0x10,h.PA),(0x20,h.FIRST_FREE)]:
            h.check(struct.unpack_from('<Q',args,off)==(v,),'base or top field')
            struct.pack_into('<Q',args,off,v+delta)
    else:
        dt.put_u64(chosen,'dram-size',DRAM)
        dt.set(mem,'reg',struct.pack('<QQ',h.PA,DRAM))
        for off in (0x18,0x478):
            h.check(struct.unpack_from('<Q',args,off)==(h.SIZE,),'size field')
            struct.pack_into('<Q',args,off,DRAM)
    updated=dt.serialize()
    h.check(len(updated)==len(raw) and DeviceTree(updated).serialize()==updated,'tree length')
    return updated,bytes(args)


if __name__=='__main__':
    source,dest=map(Path,sys.argv[1:])
    tree,args=extend(source.read_bytes())
    t2,a2=extend(source.read_bytes(),True)
    for name,data in [('high.adt',tree),('high.args',args),('upper.adt',t2),('upper.args',a2)]:
        with (dest/name).open('xb') as f:
            f.write(data)
        print(sha256(data).hexdigest()+'  '+name)
