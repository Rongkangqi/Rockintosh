"""Verify early-entry observations. A recorded stop is not a successful OS boot."""
import hashlib
from pathlib import Path
import re
import struct
import zlib
import handoff as h
import ram
import pager
import virt_tree

def require(test,reason):
    if not test:
        raise ValueError(reason)

def check_native(s,folder=None,inputs=None):
    trials=s.split('=> go 50c00000\n')[1:]
    require(len(trials)==3,'native trial count')
    expected=[h.BA,*range(h.DT,h.DT+9*4096,4096),0x65ed0000,0x65ed4000,
              0x66864000,*range(0x638a8000,0x638b8000,4096),0x63008000,0x65ed5000]
    for trial in trials:
        requested=[int(p,16) for p in re.findall(r'^@A1P ([0-9a-f]{16})$',trial,re.M)]
        require(requested==expected,'page requests')
        require('terminated, rc = 0x77\n' in trial and
                'STOP 0000000000000077 pc 0000000065ed4354 esr 000000005a000000' in trial,
                'unexpected exit')
        v=struct.unpack('<64Q',ram.read_words(trial,0x50c18100,128))
        require(v[:10]==(0x41314254,3,31,3,18,6,28,1,0x65ed4354,0x5a000000),'EL2 event counts')
        require(v[15]==0xfffffe0009ec8000 and not v[19]&1 and v[26:28]==(pager.ENTRY,h.BA),'native state')
        require(v[30:33]==(0xbfff,0xbfff,0xc1000000),'GIC and service')
        require('62300800 val 00000000638a8000' in trial and
                '62320800 val 00000000638ac000' in trial,'guest TTBR writes')
        require(ram.read_words(trial,0x2a701100,1)==struct.pack('<I',0xbfff),'GIC enable state')
        require(ram.read_words(trial,0x2a702018,1)==struct.pack('<I',1023),'GIC idle')
    for addr,value in [(0x638a8000,0x638b0003),(0x638aff00,0x638b4003)]:
        require(ram.read_words(s,addr,2)==struct.pack('<Q',value),'unlinked guest L2')
    first=ram.read_words(s,0x638b0188,8)
    second=ram.read_words(s,0x638b4018,8)
    require(first==second==struct.pack('<4Q',*(0x40000062000601+i*0x2000000 for i in range(4))),
            'guest L2 block aliases')
    for i in range(8):
        midr='410fd034' if i<4 else '411fd080'
        require(f'A1-CPU-{i}\n 00000000{midr} 0000000000011120\n 0000000000000000 0000000000000000' in s,
                'Linux ID register view')
    if folder:
        b=(folder/'boot.bin').read_bytes()
        require(0<len(b)<=65536 and s.count(f'crc32 for 50c00000 ... {0x50c00000+len(b)-1:x} ==> {zlib.crc32(b):08x}')==3,
                'monitor image')
        require(hashlib.sha256((folder/'cpuid.elf').read_bytes()).hexdigest()==
                '785499be9cca1d98a1a93cedb05cc2d8f44b6b461484b29c317372f1580449f0','CPU probe')
    if inputs:
        pages=pager.Pages(inputs)
        for addr in expected:
            wire=pages.wire(addr)
            require(len(wire)==8200 and bytes.fromhex(wire[:-8])==pages.page(addr) and
                    int(wire[-8:],16)==zlib.crc32(pages.page(addr)),'host frame')
        for addr in [0x65ed0000,0x65ed4000,0x65ed5000,h.BA,h.DT]:
            b=pages.page(addr) if addr!=h.DT else h.make_tree((inputs/'DeviceTree.raw').read_bytes())
            require(f'crc32 for {addr:x} ... {addr+len(b)-1:x} ==> {zlib.crc32(b):08x}' in s,'readback')
        for addr in [0,h.KC-4096,h.KC+1,pager.END,0x50c00000]:
            try: pages.wire(addr)
            except ValueError: continue
            raise ValueError('accepted invalid address')
    print('A1 native: 3/3 reproduced XNU early stop at first HVC, before MMU enable')

def check_virt(s,folder=None,inputs=None):
    s,split,live=s.partition('# Run 3, live DSI')
    require(split,'missing live panel trial')
    prefix='[VIRT] EL2 ISAR0 ISAR1 MMFR0 Hz '
    runs=s.split(prefix)[1:]
    require(len(runs)>=2,'virtual trials')
    for run in runs:
        require('panic(cpu' not in run and '[VIRT] stop' not in run and '[VIRT] unsupported' not in run,
                'guest fault in excerpt')
        require(run.startswith('1221111110212120 0011111101211012 0000032310201126 0000000003b9aca0'),
                'virtual CPU model')
        markers=['[VIRT] EL1 entry 65ed0480','[VIRT] initial PAuth context ready',
                 '[VIRT] initial context IDs PC SCTLR fffffe000a09a648 12001000fc14793d',
                 'Darwin Kernel Version 27.2.0:', 'RELEASE_ARM64_VMAPPLE','pmap_startup()',
                 'vm_page_bootstrap:','VM bootstrap done:', 'mig_table_max_displ','iBoot version:']
        last=-1
        for marker in markers:
            idx=run.find(marker)
            require(idx>last,'missing or out of order: '+marker)
            last=idx
        for marker in ('vm: creating swapout thread','ApplePSCI - PSCI version 1.1','ApplePSCI - started',
                       'MAC Framework successfully initialized','CoreAnalyticsHub start completed'):
            require(marker in run,'missing subsystem: '+marker)
    require('Rockchip RK3576 DshanPi A1 Board' in s and 'QEMU emulator version 7.2.22' in s,
            'host or emulator not recorded')
    if folder:
        image=(folder/'virt.bin').read_bytes()
        require(hashlib.sha256(image).hexdigest()+'  guest/virt.bin' in s,'EL2 virt firmware')
    if inputs:
        tree=virt_tree.make((inputs/'DeviceTree.raw').read_bytes())
        args=virt_tree.args_for_panel(len(tree))
        for name,data in [('virt.adt',tree),('virt.args',args)]:
            require(hashlib.sha256(data).hexdigest()+'  guest/'+name in s,'virtual input '+name)
        require(pager.KERNEL+'  guest/KernelCache.raw' in s,'kernel hash')
    print(f'A1 Linux/QEMU: {len(runs)} logged Darwin VM bootstrap milestones, no desktop assertion')
    require('Connector:DSI-1' in live and '480x800p60' in live and 'VM bootstrap done' in live and
            'CoreAnalyticsHub start completed' in live, 'panel output or kernel messages')
    require('presented 480x800 refresh_ns=16697278 flags=7 output_match=1' in live and
            'presented=505 discarded=0 matched=505' in live, 'compositor feedback')
    require('submit CRC32=f21f21a6' in live and 'submit CRC32=47f006ad' in live and
            '87cc17a8ad0d9f47311cccc76246b37c09cbd742c347f369e6600634abf2c0c0  live1.fb' in live,
            'scanout evidence')
    if folder and (folder/'panel.elf').exists():
        require(hashlib.sha256((folder/'panel.elf').read_bytes()).hexdigest()+'  panel.elf' in live,
                'panel client')
    frame=Path(__file__).with_name('XNU-480x800.png').read_bytes()
    require(hashlib.sha256(frame).hexdigest()=='6513621732e90b60cfc77505d9a904eec5dc5280e11f91f9e29bdacc8bf3ed99' and
            struct.unpack_from('>II',frame,16)==(480,800),'framebuffer screenshot')
    print('A1 live DSI: 505 Weston presentation events, scanout record and screenshot verified')
