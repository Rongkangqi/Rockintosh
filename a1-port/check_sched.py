"""Audit the issuing thread's post-mount call sequence and aggregate event comparisons."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from handoff import check
import check_root
import check_disk
from sched_points import NAMES, generate

BASE=Path(__file__).resolve().parent
FILES={'sched-control.bin':'1377d7e64e426f2c5de9e97930ff5cc84f085da49368835c45610b6814c7c953',
       'sched.so':'11e4d06320727ae5165c84e5e1a27b13e2e1ee453c70d66ff7230f3dfe61b927',
       'sched.map':'072379cbbd29968d38e371ab7804a4067088feee95ea6b88a801883fb9be47cd'}
MODES=('control','apfs','hfs','md')
EV=re.compile(r'A1SCHED e (\d+) ([0-2]) (find|attr|call|return|wake) (\d+)')
COUNT=re.compile(r'A1SCHED n (\d+) (\d+) (\d+) (\d+) (\d+) (\d+)')
IRQ=re.compile(r'A1SCHED irq (\d+) (\d+) (\d+)')
WAIT=re.compile(r'A1SCHED waits get=(\d+) open=(\d+) mutex=(\d+) assert=(\d+) match=(\d+) wakes=(\d+)')
END=re.compile(r'A1SCHED end (\d+) search=(\d+) attr=(\d+) same=(\d+) phase=(\d+) '
               r'resumed=(\d+) pending=(\d+) alternate=(\d+) events=(\d+) fail=(\d+)')


def parse(text,control):
    lines=text.splitlines()
    check(len(lines)>=len(NAMES)+5 and lines[:2]==[
        f'A1SCHED begin 7 64 {int(control)}','A1SCHED registers tp=1 lr=1 args=1'],'plugin header')
    def final(pattern,index,keys):
        match=pattern.fullmatch(lines[index])
        check(match,'malformed summary')
        return dict(zip(keys.split(),map(int,match.groups())))
    stats=final(END,-1,'end_ms search attr same phase resumed pending alternate events fail')
    wait=final(WAIT,-2,'get open mutex asserted matched wakes')
    irq=final(IRQ,-3,'same other last_ms')
    entries=[]
    counters={}
    for line in lines[2:-3]:
        event=EV.fullmatch(line)
        if event:
            check(not counters and int(event[4])<len(NAMES),'event order or index')
            entries.append([int(event[1]),int(event[2]),event[3],NAMES[int(event[4])]])
            continue
        m=COUNT.fullmatch(line)
        check(m and int(m[1])<len(NAMES),'unknown record')
        name=NAMES[int(m[1])]
        check(name not in counters,'duplicate count')
        counters[name]=list(map(int,m.groups()[1:]))
    return dict(stats=stats,wait=wait,irq=irq,entries=entries,counters=counters)


def collect_one(p,mode):
    def read(name):
        return (p/name).read_text(encoding='ascii')
    r=parse(read('pci.api.sched' if mode=='md' else 'sched'),mode=='control')
    if mode=='control':
        return r
    if mode=='md':
        base=check_root.collect(p,mode)
        check_root.validate_group({'md':base},False)
        block,_=check_root.coverage(base)
        summary=dict(volume=base['mounted'],reads=0,bytes=0)
    else:
        disk=check_disk.collect_xnu(p,mode+'_ro')
        _,root,volume,n,amount=check_disk.FS[mode]
        check(disk['io_sha']==check_disk.READS[mode] and disk['done']==disk['reads']==n and
              disk['bytes']==amount,'root request stream')
        check_disk.verify_device(disk['device'],'ro',False,n,amount)
        base=check_root.parse(read('api'))
        block=disk['block_ms']
        summary=dict(volume=root,reads=n,bytes=amount)
    check(all(base['calls'][k][0]==0 for k in ('vnode_open','vnode_lookup','proc_isinitproc',
          'vfs_rootvnode')),'later bootstrap marker')
    summary.update(block_ms=block,search_ms=base['calls']['IOFindBSDRoot'][1],
                   attr_ms=base['calls']['vfs_init_io_attributes'][1],
                   samples=base['samples'],irq_samples=base['irq_samples'],failed=base['failed'],
                   last_ms=base['states'][-1][0],rootvnode=False,el0=0,writes=0)
    r['boot']=summary
    return r


def verify_entries(r):
    entries=r['entries']
    stats=r['stats']
    check(set(stats)==set('end_ms search attr same phase resumed pending alternate events fail'.split())
          and set(r['irq'])=={'same','other','last_ms'} and
          set(r['wait'])==set('get open mutex asserted matched wakes'.split()),'summary fields')
    check(0<len(entries)==stats['events']<=128 and stats['fail']==0 and
          stats['phase']==2 and stats['search']==stats['attr']==stats['same']==1,
          'incomplete or invalid trace')
    check(set(r['counters'])==set(NAMES) and len(NAMES)==64,'point set')
    check([x[1:] for x in entries[:2]]==[[0,'find',NAMES[0]],[1,'attr',NAMES[1]]],
          'search and attribute thread')
    phases=[x[1] for x in entries]
    times=[x[0] for x in entries]
    check(times==sorted(times) and 0<=times[0]<=times[-1]<stats['end_ms'] and
          phases==sorted(phases) and set(phases)=={0,1,2},'time or phase order')
    for name,row in r['counters'].items():
        pre,post,other,first,last=row
        calls=[e for e in entries if e[2:] == ['call',name]]
        check(min(row)>=0 and len(calls)==pre+post and sum(e[1]==1 for e in calls)==pre and
              (first,last)==((calls[0][0],calls[-1][0]) if calls else (0,0)),'event accounting')
    check(r['wait']['matched']==sum(e[2]=='wake' for e in entries),'wake accounting')
    check(stats['resumed']==sum(e[2:]==['return','IOLockSleep'] for e in entries),
          'sleep continuation')
    check(r['wait']['get']==sum(e[2:]==['return','vnode_get'] for e in entries),
          'get continuation')
    check(stats['pending']==38 and r['wait']['open']==0,'unfinished call')


def verify_control(r):
    verify_entries(r)
    expected=[('find',0),('attr',1),('call',6),('return',1),('call',5),('call',8),
              ('return',8),('call',38),('call',34),('call',26),('wake',59),('wake',60),
              ('return',38),('call',6),('call',38),('call',34),('call',26)]
    check([row[1:] for row in r['entries']]==[
          [0 if i==0 else 1 if i<3 else 2,k,NAMES[n]] for i,(k,n) in enumerate(expected)],
          'synthetic events')
    check(r['wait']==dict(get=1,open=0,mutex=2,asserted=2,matched=2,wakes=4) and
          r['stats']['alternate']==1 and r['stats']['resumed']==1 and
          1500<=r['stats']['end_ms']<=3000,'control correlation')
    check(r['irq']==dict(same=0,other=0,last_ms=0) and
          {n:v[2] for n,v in r['counters'].items() if v[2]}==
          {'vfs_update_vfsstat':1,'vnode_ref':3,'IOLockWakeup':2,'thread_wakeup_prim':2},
          'other tag control')


def verify_boot(r,mode,*,allow_irq_during_wait=False,min_followup_ms=60000,early_wake=None):
    verify_entries(r)
    stats,wait,irq,boot=r['stats'],r['wait'],r['irq'],r['boot']
    md=mode=='md'
    hfs=mode=='hfs'
    check(set(boot)==set(('attr_ms block_ms bytes el0 failed irq_samples last_ms reads '
                          'rootvnode samples search_ms volume writes').split()),'boot fields')
    check(stats['alternate']==0,'unexpected visit to continuation')
    check(wait['get']==int(not hfs) and wait['mutex']==wait['asserted']==1 and
          wait['matched']==stats['resumed']==0 and wait['wakes']>0 and
          wait['wakes']<=sum(r['counters'][n][2] for n in NAMES[59:]),'wait record')
    enter=next((t for t,phase,op,k in r['entries'] if k=='IOLockSleep' and op=='call'),None)
    # Interrupt counting starts on return from attribute init, before the sleep.
    # A sampled interrupt is distinct from a matching wake or a return.
    limit=stats['end_ms'] if allow_irq_during_wait else enter
    check(enter and irq['other']>500 and
          ((irq['same']==irq['last_ms']==0) or
           (irq['same']>0 and boot['attr_ms']<=irq['last_ms']<=limit)) and
          irq['other']+irq['same']<boot['irq_samples']<boot['samples'],'interrupt evidence')
    end=stats['end_ms']
    check((178000<=end<=183000 if md else 119900<=end<=124000) and
          0<=end-boot['last_ms']<7200,'sample window')
    check(boot['failed']==boot['el0']==boot['writes']==0 and boot['rootvnode'] is False and
          boot['search_ms']<=boot['block_ms']<=boot['attr_ms'] and
          (boot['volume'],boot['reads'],boot['bytes'])==
          dict(apfs=('disk1s1',65,257024),hfs=('disk0s1',20,65024),md=('md0s1',0,0))[mode],
          'mount, samples or execution changed')
    entries=r['entries']
    check(abs(entries[0][0]-boot['search_ms'])<=100 and
          abs(entries[1][0]-boot['attr_ms'])<=100 and
          boot['last_ms']-entries[-1][0]>=min_followup_ms,'cross-observer timing')
    check(all(e[1]==2 or (e[1]==1 and e[2]=='call' and e[3] in ('spec_ioctl','thread_wakeup_prim'))
              for e in entries[2:]) and r['counters']['spec_ioctl'][0]>0,'attribute phase')
    tail=[('return',1)]
    if hfs:
        tail.extend(('call',i) for i in (22,22,22,18,22,18,22))
    else:
        tail.extend([('call',22),('call',22),('call',8),('return',8)])
    if early_wake is not None:
        check(md and early_wake in ((0,61),(1,60)),'unexpected pre-platform event')
        position,ident=early_wake
        tail.insert(1+position,('call',ident))
    tail.extend(('call',i) for i in (59,60,38,34,26))
    check([e[2:] for e in entries if e[1]==2]==[[k,NAMES[i]] for k,i in tail],
          'review change in post-attribute behavior')


def validate(data):
    check(set(data)==set(MODES),'missing profile')
    for name,r in data.items():
        check(set(r)=={'stats','wait','irq','entries','counters'} |
              (set() if name=='control' else {'boot'}),'observation fields')
    verify_control(data['control'])
    for k in MODES[1:]:
        verify_boot(data[k],k)


def collect(p):
    result={k:collect_one(p/k,k) for k in MODES}
    validate(result)
    return result


def encode(data):
    validate(data)
    return re.sub(r'\[[^\[\]{}]*\]',lambda m: json.dumps(json.loads(m[0])),
                  json.dumps(data,sort_keys=True,indent=2))+'\n'


def verify(build=None,inputs=None):
    validate(json.loads((BASE/'sched.log').read_text(encoding='ascii')))
    manifest=(BASE/'witness.sha').read_text().splitlines()[:3]+[v+'  '+k for k,v in FILES.items()]
    check((BASE/'sched.sha').read_text().splitlines()==manifest,'observer inputs')
    if inputs:
        check(sha256(generate((inputs/'KernelCache.raw').read_bytes())).hexdigest()==FILES['sched.map'],
              'local scheduler map')
    if build:
        for name in ('sched-control.bin','sched.so'):
            if name=='sched.so' and not (build/name).exists():
                continue  # optional QEMU API 7 build, like the other external plugins
            check(sha256((build/name).read_bytes()).hexdigest()==FILES[name],name)
    print('A1 thread observation: synthetic control and 3 XNU waits, no matching wake observed')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',type=Path)
    p.add_argument('--inputs',type=Path)
    p.add_argument('--build',type=Path)
    a=p.parse_args()
    if a.collect:
        print(encode(collect(a.collect)),end='')
    else:
        verify(a.build,a.inputs)
