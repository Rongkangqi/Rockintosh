"""Reduce A1 mount/namespace observations without exporting guest logs, names or pointers."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from handoff import check
from check_devices import ordered
import check_clock
import check_volume as cv
import root_points as rp

BASE=Path(__file__).resolve().parent
PROFILE=('volume','md','hfs')
DIST='09e5f72ac434eb3ec2da5d8e3b88a502a5f7afd5e769fcc6aceb60c2abbf56af'
PLUGIN='8a73d5286a2f87bf4dc57fb69cfec7c8a644286b544cdcb3a83bb64382112e88'
FLOW='ce3405511acf3c599cfd6aae2d527a2b6a76de3b84c166906a8c5f68d9c8687f'
NAMES=('IOFindBSDRoot','vfs_init_io_attributes')
LABELS='76ee876718369d7c15ed89b4ebc008ff275f9962f0948612f38122011f922de5'
STATE=re.compile(r'A1ROOT state (\d+) (\w+) dev=([01]) block=([01]) root=([01]) kern=([01])')
API=re.compile(r'A1ROOT api (\w+) (\d+) (\d+) (\d+)')
END=re.compile(r'A1ROOT end (\d+) samples=(\d+) irq=(\d+) failed=(\d+)')


def parse(text):
    lines=text.splitlines()
    check(len(lines)>len(rp.CALLS)+2 and lines[0]==f'A1ROOT begin {len(rp.FIELDS)} {len(rp.CALLS)} 7','root plugin header')
    final=END.fullmatch(lines[-1])
    check(final,'missing root plugin end')
    end,n,irq,fail=map(int,final.groups())
    states=[]
    calls={}
    for line in lines[1:-1]:
        m=STATE.fullmatch(line)
        if m:
            check(not calls and m[2] in set(rp.CALLS)|{'irq'},'unknown sample origin')
            states.append([int(m[1]),m[2],*map(int,m.groups()[2:])])
            continue
        m=API.fullmatch(line)
        check(m and m[1] in rp.CALLS and m[1] not in calls,'API record')
        calls[m[1]]=list(map(int,m.groups()[1:]))
    check(set(calls)==set(rp.CALLS),'missing count including zero')
    return dict(states=states,calls=calls,elapsed_ms=end,samples=n,irq_samples=irq,failed=fail)


def flow_times(lines,record):
    check(len(lines)==6 and lines[0]=='A1FLOW begin 7','flow header')
    times=[]
    for name in NAMES:
        for event in ('call','resume'):
            m=re.fullmatch(f'A1FLOW {event} {name} '+r'(\d+)',lines[1+len(times)])
            check(m,'missing continuation')
            times.append(int(m[1]))
        count,first,last=record['calls'][name]
        check(count==1 and first==last and abs(times[-2]-first)<200,'independent entry count')
    m=re.fullmatch(r'A1FLOW end (\d+) calls=2 resumed=2 invalid=0 pending=0',lines[-1])
    check(m and abs(int(m[1])-record['elapsed_ms'])<200 and
          0<times[0]<=times[1]<=times[2]<=times[3]<int(m[1]),'continuation order')
    return times


def collect(folder,profile):
    def get(name):
        return (folder/name).read_text(encoding='ascii')
    check(all(not (folder/name).exists() for name in ['ram','gpt.img','wire']),'live trial')
    check(get('integrity')=='verified\n' and get('status')=='124\n','timeout and integrity')
    serial=(folder/'guest.serial').read_text(errors='replace')
    check('panic(' not in serial,'guest panic')
    if profile=='volume':
        details=cv.collect(folder)
        check(details['mode']=='net-frame' and details['runtime']==cv.STABLE and
              details['root']==[1]*4 and details['order']=='on' and details['sector']==512 and
              details['virtio_completed']==65 and details['virtio_errors']==0 and
              details['virtio_bytes']==257024,'VMApple read path')
        markers=cv.BOOT+cv.ROOT
    else:
        check(get('profile')==profile+'\n','control identity')
        markers=check_clock.MOUNT if profile=='md' else cv.BOOT+['hfs: mounted A1EMPTY']
    ordered(serial,markers)
    check(all(serial.count(m)==1 for m in markers if 'mount-complete' in m or 'hfs: mounted' in m),'mount count')
    root_marker=markers[-1].split()[0] if profile!='hfs' else 'A1EMPTY'
    if profile!='hfs':
        check('mount-complete volume ramdisk, requested by: kernel_task (pid 0)' in serial,'mount process')
    record=parse(get('pci.api'))
    record.update(runtime=get('runtime.sha').split()[0],counts=cv.read_counts(get('counts')),
                  mounted=root_marker,evidence={
                      name:sha256((folder/name).read_bytes()).hexdigest()
                      for name in ('guest.serial','counts','pci.api','runtime.sha','integrity','status')})
    if (folder/'pci.api.flow').is_file():
        rows=get('pci.api.flow').splitlines()
        flow_times(rows,record)
        record['flow']=rows
    return record


def coverage(record):
    states=record['states']
    end=record['elapsed_ms']
    calls=record['calls']
    check(178000<=end<=183000 and record['samples']>record['irq_samples']>500 and
          record['failed']==0,'missing or failed field samples')
    check(set(calls)==set(rp.CALLS),'API inventory')
    for n,a,b in calls.values():
        check((n==0 and a==b==0) or (n>0 and 0<a<=b<=end and (n!=1 or a==b)),'API time bounds')
    check(len(states)>10 and states[0][1]=='IOFindBSDRoot' and states[0][3]==0 and
          calls['IOFindBSDRoot']==[1,states[0][0],states[0][0]],'root search')
    check(all(v[1] in set(rp.CALLS)|{'irq'} and v[2] in (0,1) and v[3] in (0,1)
              and v[4] in (0,1) and v[5]==1 for v in states),'bootstrap fields')
    check(all(0<=b[0]-a[0]<7000 for a,b in zip(states,states[1:])) and
          0<=end-states[-1][0]<7000,'time coverage')
    return [next((s[0] for s in states if s[i]),None) for i in (3,4)]


def validate(data):
    check(set(data)=={'base','paired'},'missing control group')
    check(all(set(rows)==set(PROFILE) for rows in data.values()),'missing boot profile')
    check(len({r['evidence']['pci.api'] for rows in data.values() for r in rows.values()})==6,
          'duplicate observations')
    for group,rows in data.items():
        validate_group(rows,group=='paired')


def validate_group(rows,paired):
    for name,r in rows.items():
        check(r['runtime']==(cv.STABLE if name=='volume' else DIST),'emulator')
        check(r['mounted']==dict(volume='disk1s1',md='md0s1',hfs='A1EMPTY')[name],'volume identity')
        check(set(r['evidence'])=={'guest.serial','counts','pci.api','runtime.sha','integrity','status'} and
              all(re.fullmatch(cv.HEX,v) for v in r['evidence'].values()),'evidence digests')
        c=r['counts']
        check(178<=c['elapsed']<=183 and c['kernel']>500 and c['boot']==11 and
              c['reads']==dict(volume=65,md=0,hfs=20)[name] and
              c['user']==c['back']==c['svc']==c['writes']==0,'transition counters')
        block,root=coverage(r)
        check(block is not None and all(s[3]==int(s[0]>=block) for s in r['states']),'block vnode')
        check(root is None,'BSD root directory appeared, review new behavior')
        calls=r['calls']
        check(calls[NAMES[1]][0]==1 and calls['vfs_statfs'][0]>0 and
              calls['devfs_make_node'][0]>0,'mount indicators')
        check(all(calls[k][0]==0 for k in ('vnode_open','vnode_lookup','vnode_lookupat',
                                            'proc_isinitproc','vfs_rootvnode')),'later public hooks changed')
        check(('flow' in r)==paired,'wrong observation mode')
        continuation=flow_times(r['flow'],r)[-1] if paired else calls[NAMES[1]][2]
        check(r['states'][-1][0]-continuation>=60000,'insufficient later sampling')


def report(data):
    validate(data)
    # Keep each public event or API tuple on a single line.
    return re.sub(r'\[[^\[\]{}]*\]',lambda m: json.dumps(json.loads(m[0])),
                  json.dumps(data,sort_keys=True,indent=2))+'\n'


def verify(inputs=None):
    validate(json.loads((BASE/'root.log').read_text()))
    if inputs:
        check(sha256(rp.generate((inputs/'KernelCache.raw').read_bytes())).hexdigest()==LABELS,'private root labels')
    check(LABELS in (BASE/'Makefile').read_text() and
          all(h in (BASE/f).read_text() for h in [PLUGIN,FLOW]
              for f in ['run-volume.sh','run-root.sh']),'plugin pins')
    print('A1 BSD root: 6 runs, root device vs directory, 35 APIs and paired VFS continuations verified')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',type=Path,metavar='FOLDER')
    args=p.parse_args()
    if args.collect:
        results={mode:{name:collect(args.collect/(mode+'-'+name),name) for name in PROFILE}
                 for mode in ('base','paired')}
        print(report(results),end='')
    else: verify()
