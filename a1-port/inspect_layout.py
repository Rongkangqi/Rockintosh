"""Offline only. Combine an hash-checked local copy of the trial delta with bounded board reads."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
from struct import unpack_from

from handoff import check
from inspect_target import BLOCK, CAPACITY, inspect_board

CLUSTER = 65536
ENTRY_COUNT = CLUSTER//8
COPIED = 1<<63
LAYOUT = (b'QFI\xfb',3,0,0,16,CAPACITY,0,48,3*CLUSTER,CLUSTER,1,0,0,0,0,0,4,112)
MARKER = b'A1-RK3576-DATA-21G115\n'


def digest(path):
    content = path.read_bytes()
    check(re.fullmatch(rb'[0-9a-f]{64}\n',content),'missing board digest')
    return content[:-1]


def from_folder(folder):
    path = folder/'layout.qcow2'
    check(path.is_file() and not path.is_symlink() and 196992<=path.stat().st_size<256<<20,'delta file')
    data = path.read_bytes()
    check(sha256(data).hexdigest().encode()==digest(folder/'layer-sha'),'delta mismatch')
    return Delta(data,digest(folder/'base-sha'))


class Delta:
    """Restricted v3 profile. Never follow a path embedded in a disk image.

    See https://www.qemu.org/docs/master/interop/qcow2.html#cluster-mapping
    A separate raw backing file is supplied by the caller just as in layout.sh.
    """
    def __init__(self,buf,base_hash):
        check(196992<=len(buf)<256<<20,'delta length')
        check(unpack_from('>4sIQIIQIIQQIIQQQQII',buf)==LAYOUT,'unsupported QCOW2 header')
        self.buf = buf
        self.base_hash = base_hash
        self.map = {}
        self.from_base = self.from_layer = self.from_zero = 0
        used = {0,CLUSTER,2*CLUSTER,3*CLUSTER}
        check(unpack_from('>Q',buf,CLUSTER)==(2*CLUSTER,),'unexpected refcount block')
        check(not any(buf[CLUSTER+8:2*CLUSTER]),'extra refcount blocks')

        def claim(address):
            check(address%CLUSTER==0 and address+CLUSTER<=len(buf),'invalid cluster')
            check(address not in used,'shared or overlapping cluster')
            used.add(address)

        for index,entry in enumerate(unpack_from('>48Q',buf,3*CLUSTER)):
            if not entry:
                continue
            l2 = entry & ~COPIED
            claim(l2)
            for sub,desc in enumerate(unpack_from('>8192Q',buf,l2)):
                if not desc:
                    continue
                address = desc & ~(COPIED|1)
                if address:
                    claim(address)
                else:
                    check(desc==1,'invalid zero entry')
                self.map[index*ENTRY_COUNT+sub] = 0 if desc&1 else address
        refs = unpack_from('>32768H',buf,2*CLUSTER)
        check(all(value==int(i*CLUSTER in used) for i,value in enumerate(refs)),'unexpected refcounts')

    def read(self,fetch,offset,count):
        check(0<=offset and count>0 and (offset+count)*BLOCK<=CAPACITY and count<=256,'range')
        result = []
        while count:
            sector,inner = divmod(offset*BLOCK,CLUSTER)
            length = min(count,(CLUSTER-inner)//BLOCK)
            address = self.map.get(sector)
            if address is None:
                piece = fetch(offset,length)
                self.from_base += length
            elif not address:
                piece = bytes(length*BLOCK)
                self.from_zero += length
            else:
                start = address+inner
                piece = self.buf[start:start+length*BLOCK]
                self.from_layer += length
            check(len(piece)==length*BLOCK,'truncated backing read')
            result.append(piece)
            offset += length
            count -= length
        return b''.join(result)


def extend(volume,item):
    names = ('A1Target','Macintosh HD','A1Data','Preboot','Recovery','VM')
    slot = item['slot']
    check(0<=slot<len(names) and volume.name==names[slot],'unexpected APFS name or slot')
    if slot==2:
        file = volume.get('.a1-data')
        check(file.size==len(MARKER),'marker length')
        item['marker'] = file.open().read()==MARKER


def inspect(args):
    layer = from_folder(args.writer)
    results = inspect_board(args,layer,extend)
    results['source_blocks'] = [layer.from_base,layer.from_layer,layer.from_zero]
    results['mapped_clusters'] = len(layer.map)
    results['delta_bytes'] = len(layer.buf)
    return results


if __name__=='__main__':
    p = ArgumentParser(description=__doc__)
    p.add_argument('--adb',type=Path,required=True)
    p.add_argument('--port',type=int,default=5037)
    p.add_argument('--transport',type=int,required=True)
    p.add_argument('--stage',required=True)
    p.add_argument('--trial',required=True,help='Original ASR trial on the board')
    p.add_argument('--writer',type=Path,required=True,help='Private local copy of layout-write')
    print(json.dumps(inspect(p.parse_args()),separators=(',',':')))
