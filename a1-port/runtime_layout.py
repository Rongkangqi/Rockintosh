"""Offline Mach-O dependency and 16 KiB page inventory for the pinned recovery volume.

Read headers from the local 7-Zip stdout pipe. Never execute guest binaries, write
unpacked files, or export addresses, symbols, code, library paths or plist bodies.
"""
import argparse
from collections import Counter, deque
from hashlib import sha256
import json
import os
from pathlib import Path
import plistlib
import re
import struct
import subprocess

import inventory
from handoff import check
from recovery import IMG_SHA256

BASE=Path(__file__).resolve().parent
PAGE=16384
ARM64=0x0100000c
SUBTYPES=(0x80000002,0x8000000c)
ROOTS=('sbin/launchd','bin/sh','usr/libexec/kernelmanagerd','usr/local/bin/restored_external')
JOBS='System/Library/LaunchDaemons/'
DYLD='usr/lib/dyld'
NEEDED={0xc:'load',0xe:'dyld',0x8000001f:'reexport',0x80000023:'upward',0x80000018:'weak'}
PERMS={5:'rx',3:'rw',1:'ro'}
FIELDS=tuple(PERMS.values())


def resolve(entries,path):
    """Resolve a path only within the APFS listing, never on the workstation."""
    check(path.startswith('/') and '\0' not in path and '\\' not in path,'absolute install name')
    rest=deque(path.split('/'))
    parts=[]
    count=0
    while rest:
        part=rest.popleft()
        if part in ('','.'): continue
        if part=='..':
            check(parts,'path outside volume')
            parts.pop()
            continue
        key='/'.join(parts+[part])
        if key not in entries: return None
        row=entries[key]
        mode=row['Mode']
        if mode.startswith('l'):
            target=row['Symbolic Link'].replace('\\','/')
            count+=1
            check(target and count<=32,'symlink target or cycle')
            if target.startswith('/'): parts=[]
            rest.extendleft(reversed(target.split('/')))
        else:
            if rest: check(mode.startswith('d'),'not a directory')
            parts.append(part)
    check(parts,'empty path')
    return '/'.join(parts)


def read_file(tool,image,entries,path):
    item=entries[path]
    n=int(item['Size'])
    check(0<n<=96<<20 and item['Mode'].startswith('-') and
          not path.startswith(('/','-','@')) and not set(path.split('/'))&{'','.','..'} and
          not re.search(r'[\0\\:*?\r\n]',path),'regular APFS file required')
    run=subprocess.run([tool,'x','-tapfs','-so','-spd',str(image.resolve()),path.replace('/',os.sep)],
                       check=True,capture_output=True,timeout=60)
    check(len(run.stdout)==n,'file length mismatch')
    return run.stdout


def parse_slice(buf,sub):
    check(len(buf)>=32,'truncated Mach-O')
    magic,cpu,actual,kind,n,sz,flags,_=struct.unpack_from('<8I',buf)
    check((magic,cpu,actual)==(0xfeedfacf,ARM64,sub) and kind in (2,6,7),
          'unexpected CPU, Mach-O class or subtype')
    end=32+sz
    check(end<=len(buf) and 0<n<=4096 and n*8<=sz,'load command area')
    pos=32
    arcs=[]
    ids=[]
    platforms=[]
    groups=[]
    ranges=[]
    entries=[]
    text=[]
    uses=Counter()
    for _ in range(n):
        check(pos+8<=end,'load command header')
        cmd,size=struct.unpack_from('<II',buf,pos)
        check(size>=8 and size%8==0 and pos+size<=end,'load command extent')
        row=bytes(buf[pos:pos+size])
        if cmd in NEEDED or cmd in (0xd,0xf):
            first=12 if cmd in (0xe,0xf) else 24
            check(size>=first,'short library command')
            start=struct.unpack_from('<I',row,8)[0]
            check(first<=start<size and b'\0' in row[start:],'install name bounds')
            if start!=first:
                # Apple's dylib_use_command shares its first fields with
                # dylib_command. A delayed initializer is still a reference.
                check(cmd in (0xc,0x80000018) and start==28 and size>=32 and
                      struct.unpack_from('<I',row,12)[0]==0x1a741800,'extended library command')
                use=struct.unpack_from('<I',row,24)[0]
                check(use<16 and bool(use&1)==(cmd==0x80000018),'library usage flags')
                uses['records']+=1
                for bit,label in enumerate(('weak','reexport','upward','delayed')):
                    uses[label]+=(use>>bit)&1
            path=bytes(row[start:]).split(b'\0',1)[0].decode('utf-8')
            check(path.startswith('/') and not path.startswith('//'),'unresolved dynamic install name')
            if cmd in NEEDED: arcs.append((NEEDED[cmd],path))
            else: ids.append((cmd,path))
        elif cmd==0x19:
            check(size>=72,'segment header')
            name,addr,vm,fo,fs,mx,init,sections,_=struct.unpack_from('<16sQQQQiiII',row,8)
            check(size==72+80*sections and addr%PAGE==vm%PAGE==fo%PAGE==0 and
                  addr+vm<=1<<64 and fs<=vm and fo+fs<=len(buf),'segment bounds or alignment')
            if name.rstrip(b'\0')==b'__PAGEZERO':
                check(addr==init==mx==fs==0,'invalid page zero guard')
            elif vm:
                check(init in PERMS and (init & mx)==init,'initial permissions')
                groups.append((PERMS[init],vm//PAGE))
                if name.rstrip(b'\0')==b'__TEXT':
                    check(init==5 and fo==0 and fs>=end,'executable header segment')
                    text.append((addr,fs))
            if vm: ranges.append((addr,addr+vm))
        elif cmd==0x32:
            check(size>=24 and size==24+8*struct.unpack_from('<I',row,20)[0],'build version')
            platforms.append(struct.unpack_from('<II',row,8))
        elif cmd in (5,0x80000028):
            if cmd==5:
                check(size==288 and struct.unpack_from('<II',row,8)==(6,68),'ARM64 initial thread')
                entry=struct.unpack_from('<Q',row,16+32*8)[0]
            else:
                check(size==24,'entry command')
                entry=struct.unpack_from('<Q',row,8)[0]
            entries.append((cmd,entry))
        elif cmd in (0x20,0x6,0x7):
            raise ValueError('unsupported library mechanism')
        pos+=size
    ranges.sort()
    check(pos==end and all(x[1]<=y[0] for x,y in zip(ranges,ranges[1:])),'virtual segment overlap')
    check(len(text)==1 and any(p==1 for p,_ in platforms),'macOS code required')
    check([c for c,_ in entries]=={2:[0x80000028],6:[],7:[5]}[kind],'main or thread entry')
    for c,entry in entries:
        base,length=text[0]
        offset=entry-base if c==5 else entry
        check(end<=offset<=length-4 and offset%4==0,'entry outside file-backed code')
    check([c for c,path in ids]=={2:[],6:[0xd],7:[0xf]}[kind],'install identities')
    check([name for c,name in arcs if c=='dyld']==(['/usr/lib/dyld'] if kind==2 else []),
          'dyld selection')
    return dict(kind=kind,arcs=arcs,groups=groups,uses=uses)


def parse(raw):
    check(len(raw)>=48 and struct.unpack_from('>II',raw)==(0xcafebabe,2),'expected two FAT slices')
    rows={}
    prev=48
    for i,sub in enumerate(SUBTYPES):
        cpu,typ,off,n,align=struct.unpack_from('>5I',raw,8+i*20)
        check((cpu,typ)==(ARM64,sub) and align==14 and off%PAGE==0 and
              prev<=off and n>=32 and off+n<=len(raw),'FAT architecture or extent')
        rows[sub]=parse_slice(memoryview(raw)[off:off+n],sub)
        prev=off+n
    return rows


def walk(start,lookup,find):
    """Count each file once. Strong routes take precedence over earlier weak routes."""
    pending=deque([(start,False)])
    found={}
    absent={}
    while pending:
        path,optional=pending.popleft()
        if path in found and (not found[path] or optional): continue
        found[path]=optional
        check(len(found)<512,'unexpected graph size')
        for kind,dep in lookup(path)['arcs']:
            weak=optional or kind=='weak'
            target=find(dep)
            if target is None:
                absent[dep]=absent.get(dep,True) and weak
            else:
                pending.append((target,weak))
    return found,absent


def profile(start,sub,lookup,find):
    nodes,missing=walk(start,lookup,find)
    check(all(missing.values()),'missing file on a required path')
    check(nodes.get(DYLD) is False and nodes.get('usr/lib/libSystem.B.dylib') is False,'loader or libSystem')
    kinds=Counter()
    weak_only=0
    runs=Counter()
    pages=Counter()
    weak_pages=Counter()
    links=[]
    for name,optional in sorted(nodes.items()):
        row=lookup(name)
        check(row['kind']==(2 if name==start else 7 if name==DYLD else 6),'reference file type')
        for kind,path in row['arcs']:
            kinds[kind]+=1
            links.append([name,kind,path,find(path)])
        if optional: weak_only+=1
        for role,n in row['groups']:
            if optional:
                weak_pages[role]+=n
            else:
                runs[(role,n)]+=1
                pages[role]+=n
    # The public workload is a histogram of page runs. No original order,
    # per-image identity, addresses, load commands or guest bytes are needed.
    return dict(program=start,subtype=f'{sub:08x}',required=len(nodes)-weak_only,optional=weak_only,
                unresolved_optional=len(missing),edges=dict(kinds),pages=dict(pages),
                optional_pages={k:weak_pages[k] for k in FIELDS},
                graph_sha=sha256(json.dumps(links,separators=(',',':')).encode()).hexdigest(),
                runs=[[p,n,count] for (p,n),count in sorted(runs.items())])


def collect(image,tool):
    digest,entries=inventory.directory(image,tool)
    def read(path):
        return read_file(tool,image,entries,path)
    ver=plistlib.loads(read('System/Library/CoreServices/SystemVersion.plist'))
    version=[ver[k] for k in ('ProductName','ProductVersion','ProductBuildVersion')]
    jobs=[p for p in entries if p.startswith(JOBS) and p.endswith('.plist')]
    auto=[]
    for path in jobs:
        job=plistlib.loads(read(path))
        if job.get('RunAtLoad') is True and not job.get('Disabled'):
            program=job.get('Program') or job['ProgramArguments'][0]
            auto.append(resolve(entries,program))
    check(sorted(auto)==list(ROOTS[2:]),'RunAtLoad inventory changed')
    check(not {p.rsplit('/',1)[-1].lower() for p in entries} &
          {s.lower() for s in inventory.ABSENT},'desktop inventory changed')
    cache={}
    def lookup(name):
        if name not in cache:
            cache[name]=parse(read(name))
        return cache[name][sub]
    rows=[]
    for start in ROOTS:
        for sub in SUBTYPES:
            rows.append(profile(start,sub,lookup,lambda p:resolve(entries,p)))
    extended=Counter()
    for slices in cache.values():
        for row in slices.values():
            extended.update(row['uses'])
    return dict(volume=digest,version=version,listed=len(entries),jobs=len(jobs),auto=sorted(auto),
                files=len(cache),profiles=rows,extended=dict(extended))


def validate(data):
    check(set(data)==set('volume version listed jobs auto files profiles extended'.split()) and
          data['extended']==dict(records=26,weak=20,reexport=0,upward=20,delayed=14) and
          data['volume']==IMG_SHA256 and data['version']==['macOS','27.2.1','26B131'] and
          data['auto']==list(ROOTS[2:]) and (data['listed'],data['jobs'],data['files'])==(2722,9,207),
          'restore inventory changed')
    rows=data['profiles']
    check(len(rows)==8,'profile count')
    for i,r in enumerate(rows):
        check(set(r)==set(('program subtype required optional unresolved_optional edges pages '
                           'optional_pages graph_sha runs').split()),'profile fields')
        check((r['program'],r['subtype'])==(ROOTS[i//2],f'{SUBTYPES[i%2]:08x}'),'image and subtype')
        check((r['required'],r['optional'],r['unresolved_optional'])==
              [(57,3,1),(47,0,1),(172,21,37),(191,10,34)][i//2],'closure changed')
        check(re.fullmatch('[0-9a-f]{64}',r['graph_sha']) and set(r['edges'])==set(NEEDED.values())
              and r['edges']['dyld']==1 and all(type(v)==int and v>0 for v in r['edges'].values()),
              'reference inventory')
        if i%2:
            check(r['edges']==rows[i-1]['edges'] and r['graph_sha']==rows[i-1]['graph_sha'],
                  'slices resolve to different dependency graphs')
        check(set(r['pages'])==set(r['optional_pages'])==set(FIELDS) and
              all(type(n)==int and n>=0 for n in r['optional_pages'].values()) and
              bool(sum(r['optional_pages'].values()))==bool(r['optional']),'page inventory')
        total=Counter()
        last=('',0)
        check(0<len(r['runs'])<=160,'histogram size')
        for role,n,count in r['runs']:
            check(role in FIELDS and type(n)==type(count)==int and 0<n<=2048 and
                  0<count<=1500 and (role,n)>last,'run order or size')
            last=(role,n)
            total[role]+=n*count
        check(dict(total)==r['pages'] and sum(total.values())<=20000 and
              sum(n for _,_,n in r['runs'])<=1500,'page totals')


def workload(data):
    validate(data)
    rows=data['profiles']
    words=[0x314c3141,len(rows)]
    for i,r in enumerate(rows):
        words.extend([i+1,len(r['runs']),*(r['pages'][k] for k in FIELDS)])
        for role,n,count in r['runs']:
            prot,=[v for v,p in PERMS.items() if role==p]
            words.extend([prot,n,count])
    check(len(words)<=4096,'control input size')
    return struct.pack('<'+'I'*len(words),*words)


def encode(data):
    validate(data)
    return re.sub(r'\[[^\[\]{}]*\]',lambda m: json.dumps(json.loads(m[0])),
                  json.dumps(data,sort_keys=True,indent=2))+'\n'


def load():
    data=json.loads((BASE/'runtime.log').read_text(encoding='ascii'))
    validate(data)
    return data


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    action=p.add_mutually_exclusive_group()
    action.add_argument('--collect',type=Path)
    action.add_argument('--plan',type=Path)
    p.add_argument('--tool',default='7z')
    a=p.parse_args()
    if a.collect:
        print(encode(collect(a.collect,a.tool)),end='')
    elif a.plan:
        a.plan.write_bytes(workload(load()))
    else:
        print('A1 recovery metadata verified, page workload',sha256(workload(load())).hexdigest())
