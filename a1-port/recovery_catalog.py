"""Read-only comparison of this test's private HFSX images. Not a general filesystem parser."""
from pathlib import Path
import argparse
from hashlib import sha256
import plistlib
import stat
import struct

from handoff import check
from a64_jobs import MEDIA
from monterey import RAM_BYTES, RAM_SHA

LAUNCH = '/Library/LaunchDaemons/'
JOBS = {
    'version':['/usr/bin/uname','-srm'],
    'devices':['/bin/ls','-l','/dev/console','/dev/md0','/dev/disk0','/dev/disk1']
}
SCRATCH = {'scratch':['/bin/sh','-c',
    'test -b /dev/md0 || exit 70; '
    'test -b /dev/disk0 || exit 71; '
    'test -c /dev/rdisk0 || exit 72; '
    'test ! -e /dev/disk1 || exit 73; '
    'test "$(/bin/dd if=/dev/rdisk0 bs=512 count=1)" = A1-Rockintosh-TEST-ONLY-20261230 || exit 74; '
    'echo A1SCRATCH-tag; '
    '/sbin/newfs_apfs -v A1Scratch /dev/rdisk0 || exit 75; '
    'echo A1SCRATCH-created; '
    '/sbin/fsck_apfs -n /dev/rdisk0 || exit 76; '
    'echo A1SCRATCH-checked']}
DIRECT = {'scratch':['/bin/bash',*SCRATCH['scratch'][1:]]}
PLANS = {'inventory':JOBS, 'scratch':SCRATCH, 'direct':DIRECT, **MEDIA}


class Catalog:
    def __init__(self, data):
        self.data = data
        check(len(data)==RAM_BYTES and data[1024:1028]==b'HX\0\x05','HFSX image')
        self.block = self.u32(1024+40)
        check(self.block==4096 and self.u32(1024+44)*self.block==len(data),'volume length')
        records = {}
        for k,v,end in self.leaves(272):
            kind = self.u16(v)
            if kind in (3,4):
                continue
            check(kind in (1,2) and end-v==(88 if kind==1 else 248),'catalog record')
            ident = self.u32(v+8)
            parent = self.u32(k+2)
            name = self.name(k+6,v)
            check(ident not in records and ident>=2 and name and '/' not in name,'catalog ID')
            records[ident] = (parent,name,v)
        check(2 in records and records[2][0]==1,'root record')
        self.files = {}
        for ident,(_,_,v) in records.items():
            names = []
            cur = ident
            while cur!=2:
                check(cur in records and len(names)<256,'broken parent chain')
                cur,name,_ = records[cur]
                names.append(name)
            path = ''.join('/'+s for s in reversed(names))
            check(path not in self.files,'duplicate path')
            self.files[path] = v
        self.attrs = {}
        for k,v,end in self.leaves(352):
            ident = self.u32(k+4)
            check(self.name(k+12,v)=='com.apple.decmpfs' and self.u32(k+8)==0 and
                  self.u32(v)==16 and ident in records and ident not in self.attrs,'compression metadata')
            length = self.u32(v+12)
            check(v+16+length<=end and length>=16 and data[v+16:v+20]==b'fpmc','attribute length')
            self.attrs[ident] = data[v+16:v+16+length]
        check(len(self.attrs)==1169,'attribute count')
        count = sum(self.u16(v)==2 for v in self.files.values())
        check(count==self.u32(1056) and len(records)-count-1==self.u32(1060),'volume counts')

    def u16(self,off):
        return struct.unpack_from('>H',self.data,off)[0]

    def u32(self,off):
        return struct.unpack_from('>I',self.data,off)[0]

    def name(self,off,end):
        check(off+2+2*self.u16(off)==end,'name length')
        return self.data[off+2:end].decode('utf-16-be')

    def leaves(self,slot):
        fork = 1024+slot
        blocks = self.u32(fork+12)
        start = self.u32(fork+16)*self.block
        check(blocks==self.u32(fork+20) and start+blocks*self.block<=len(self.data),'metadata extent')
        size = self.u16(start+32)
        nodes = self.u32(start+36)
        check(size in (4096,8192) and size*nodes==blocks*self.block,'node geometry')
        index = self.u32(start+24)
        seen = set()
        prev = total = 0
        while index:
            check(index<nodes and index not in seen,'leaf cycle')
            seen.add(index)
            node = start+index*size
            check(self.data[node+8:node+10]==b'\xff\x01' and self.u32(node+4)==prev,'leaf header')
            n = self.u16(node+10)
            check(0<n<size//4,'record count')
            offsets = [self.u16(node+size-2*(i+1)) for i in range(n+1)]
            check(offsets[0]>=14 and offsets[-1]<=size-2*(n+1),'leaf boundary')
            for lo,hi in zip(offsets,offsets[1:]):
                k = node+lo
                v = k+2+self.u16(k)
                check(lo+8<hi and v+2<=node+hi,'record offsets')
                yield k,v,node+hi
            total += n
            prev,index = index,self.u32(node)
        check(total==self.u32(start+20) and prev==self.u32(start+28),'leaf total')

    def fork(self,pos):
        size,_,blocks = struct.unpack_from('>QII',self.data,pos)
        check(size<=blocks*self.block,'fork size')
        parts = []
        for off in range(pos+16,pos+80,8):
            first,n = struct.unpack_from('>II',self.data,off)
            if n:
                check(first>0 and (first+n)*self.block<=len(self.data),'extent bounds')
                parts.append(self.data[first*self.block:(first+n)*self.block])
        result = b''.join(parts)
        check(len(result)==blocks*self.block,'extent overflow')
        return result[:size]


def check_job(p, label, jobs):
    key = label.split('.')[-1]
    check(key in jobs and label=='org.rockintosh.'+key, 'job label')
    expect = {'Label':label, 'ProgramArguments':jobs[key], 'RunAtLoad':True,
              'StandardOutPath':'/dev/console', 'StandardErrorPath':'/dev/console'}
    check(p==expect and p['RunAtLoad'] is True,'job contents')


def compare(original, edited, plan='inventory'):
    check(sha256(original).hexdigest()==RAM_SHA,'restore image digest')
    check(plan in PLANS, 'unknown plan')
    jobs = PLANS[plan]
    before,after = Catalog(original),Catalog(edited)
    check(before.attrs==after.attrs, 'compression or attribute changed')
    added = {'/Library','/Library/LaunchDaemons'} | {LAUNCH+'org.rockintosh.'+s+'.plist' for s in jobs}
    check(not added.intersection(before.files) and set(after.files)==set(before.files)|added, 'paths')
    files = 0
    for path,v in before.files.items():
        new = after.files[path]
        check(before.u16(v)==after.u16(new) and before.u32(v+8)==after.u32(new+8),'catalog identity')
        check(original[v+32:v+48]==edited[new+32:new+48], 'permissions')
        if before.u16(v)==2:
            files += 1
            for delta in (88,168):
                check(before.fork(v+delta)==after.fork(new+delta),'changed data or resource fork')
    for name in added:
        v = after.files[name]
        check(after.u32(v+32)==0,'owner')
        if not name.endswith('.plist'):
            check(after.u16(v)==1 and after.u16(v+42)==stat.S_IFDIR|0o755,'directory')
            continue
        label = name[len(LAUNCH):-6]
        check(after.u16(v)==2 and after.u16(v+42)==stat.S_IFREG|0o644 and not after.fork(v+168),'job')
        p = plistlib.loads(after.fork(v+88))
        check_job(p,label,jobs)
    check(files==1527,'file count')
    return sha256(edited).hexdigest()


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('original',type=Path)
    parser.add_argument('edited',type=Path)
    parser.add_argument('--plan',choices=PLANS,default='inventory')
    args = parser.parse_args()
    for path in (args.original,args.edited):
        check(path.is_file() and not path.is_symlink() and path.stat().st_size==RAM_BYTES,'image')
    print(compare(args.original.read_bytes(),args.edited.read_bytes(),args.plan))
