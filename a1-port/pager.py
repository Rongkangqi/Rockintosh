"""Local file-backed serial pager for the A1 RAM monitor, profile 26B131.

Only use with the board at a verified U-Boot prompt, the correct monitor in
RAM and cache synchronization already done. No filesystem writes on target.
"""
import argparse
import hashlib
import re
import time
import zlib
from pathlib import Path
import handoff as h

PAGE = 4096
ENTRY = 0x65ed0480
END = 0x67de8000
KERNEL = 'b9dd1cdf46a499b43fbd2a304ee0da2a2311bfbde5f7bc7bd1cf1e3b9c4b8142'
TREE = 'c37e061292b2f9c21f5f30c735f0fa5702dd3dd8cd1606b3189e4dce50946903'

class Pages:
    def __init__(self, inputs):
        self.kc = (inputs / 'KernelCache.raw').read_bytes()
        dt = (inputs / 'DeviceTree.raw').read_bytes()
        if hashlib.sha256(self.kc).hexdigest()!=KERNEL or hashlib.sha256(dt).hexdigest()!=TREE:
            raise ValueError('Input does not match the supported original VMA2 profile')
        if h.inspect_kernel(self.kc)!=ENTRY or h.KC+len(self.kc)!=END:
            raise ValueError('kernel layout')
        tree = h.make_tree(dt)
        if len(tree)!=35360: raise ValueError('ADT size')
        self.fixed = {h.BA:h.boot_args(len(tree))}
        for i in range(0,len(tree),PAGE):
            self.fixed[h.DT+i] = tree[i:i+PAGE].ljust(PAGE,b'\0')

    def page(self,pa):
        if pa in self.fixed: return self.fixed[pa]
        if pa%PAGE or not h.KC<=pa<END: raise ValueError('invalid page')
        return self.kc[pa-h.KC:pa-h.KC+PAGE]

    def wire(self,pa):
        data=self.page(pa)
        if len(data)!=PAGE: raise ValueError('truncated page')
        return data.hex().upper()+f'{zlib.crc32(data):08X}'

def serve(pages,read,send,record):
    # read() returns only new bytes as ASCII text, without CR. send() is exact.
    expect=list(pages.fixed)+[ENTRY&-PAGE]
    seen=set()
    end=time.monotonic()+105
    pending=''
    banner=False
    done=False
    send('go 50c00000\r')
    while time.monotonic()<end:
        chunk=read()
        if not chunk:
            time.sleep(.003)
            continue
        record(chunk)
        pending+=chunk
        while '\n' in pending:
            line,pending=pending.split('\n',1)
            if line=='[A1] EL2 RAM pager v1': banner=True
            if 'Application terminated, rc =' in line: done=True
            if not line.startswith('@A1P '): continue
            if not banner or done or not re.fullmatch(r'@A1P [0-9a-f]{16}',line):
                raise ValueError('unexpected request')
            pa=int(line[5:],16)
            if len(seen)>=512 or pa in seen or (len(seen)<len(expect) and pa!=expect[len(seen)]):
                raise ValueError('page request out of order or repeated')
            payload=pages.wire(pa)
            seen.add(pa)
            for i in range(0,len(payload),4096):
                send(payload[i:i+4096])
        if pending.strip()=='=>':
            if not done: raise ValueError('early return to U-Boot')
            return len(seen)
    raise TimeoutError('no U-Boot return within 105 s')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('inputs',type=Path)
    p.add_argument('--port',help='Direct serial port, only when not held by an MCP session')
    a=p.parse_args()
    pages=Pages(a.inputs)
    if a.port:
        import serial
        with serial.Serial(a.port,1500000,timeout=.02,write_timeout=1) as stream:
            def read():
                return stream.read(stream.in_waiting or 1).decode('ascii',errors='replace').replace('\r','')
            def send(s):
                if stream.write(s.encode('ascii'))!=len(s): raise IOError('short write')
            if stream.in_waiting: raise RuntimeError('serial traffic in progress')
            serve(pages,read,send,lambda t:print(t,end='',flush=True))
    else:
        print(f'Checked original kernel, {len(pages.kc)} B. Entry {ENTRY:#x}. No serial access.')
