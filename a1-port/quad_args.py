"""Build private one- and four-vCPU, four-GiB panel profiles from fixed MSI inputs."""
from hashlib import sha256
from pathlib import Path
import struct
import sys

from handoff import check
import highmem
import panel_args
import smp_tree
import volume


def args(wide=False,quad=True):
    data=bytearray(panel_args.profile(wide))
    for pos,fmt,old,new in [(0x18,'<Q',1<<30,4<<30),(0x478,'<Q',1<<30,4<<30),
                            (0x68,'<I',167212,smp_tree.SIZES[4] if quad else 167212)]:
        check(struct.unpack_from(fmt,data,pos)==(old,),'boot argument layout')
        struct.pack_into(fmt,data,pos,new)
    return bytes(data)


def generate(raw):
    base=volume.msi(raw)
    tree,_=highmem.extend(base['msi.adt'])
    tree=smp_tree.extend(tree,raw,4)
    return {'quad.adt':tree,'quad.args':args(),'quad-wide.args':args(True),
            'large.args':args(quad=False),'large-wide.args':args(True,False)}


if __name__=='__main__':
    tree,dest=map(Path,sys.argv[1:])
    files=generate(tree.read_bytes())
    dest.mkdir(exist_ok=False)
    for name,data in files.items():
        with (dest/name).open('xb') as f:
            f.write(data)
        print(sha256(data).hexdigest()+'  '+name)
