"""Present only the 21G115 OS DMG from a private IPSW as a file on read-only HFS+."""
import argparse
from pathlib import Path
import stat
import os
import struct
import zipfile

from handoff import check
from monterey_media import catalog, checked_input
from readonly_nbd import expose

# TN1150: primary/alternate headers, one bitmap and two small B-trees.
BLOCK = 4096
BLOCKS = 12 * 1024**3 // BLOCK
BYTES = BLOCKS * BLOCK
MEMBER = '078-70950-018.dmg'
LENGTH = 12513842166
START = 672925797
DATA = 128 * BLOCK
STAMP = 3745094400
NAME = 'A1Install'
FILE = 'System.dmg'


def pack(fmt,*values):
    return struct.pack('>'+fmt,*values)


def fork(first,length,clump=0):
    count = (length+BLOCK-1)//BLOCK
    return pack('QIIII',length,clump,count,first,count)+bytes(56)


def node(kind,height,records):
    buf = bytearray(pack('IIbBHH',0,0,kind,height,len(records),0))
    offsets = []
    for record in records:
        offsets.append(len(buf))
        buf += record
    offsets.append(len(buf))
    trailer = b''.join(pack('H',n) for n in reversed(offsets))
    check(len(buf)+len(trailer)<=BLOCK and not any(x%2 for x in offsets),'B-tree record layout')
    return bytes(buf).ljust(BLOCK-len(trailer),b'\0')+trailer


def tree(count,records):
    catalog_tree = bool(records)
    depth = int(catalog_tree)
    used = 1+depth
    header = pack('HIIIIHHIIHIBBI',depth,depth,len(records),depth,depth,BLOCK,
                  516 if catalog_tree else 10,count,count-used,0,count*BLOCK,0,
                  0xcf if catalog_tree else 0,6 if catalog_tree else 2)+bytes(64)
    bitmap = bytes([0xc0 if catalog_tree else 0x80])+bytes(BLOCK-257)
    root = node(1,0,[header,bytes(128),bitmap])
    if catalog_tree:
        root += node(-1,1,records)
    return root.ljust(count*BLOCK,b'\0')


def text_field(value):
    return pack('H',len(value))+value.encode('utf-16-be')


def key(parent,name):
    payload = pack('I',parent)+text_field(name)
    return pack('H',len(payload))+payload


def entry(folder):
    record = pack('HHII5I',1 if folder else 2,0 if folder else 2,int(folder),
                  2 if folder else 16,STAMP,STAMP,STAMP,STAMP,0)
    record += pack('IIBBHI',0,0,0,0,0o40555 if folder else 0o100444,0)+bytes(40)
    if not folder:
        record += fork(DATA//BLOCK,LENGTH)+bytes(80)
    return record


def layout():
    end = (DATA+LENGTH+BLOCK-1)//BLOCK
    check(end<BLOCKS-1,'file does not fit')
    bitmap = bytearray(BLOCKS//8)
    bitmap[:end//8] = b'\xff'*(end//8)
    if end%8:
        bitmap[end//8] = 256-(1<<(8-end%8))
    bitmap[-1] |= 1
    parts = [key(1,NAME)+entry(True),
             key(2,'')+pack('HHI',3,0,1)+text_field(NAME),
             key(2,FILE)+entry(False),
             key(16,'')+pack('HHI',4,0,2)+text_field(FILE)]
    head = pack('HHI4sI',0x482b,4,0x100,b'10.0',0)
    head += pack('14IQ',STAMP,STAMP,0,0,1,0,BLOCK,BLOCKS,BLOCKS-end-1,end,
                 BLOCK,BLOCK,17,1,1)+bytes(32)
    head += fork(1,len(bitmap),BLOCK)+fork(97,15*BLOCK,15*BLOCK)+fork(112,16*BLOCK,16*BLOCK)
    head += bytes(160)
    check(len(head)==512,'volume header')
    prefix = bytes(1024)+head+bytes(BLOCK-1536)+bitmap+tree(15,[])+tree(16,parts)
    check(len(prefix)==DATA,'HFS+ metadata')
    return prefix,head+bytes(512)


class Carrier:
    """Range view. Outside the one ZIP_STORED data fork, never read the IPSW."""
    def __init__(self,source):
        self.source = source
        self.prefix,self.tail = layout()
        self.pos = 0

    def seek(self,pos):
        check(0<=pos<=BYTES,'HFS+ seek')
        self.pos = pos

    def read(self,n):
        a,b = self.pos,self.pos+n
        check(0<=n<=1<<20 and b<=BYTES,'HFS+ read')
        result = bytearray(n)
        if a<DATA:
            result[:min(b,DATA)-a] = self.prefix[a:min(b,DATA)]
        lo,hi = max(a,DATA),min(b,DATA+LENGTH)
        if lo<hi:
            self.source.seek(START+lo-DATA)
            payload = self.source.read(hi-lo)
            check(len(payload)==hi-lo,'short member read')
            result[lo-a:hi-a] = payload
        split = BYTES-len(self.tail)
        if b>split:
            result[max(a,split)-a:] = self.tail[max(0,a-split):b-split]
        self.pos = b
        return bytes(result)


def prepare(fp):
    check(stat.S_ISREG(os.fstat(fp.fileno()).st_mode),'regular IPSW required')
    checked_input(fp)
    with zipfile.ZipFile(fp) as archive:
        item = archive.getinfo(MEMBER)
        catalog(fp,item)
        fp.seek(item.header_offset+26)
        name,extra = struct.unpack('<HH',fp.read(4))
        check(item.header_offset+30+name+extra==START and item.file_size==LENGTH,'member bounds')
    return Carrier(fp)


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--adb',type=Path,required=True)
    p.add_argument('--port',type=int,default=5037)
    p.add_argument('--transport',type=int,required=True)
    p.add_argument('--stage',required=True)
    p.add_argument('--ipsw',type=Path,required=True)
    p.add_argument('--long-restore',action='store_true',
                   help='keep the source available during a long target-only fsck')
    args = p.parse_args()
    check(args.ipsw.is_file() and not args.ipsw.is_symlink(),'private IPSW required')
    with args.ipsw.open('rb') as src:
        expose(args,prepare(src),BYTES,idle_timeout=129900 if args.long_restore else 900)
