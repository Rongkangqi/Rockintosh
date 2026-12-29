"""Validate A1 issuer attribution and waiting-event comparisons without guest data."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

import check_sched as sched
from handoff import check
import origin_points as op

BASE=Path(__file__).resolve().parent
FILES={'origin-control.bin':'c7030fac8588765142ace9c5e7c6807d77fbbf6bbfd485b7df1aaac5358a555c',
       'origin.so':'da2fda4a64ba094211ef7c8e4dc0a0715c241dc3082ffbe8c70bd567d5ffd957',
       'origin.map':'389a17564c5efeda4c862d18b62958dfca8122693e621bdef3c6f4d11e0bccf0'}
CONTROL=[[1,1,1,1,1,0],[1,1,1,0,0,0]]
BOOT=[[1,1,1,1,0,0]]


def parse(text,control):
    lines=text.splitlines()
    check(lines[0]==('A1ORIGIN start 1 2 0' if control else 'A1ORIGIN start 0 28775 20'),'origin header')
    calls=[]
    tests=[]
    for line in lines[1:-1]:
        m=re.fullmatch(r'A1ORIGIN call (\d+) (\d+) (\d+) (\d+) (\d+) (\d+)',line)
        if m:
            t,i,band,group,image,service=map(int,m.groups())
            check(i<len(op.LABELS) and band<len(op.BANDS) and service<len(op.CLASSES)
                  and image<=216,'caller fields')
            calls.append([t,op.LABELS[i],op.BANDS[band],group,image,op.CLASSES[service]])
            continue
        m=re.fullmatch(r'A1ORIGIN compare (\d+) (\d+) ([01]) ([01]) ([01]) ([01])',line)
        check(m and calls and calls[-1][1]=='IOLockSleep','comparison position')
        tests.append(list(map(int,m.groups())))
    m=re.fullmatch(r'A1ORIGIN end (\d+) (\d+) (\d+) (\d+) (\d+)',lines[-1])
    check(m,'origin completion')
    return dict(calls=calls,tests=tests,totals=list(map(int,m.groups())))


def collect_one(p,mode):
    name={'control':'origin','md':'pci.api.origin'}.get(mode,'api.origin')
    result=parse((p/name).read_text(encoding='ascii'),mode=='control')
    result['thread']=sched.collect_one(p,mode)
    return result


def check_calls(row,control):
    check(set(row)=={'thread','calls','tests','totals'},'origin record')
    r=row['thread']
    check(set(r)=={'stats','wait','irq','entries','counters'} | (set() if control else {'boot'}),
          'thread record')
    calls=row['calls']
    tests=row['tests']
    groups={}
    same=[]
    last=r['entries'][1][0]
    for t,label,band,group,image,service in calls:
        check(last<=t<r['stats']['end_ms'] and label in op.LABELS and band in op.BANDS
              and type(group)==type(image)==int and 0<=image<=216 and service in op.CLASSES,
              'time, context or label')
        last=t
        check((group==0)==(band=='unclassified'),'unresolved range')
        if group:
            check(0<group<=len(groups)+1 and groups.setdefault(group,(band,image))==(band,image),
                  'local group assignment')
        if label in op.NAMES: same.append([t,2,'call',label])
        if label not in ('service','service_ptr'): check(service=='unknown','unexpected name')
    check(same==[x for x in r['entries'] if x[1]==2 and x[2]=='call'],'thread and origin disagree')
    check(tests==(CONTROL if control else BOOT) and
          len(tests)==sum(x[1]=='IOLockSleep' for x in calls),'prior wake and sleep correlation')
    check(row['totals']==[len(calls),len(groups),len(tests),2 if control else 0,0],
          'incomplete or changed wake comparison')


def verify_control(row):
    check_calls(row,True)
    r=row['thread']
    sched.verify_entries(r)
    expected=[('find',0),('attr',1),('call',6),('return',1),('call',5),('call',8),('return',8)]
    sequence=[('call',i) for i in (59,60,38,34,26)]
    expected+=sequence+[('wake',59),('wake',60),('return',38),('call',6)]+sequence
    check([v[1:] for v in r['entries']]==[
        [0 if i==0 else 1 if i<3 else 2,k,op.NAMES[n]] for i,(k,n) in enumerate(expected)],
        'self-test order')
    check(r['wait']==dict(get=1,open=0,mutex=2,asserted=2,matched=2,wakes=4) and
          r['stats']['alternate']==r['stats']['resumed']==1 and
          1500<=r['stats']['end_ms']<=3000 and r['irq']==dict(same=0,other=0,last_ms=0),
          'synthetic wake and continuation')
    for _,label,band,group,image,service in row['calls']:
        inner=label in ('lck_mtx_sleep','assert_wait')
        check((band,group)==(('test_inner',2) if inner else ('test_outer',1))
              and image==0 and service=='unknown','synthetic interval')


def verify_boot(row,mode,*,early_wake=None):
    check_calls(row,False)
    thread=row['thread']
    sched.verify_boot(thread,mode,early_wake=early_wake)
    calls=row['calls']
    hfs=mode=='hfs'
    if hfs:
        head=[(22,1),(22,1),(22,2),(18,3),(22,3),(18,3),(22,3)]
    else:
        head=[(22,1),(22,2),(8,2)]
    expected=[[op.LABELS[n],'hfs' if hfs else 'apfs',group,112 if hfs else 202,'unknown']
              for n,group in head]
    g=4 if hfs else 3
    if early_wake is not None:
        position,ident=early_wake
        for item in expected[position:]:
            item[2]+=1
        expected.insert(position,[op.LABELS[ident],'kernel',position+1,1,'unknown'])
        g+=1
    expected.extend([['service','kernel',g,1,'IOPlatformExpert'],
                     ['platformFunction','kernel',g,1,'unknown']])
    expected.extend([op.LABELS[n],'AppleARMPE',g+1,8,'unknown'] for n in (59,60,38,34))
    expected.append(['assert_wait','mutex',g+2,1,'unknown'])
    check([c[1:] for c in calls]==expected,'unexpected origin, service or platform sequence')
    check(calls[-1][0]-calls[len(head)+int(early_wake is not None)][0]<100,'platform sequence timing')


def validate(data):
    check(set(data)==set(sched.MODES),'trial set')
    verify_control(data['control'])
    for mode in sched.MODES[1:]:
        verify_boot(data[mode],mode)


def collect(root):
    data={m:collect_one(root/m,m) for m in sched.MODES}
    validate(data)
    return data


def encode(data):
    validate(data)
    raw=json.dumps(data,indent=2,sort_keys=True)
    return re.sub(r'\[[^\[\]{}]*\]',lambda m: json.dumps(json.loads(m[0])),raw)+'\n'


def verify(build=None,inputs=None):
    rows=json.loads((BASE/'origin.log').read_text(encoding='ascii'))
    validate(rows)
    old=(BASE/'sched.sha').read_text().splitlines()
    manifest=old[:3]+old[-1:]+[v+'  '+k for k,v in FILES.items()]
    check((BASE/'origin.sha').read_text().splitlines()==manifest,'inputs')
    if inputs:
        kc=(inputs/'KernelCache.raw').read_bytes()
        image_names=list(op.images(kc))
        for i,j in ((1,0),(8,7),(202,1),(112,2)):
            check(image_names[i-1]==op.IMAGES[j],'image order')
        check(sha256(op.generate(kc)).hexdigest()==FILES['origin.map'],'context map')
    if build:
        for name in ('origin-control.bin','origin.so'):
            if name.endswith('.so') and not (build/name).is_file(): continue
            check(sha256((build/name).read_bytes()).hexdigest()==FILES[name],name)
    print('A1 origin control and three boots: preceding wake used the same lock but a different event')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',type=Path)
    p.add_argument('--build',type=Path)
    p.add_argument('--inputs',type=Path)
    a=p.parse_args()
    if a.collect:
        print(encode(collect(a.collect)),end='')
    else:
        verify(a.build,a.inputs)
