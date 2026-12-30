"""Read only the two hash-pinned 21G115 GPTs. Report counts and flags, never UUIDs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
from uuid import UUID

from handoff import check
from monterey_base import BASE_RAW, BASE_BYTES
from monterey_media import OS_SHA, OS_BYTES

SOURCES = {'os':(OS_BYTES,OS_SHA,409634,31678497), 'base':(BASE_BYTES,BASE_RAW,34,3694625)}
APFS = UUID('7c3457ef-0000-11aa-aa11-00306543ecac').bytes_le
BLOCK = 4096


def fields(b,off,fmt):
    return struct.unpack_from('<'+fmt,b,off)


def word(b,off):
    return fields(b,off,'Q')[0]


def volume_info(b):
    check(len(b)==BLOCK and b[32:36]==b'APSB' and fields(b,24,'II')==(13,0),'volume header')
    check(fields(b,36,'I')==(0,), 'file system index')
    return {'role':fields(b,964,'H')[0], 'group':any(b[1008:1024]), 'snapshots':word(b,216)}


def inspect(path, medium):
    length,expected,first,last = SOURCES[medium]
    check(path.is_file() and not path.is_symlink() and path.stat().st_size==length,'raw GPT length')
    with path.open('rb') as src:
        h = sha256()
        for chunk in iter(lambda:src.read(8<<20), b''):
            h.update(chunk)
        check(h.hexdigest()==expected,'unrecognized GPT')
        src.seek(512)
        header = src.read(512)
        check(header[:8]==b'EFI PART' and fields(header,72,'QII')==(2,128,128),'GPT table')
        table = src.read(128*128)
        check([fields(table,i+32,'QQ') for i in range(0,len(table),128) if table[i:i+16]==APFS]
              ==[(first,last)],'APFS partition')
        size = (last-first+1)*512

        def block(n):
            check(0<=n<size//BLOCK,'block outside partition')
            src.seek(first*512+n*BLOCK)
            data = src.read(BLOCK)
            check(len(data)==BLOCK,'short block')
            return data

        nx = block(0)
        check(nx[32:36]==b'NXSB' and fields(nx,36,'IQ')==(BLOCK,size//BLOCK),'geometry')
        n,_,base = fields(nx,104,'IIQ')
        head,count = fields(nx,136,'II')
        check(0<head<n<=128 and 0<count<=n and base+n<=size//BLOCK,'checkpoint range')
        current = block(base+(head+count-1)%n)
        check(nx[32:984]==current[32:984] and word(nx,16)==word(current,16),'checkpoint mismatch')
        slots = fields(nx,184,'100Q')
        check(slots[0] and not any(slots[1:]), 'expected one volume in slot zero')

        # These particular container object maps have just one fixed-size root leaf.
        om = block(word(nx,160))
        check(fields(om,24,'II')==(0x4000000b,0),'object map')
        tree = block(word(om,48))
        check(fields(tree,24,'IIHHI')==(0x40000002,11,7,0,1),'map leaf')
        check(fields(tree,BLOCK-40,'IIII')==(18,BLOCK,16,16),'map footer')
        check(fields(tree,40,'HH')==(0,448) and fields(tree,56,'HH')==(0,16),'map key/value offsets')
        key,xid = fields(tree,56+448,'QQ')
        flags,span,addr = fields(tree,BLOCK-40-16,'IIQ')
        check(key==slots[0] and xid<=word(nx,16) and (flags,span)==(0,BLOCK),'object mapping')
        volume = block(addr)
        check(fields(volume,8,'QQ')==(key,xid),'volume object')
        return dict(medium=medium,blocks=size//BLOCK,volumes=1,**volume_info(volume))


def validate(rows):
    check(rows==[dict(medium=name,blocks=n,volumes=1,role=1,group=False,snapshots=0)
                 for name,n in [('os',3908608),('base',461824)]],'21G115 volume layout')
    check(all(r['group'] is False for r in rows), 'group flag')


def verify():
    validate(json.loads(Path(__file__).with_name('monterey-volumes.log').read_text(encoding='ascii')))


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path,help='private directory with os.raw and base.raw')
    a = parser.parse_args()
    results = [inspect(a.directory/(key+'.raw'),key) for key in SOURCES]
    validate(results)
    print(json.dumps(results,separators=(',',':')))
