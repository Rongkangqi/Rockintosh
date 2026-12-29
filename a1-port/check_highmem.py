"""Check guest page counts, mincore observations and VirtIO queue placement."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

import check_disk
import check_panel
import handoff as h
from handoff import check
import highmem as hi
import volume

BASE=Path(__file__).resolve().parent
FILES={
    '1g':('volume/msi.adt','volume/msi.args'),
    '4g':('high.adt','high.args'),
    'upper':('upper.adt','upper.args')}
SHIFT=3<<30
HIGH=1<<32
LIMIT=5<<30


def manifests():
    return check_panel.manifest('msi.sha') | check_panel.manifest('high.sha') | check_panel.manifest('upper.sha')


def collect_one(path,mode):
    manifest=manifests()
    lines=(path/'profile').read_text().splitlines()
    check(lines==[manifest[f]+'  '+f for f in FILES[mode]],'wrong input profile')
    boot=re.fullmatch(r'vm_page_bootstrap: (\d+) free pages, (\d+) wired pages\n',
                      (path/'bootstrap').read_text())
    check(boot,'bootstrap page counts')
    pages=[]
    for line in (path/'pages').read_text().splitlines():
        m=re.fullmatch(r'page=4096 prefix=(\d+) old=(\d+) extra=(\d+) high=(\d+) tail=(\d+)',line)
        check(m,'mincore fields')
        pages.append(list(map(int,m.groups())))
    replies=[json.loads(s) for s in (path/'queries').read_text().splitlines() if s]
    check([r['id'] for r in replies]==['memory','ring'] and
          replies[0]['return']=={'base-memory':hi.MACHINE,'plugged-memory':0},'QMP RAM size')
    return dict(boot=check_disk.collect_xnu(path,'apfs_ro',cap=LIMIT),
                tree=manifest[FILES[mode][0]],args=manifest[FILES[mode][1]],
                free=int(boot[1]),wired=int(boot[2]),resident=pages,
                machine=replies[0]['return']['base-memory'],ring=replies[1]['return'])


def validate_one(r,mode):
    check(set(r)==set('boot tree args free wired resident machine ring'.split()),'high RAM fields')
    manifest=manifests()
    check((r['tree'],r['args'])==tuple(manifest[n] for n in FILES[mode]),'configuration')
    upper=mode=='upper'
    start=h.PA+(SHIFT if upper else 0)
    size=hi.DRAM if mode=='4g' else h.SIZE
    check(r['machine']==hi.MACHINE and 0x40000000<=start<start+size<=0x40000000+r['machine'],
          'machine versus guest DRAM')
    check(r['free']>r['wired']>0 and (r['free']+r['wired'])*16384==size,'XNU DRAM')
    b=r['boot']
    check(set(b)==set(('volume root unchanged cap fd io_sha reads bytes done kernel el0 '
                       'samples failed block_ms vfs_ms final_ms rootvnode device').split()),
          'boot fields')
    check(b['volume']=='ramdisk' and b['root']=='disk1s1' and b['unchanged'] is True and
          b['cap']==LIMIT and b['fd']==0 and b['io_sha']==check_disk.READS['apfs'] and
          b['reads']==b['done']==65 and b['bytes']==257024 and b['kernel']>1000 and
          b['el0']==b['failed']==0 and b['samples']>500 and b['rootvnode'] is False and
          0<b['block_ms']<=b['vfs_ms']<b['final_ms'] and 113000<=b['final_ms']<=123000,
          'boot progress, disk reads or root status')
    check_disk.verify_device(b['device'],'ro',False,65,257024)
    ring=r['ring']
    desc=ring['vring-desc']
    check(start<=desc and desc+12288<=start+size and desc%4096==0 and (desc>=HIGH)==upper,
          'queue placement')
    check(ring=={'signalled-used':65,'inuse':0,'name':'virtio-blk','vring-align':4096,
                 'vring-desc':desc,'signalled-used-valid':True,'vring-num-default':256,
                 'vring-avail':desc+4096,'queue-index':0,'last-avail-idx':65,
                 'vring-used':desc+8192,'used-idx':65,'shadow-avail-idx':65,'vring-num':256},
          'queue not drained or wrong geometry')
    check(len(r['resident'])==2,'two paused samples')
    pre,post=r['resident']
    edges=[0x40000000,h.PA,h.PA+h.SIZE,HIGH,h.PA+hi.DRAM,0x40000000+hi.MACHINE]
    for v in (pre,post):
        check(len(v)==5 and all(type(n) is int and 0<=n<=(end-beg)//4096
                                for n,beg,end in zip(v,edges,edges[1:])),'invalid host page range')
    area=3 if upper else 1
    check(pre[0]>0 and post[0]>=pre[0] and 19000<pre[area]<post[area] and
          all(pre[i]==post[i]==0 for i in (1,2,3,4) if i!=area),'observed residency')


def validate(rows):
    check(set(rows)==set(FILES),'all memory profiles')
    for mode,r in rows.items():
        validate_one(r,mode)
    check(len({r['boot']['block_ms'] for r in rows.values()})==3,'duplicate observation')


def verify(build=None,inputs=None):
    manifest=manifests()
    check(manifest['disk.sha']==sha256((BASE/'disk.sha').read_bytes()).hexdigest(),'disk manifest')
    if inputs:
        raw=volume.msi((inputs/'DeviceTree.raw').read_bytes())['msi.adt']
        for mode in ('4g','upper'):
            for name,data in zip(FILES[mode],hi.extend(raw,mode=='upper')):
                check(sha256(data).hexdigest()==manifest[name],'private DRAM profile')
    if build:
        for name in ('upper.bin','residency.elf'):
            if (build/name).exists():
                check(sha256((build/name).read_bytes()).hexdigest()==manifest[name],'upper build')
    rows=json.loads((BASE/'highmem.log').read_text())
    validate(rows)
    print('A1 XNU DRAM: 1 and 4 GiB, relocated 1 GiB queue at',
          hex(rows['upper']['ring']['vring-desc']),'APFS 65 reads per run, EL0 zero')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',nargs=3,type=Path,metavar=('LOW','LARGE','UPPER'))
    p.add_argument('--inputs',type=Path)
    p.add_argument('--build',type=Path)
    a=p.parse_args()
    if a.collect:
        runs={mode:collect_one(path,mode) for mode,path in zip(FILES,a.collect)}
        validate(runs)
        print(json.dumps(runs,indent=2,sort_keys=True))
    else:
        verify(a.build,a.inputs)
