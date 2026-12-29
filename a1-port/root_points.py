"""Prepare local symbol labels for the A1 VFS observation. Never publish the header."""
import argparse
from hashlib import sha256
from pathlib import Path
import struct

from handoff import check, inspect_kernel
from startup_map import DIGEST, commands

FIELDS={'_page_size':4,'_page_shift':4,'_rootdev':4,'_rootvp':8,'_rootvnode':8,'_kernproc':8}
CALLS=(
    'IOKitBSDInit','IOFindBSDRoot','IOBSDMountChange','devfs_make_node',
    'vfs_rootvnode','vfs_mount_at_path','vfs_statfs','vfs_getattr','vfs_init_io_attributes',
    'vfs_unbusy','vfs_setmntsystem','vfs_setmntsystemdata','vfs_setdevvp',
    'vnode_isvroot','vnode_lookup','vnode_lookupat','vnode_open','vnode_close',
    'vnode_ref','vnode_put','vnode_create','vnode_create_ext','vnode_getwithref',
    'proc_find','proc_selfpid','proc_isinitproc','proc_getexecutablevnode',
    'proc_getexecutableoffset','proc_name','proc_pid','kernel_thread_start',
    'ifnet_attach','ifnet_input','ifnet_input_extended','ifnet_output',
)


def select(kc,fields,calls):
    check(len(kc)==81674240 and sha256(kc).hexdigest()==DIGEST,'unknown kernel')
    inspect_kernel(kc)
    offset,=[struct.unpack_from('<Q',v,16)[0] for tag,v in commands(kc,0)
             if tag==0x80000035 and v[32:].split(b'\0')[0]==b'com.apple.kernel']
    cmds=list(commands(kc,offset))
    sections=[]
    for tag,v in cmds:
        if tag!=0x19: continue
        n=struct.unpack_from('<I',v,64)[0]
        check(len(v)==72+n*80,'segment size')
        sections.extend(struct.unpack_from('<16s16sQQ',v,72+i*80) for i in range(n))
    (sy,count,st,size),=[struct.unpack_from('<4I',v,8) for tag,v in cmds if tag==2]
    check(sy+16*count<=len(kc) and st+size<=len(kc),'symbol bounds')
    strings=kc[st:st+size]
    wanted=set(fields)|{'_'+n for n in calls}
    found={}
    for i,ty,sec,desc,va in struct.iter_unpack('<IBBHQ',kc[sy:sy+16*count]):
        if ty!=15: continue
        check(i<len(strings),'string index')
        name=strings[i:strings.index(0,i)].decode()
        if name not in wanted: continue
        check(name not in found and 0<sec<=len(sections),'symbol collision')
        sect,seg,base,span=sections[sec-1]
        expected=(b'__text',b'__TEXT_EXEC')
        if name in fields:
            expected=(b'__const',b'__DATA_CONST') if name=='_kernproc' else (b'__common',b'__DATA')
        length=fields.get(name,4)
        check((sect.rstrip(b'\0'),seg.rstrip(b'\0'))==expected and
              va%length==0 and base<=va<=base+span-length,'section mismatch')
        found[name]=va
    check(set(found)==wanted and len(set(found.values()))==len(wanted),'incomplete symbol set')
    return found


def generate(kc):
    found=select(kc,FIELDS,CALLS)
    out='static const uint64_t fields[]={\n'
    out+=''.join(f'    0x{found[n]:x}ULL,\n' for n in FIELDS)
    out+='};\nstatic struct point points[]={\n'
    for n in sorted(CALLS,key=lambda n:found['_'+n]):
        out+=f'    {{0x{found["_"+n]:x}ULL,"{n}",0,0,0}},\n'
    return (out+'};\n').encode()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kernel',type=Path)
    p.add_argument('header',type=Path)
    a=p.parse_args()
    raw=generate(a.kernel.read_bytes())
    a.header.write_bytes(raw)
    print(sha256(raw).hexdigest(),len(FIELDS),len(CALLS))
