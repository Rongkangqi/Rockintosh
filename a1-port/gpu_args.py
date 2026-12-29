"""A1 VMApple video boot arguments. The guest media and kernel remain unchanged."""
from hashlib import sha256
from pathlib import Path
import argparse
import struct

import handoff as h
import volume

BASE='acfdbd9d9e37e9cefcc4e5d1c999b0c0e0d7e07c838d78c8f507b67366290998'


def landscape(portrait):
    h.check(sha256(portrait).hexdigest()==BASE,'wrong VMApple profile')
    base,flag,pitch,w,height,depth=struct.unpack_from('<6Q',portrait,0x28)
    h.check((base,flag,pitch,w,height,depth)==(0x51000000,1,1920,480,800,32),'portrait format')
    h.check(base+1280*720*4<h.PA,'overlapping framebuffer')
    return portrait[:0x38]+struct.pack('<3Q',5120,1280,720)+portrait[0x50:]


def generate():
    return landscape(volume.args('disk1s1',167212))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('out',type=Path)
    a=p.parse_args()
    result=generate()
    with a.out.open('xb') as f: f.write(result)
    print(sha256(result).hexdigest(),a.out.name)
