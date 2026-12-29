"""Generate local labels for a read-only boot profile. Never publish the header."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import struct

import handoff as h

PUBLIC = {
    '_IOKitBSDInit':'bsd_init',
    '_IOFindBSDRoot':'root_search',
    '_IOBSDMountChange':'mount_change',
    '_devfs_make_node':'make_node',
    '_vfs_rootvnode':'root_node',
    '_vnode_lookup':'lookup',
    '_vnode_open':'open',
    '_vnode_close':'close',
    '_vfs_mount_at_path':'mount_path',
    '__ZN9IOService14waitForServiceEP12OSDictionaryP13mach_timespec':'wait_service',
    '__ZN9IOService22waitForMatchingServiceEP12OSDictionaryy':'wait_match',
    '__ZN9IOService9waitQuietEP13mach_timespec':'quiet_time',
    '__ZN9IOService9waitQuietEy':'quiet',
    '__ZN9IOService13waitMatchIdleEj':'idle',
    '__ZN9IOService15serviceMatchingEPKcP12OSDictionary':'service',
    '__ZN9IOService15serviceMatchingEPKc11OSSharedPtrI12OSDictionaryE':'service_ptr',
    '__ZN9IOService16resourceMatchingEPKcP12OSDictionary':'resource',
    '__ZN9IOService16resourceMatchingEPKc11OSSharedPtrI12OSDictionaryE':'resource_ptr',
    '__ZN9IOService15publishResourceEPKcP8OSObject':'publish',
}
LABELLED = {'service','service_ptr','resource','resource_ptr','publish','lookup','open'}
DIGEST = 'b9dd1cdf46a499b43fbd2a304ee0da2a2311bfbde5f7bc7bd1cf1e3b9c4b8142'


def commands(blob,base):
    count,size = struct.unpack_from('<II',blob,base+16)
    p=base+32
    end=p+size
    h.check(end<=len(blob),'header bounds')
    for _ in range(count):
        tag,n=struct.unpack_from('<II',blob,p)
        h.check(8<=n<=end-p,'load command bounds')
        yield tag,blob[p:p+n]
        p+=n
    h.check(p==end,'command count')


def generate(kc,monterey=False):
    if monterey:
        from monterey import KERNEL
        length,digest,code_section=60325888,KERNEL,14
    else:
        length,digest,code_section=81674240,DIGEST,18
    h.check(len(kc)==length and sha256(kc).hexdigest()==digest,'unknown kernel')
    h.inspect_kernel(kc)
    cmds=list(commands(kc,0))
    files=[struct.unpack_from('<Q',v,16)[0] for c,v in cmds
           if c==0x80000035 and v[32:].split(b'\0')[0]==b'com.apple.kernel']
    h.check(len(files)==1,'expected one kernel entry')
    tabs=[struct.unpack_from('<4I',v,8) for c,v in commands(kc,files[0]) if c==2]
    h.check(len(tabs)==1,'expected one symbol table')
    sy,n,st,length=tabs[0]
    h.check(sy+n*16<=len(kc) and st+length<=len(kc),'table bounds')
    strings=kc[st:st+length]
    points={}
    for index,kind,section,desc,va in struct.iter_unpack('<IBBHQ',kc[sy:sy+n*16]):
        if kind!=15 or section!=code_section: continue
        symbol=strings[index:strings.index(0,index)].decode()
        if symbol in PUBLIC:
            h.check(va%4==0 and va not in points,'unexpected entry')
            points[va]=PUBLIC[symbol]
    h.check(set(points.values())==set(PUBLIC.values()),'missing driver API')
    text={}
    for c,v in cmds:
        if c!=0x19: continue
        va,span,off,size=struct.unpack_from('<4Q',v,24)
        name=v[8:24].rstrip(b'\0')
        if name==b'__TEXT_EXEC':
            h.check(all(va<=a<va+size for a in points),'function outside code')
        if name!=b'__PRELINK_TEXT': continue
        # Match plain public class-like names and two exact bootstrap paths.
        # No live guest string or arbitrary pathname is read.
        regex=rb'(?<=\0)((?:IO|Apple)[A-Za-z0-9_]{2,52}|/sbin/launchd|/usr/lib/dyld)(?=\0)'
        for match in re.finditer(regex,kc[off:off+size]):
            text[va+match.start()]=match[0].decode()
    h.check(len(text)>100,'no service names')
    lines=['static const struct entry calls[] = {']
    for va,label in sorted(points.items()):
        lines.append(f'    {{0x{va:x}ULL,"{label}",{int(label in LABELLED)}}},')
    lines+=['};','static const struct entry literals[] = {']
    for va,label in sorted(text.items()):
        lines.append(f'    {{0x{va:x}ULL,"{label}",0}},')
    lines+=['};','']
    return '\n'.join(lines).encode('ascii')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kernel',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--monterey',action='store_true',help='use 21G115 in a separate build directory')
    a=p.parse_args()
    header=generate(a.kernel.read_bytes(),a.monterey)
    with a.output.open('xb') as fp:
        fp.write(header)
    print('Generated private profile for',len(PUBLIC),'driver entry points.')
