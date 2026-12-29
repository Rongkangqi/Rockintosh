"""Correlate the early public vnode lookup and AppleARMPE wake with independent A1 traces."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

import check_origin as origin
import check_root as root
import check_sched as sched
import check_sound as sound
from handoff import check
from origin_points import images

BASE=Path(__file__).resolve().parent
FILES={'wait-control.bin':'d2450b50cfabbfbe48c15e6d0401652b9f043f9f51e868e2bfdd8145846e30be',
       'wait.so':'f980de4764fe879ec0dd851db7ee01a093efc20d70630515bde2c6d324b5c88d'}
SCHEMA={'lookup':6,'result':3,'dispatch':5,'prior':4,'resume':1,'peer':3,'lock':5,
        'build':4,'built':1,'match':4,'service_return':1}
END='lookups completed alternate history lost selected resumed other hits shown locks'.split()


def parse(text,control):
    lines=text.splitlines()
    check(len(lines)>=3 and lines[0]=='A1WAIT start '+str(int(control)),'wait header')
    out=[]
    for line in lines[1:-1]:
        mark,kind,*args=line.split()
        check(mark=='A1WAIT' and kind in SCHEMA and len(args)==SCHEMA[kind],'record layout')
        if kind=='result':
            status=args.pop()
            check(status in ('ok','missing','other'),'status class')
        check(all(re.fullmatch('[0-9]+',x) for x in args),'non-numeric field')
        out.append([kind,*map(int,args)]+([status] if kind=='result' else []))
    before,end,*tail=lines[-1].split()
    check((before,end)==('A1WAIT','end') and len(tail)==len(END),'completion')
    return {'events':out,'stats':dict(zip(END,map(int,tail)))}


def collect_one(folder,mode):
    control=mode=='control'
    def read(n):
        return (folder/n).read_text(encoding='ascii')
    r=parse(read('wait' if control else 'pci.api.wait'),control)
    if control:
        r['trace']=origin.collect_one(folder,'control')
        return r
    trace=origin.parse(read('pci.api.origin'),False)
    thread=sched.parse(read('pci.api.sched'),False)
    trace['thread']=thread
    r['trace']=trace
    boot=root.collect(folder,'md')
    block,directory=root.coverage(boot)
    check(block and directory is None and boot['mounted']=='md0s1' and boot['runtime']==root.DIST,
          'unexpected boot or root directory')
    check(boot['calls']['vfs_init_io_attributes'][0]==1 and
          all(boot['calls'][k][0]==0 for k in ('vnode_open','proc_isinitproc','vfs_rootvnode')),
          'unexpected file or process activity')
    r['mount']=sound.mount_observation(folder,mode)
    c=boot['counts']
    thread['boot']=dict(volume=boot['mounted'],reads=c['reads'],bytes=0,writes=c['writes'],
                        block_ms=block,search_ms=boot['calls']['IOFindBSDRoot'][1],
                        attr_ms=boot['calls']['vfs_init_io_attributes'][1],
                        samples=boot['samples'],irq_samples=boot['irq_samples'],failed=boot['failed'],
                        last_ms=boot['states'][-1][0],rootvnode=directory is not None,el0=c['user'])
    if mode=='ports':
        check(not any((folder/n).exists() for n in ('usb.pcap','stream.wav')),'unexpected sound device')
    else:
        r['usb']=sound.packets((folder/'usb.pcap').read_bytes())
        r['frames']=sound.pcm((folder/'stream.wav').read_bytes())
    return r


def check_mount(mode,r):
    trace=r['trace']
    # Preserve each extra kernel wake as observed before platform matching.
    # The historical observer still checks the original order by default.
    origin.verify_boot(trace,'md',early_wake=(0,61) if mode=='ports' else (1,60))
    mount=r['mount']
    check(set(mount)==set(('mode samples counts mounted api_sha block_ms audio_marks '
                          'lookup lookupat').split()),'mount fields')
    b=trace['thread']['boot']
    check(mount['mode']==mode and mount['mounted']==b['volume'] and
          mount['samples']==b['samples'] and mount['block_ms']==b['block_ms'] and
          re.fullmatch('[0-9a-f]{64}',mount['api_sha']),'independent boot record')
    c=mount['counts']
    check(set(c)==set(root.cv.COUNT) and 178<=c['elapsed']<=183 and c['kernel']>500 and
          c['boot']==11 and c['reads']==c['writes']==c['user']==c['back']==c['svc']==0,
          'transition or media change')
    if mode=='ports':
        check(mount['lookup']==mount['lookupat']==[0,0,0] and mount['audio_marks']==[0,0],
              'unexpected control activity')
        return
    check(mount['audio_marks']==[1,1] and r['frames']==0 and
          r['usb']==dict(config=1,controls=15,alt0=0,alt1=0,iso=0,set_res_errors=0,
                         switches=[],span_us=0),'audio device behavior changed')
    first,last=(r['events'][i][1] for i in (0,2))
    for k in ('lookup','lookupat'):
        n,a,z=mount[k]
        check(n==2 and b['search_ms']<a<=z<b['block_ms'] and
              abs(first-a)<100 and abs(last-z)<100,'lookup cross-check')


def validate_one(row,mode):
    control=mode=='control'
    check(set(row)=={'events','stats','trace'} | (set() if control else {'mount'} if mode=='ports'
          else {'mount','usb','frames'}),'wait record fields')
    if control: origin.verify_control(row['trace'])
    else: check_mount(mode,row)
    events=row['events']
    st=row['stats']
    n=0 if mode=='ports' else 2
    hits=9 if control else 3
    check(set(st)==set(END) and 0<st['history']<=65536 and st==dict(
          lookups=n,completed=n,alternate=0,history=st['history'],lost=0,
          selected=1,resumed=1,other=0,hits=hits,shown=hits,locks=1),'incomplete matching')
    trace=row['trace']['thread']
    check(all(e[0] in SCHEMA and len(e)==1+SCHEMA[e[0]] and
              type(e[1])==int and 0<=e[1]<trace['stats']['end_ms'] for e in events),
          'event fields')
    times=[e[1] for e in events if e[0]!='prior']
    check(times==sorted(times),'order of observed events')
    calls=row['trace']['calls']
    wake=next(x[0] for x in calls if x[1]=='IOLockWakeup')
    sleep=next(x[0] for x in calls if x[1]=='IOLockSleep')
    sequence=[[a,*v] for a,t,*v in events]
    if control:
        head=[['lookup',1,0,1,0,0],['result',1,'ok'],['lookup',2,0,0,0,0],['result',2,'missing']]
    elif mode=='md':
        head=[['lookup',1,81,0,0,0],['result',1,'missing'],
              ['lookup',2,81,0,1,0],['result',2,'missing']]
    else:
        head=[]
    check(sequence[:2*n]==head,'lookup issuer or result')
    pos=2*n
    check(sequence[pos]==['dispatch',st['history'],1,1,0] and
          sequence[pos+1]==['prior',38,0 if control else 8,0] and
          events[pos+1][1]<=events[pos][1] and abs(wake-events[pos][1])<10,
          'prior wait correlation')
    lock=next(e for e in events if e[0]=='lock')
    check(abs(sleep-lock[1])<10,'owner sleep correlation')
    if control:
        check(st['history']==1 and sequence[pos+2:]==[
            ['resume'],['build',64,0,6],['built'],['match',1,1,1],
            ['peer',54,0],['service_return'],['peer',6,0],['lock',38,0,1,1],
            *[['peer',i,0] for i in [59,60,6,5,59,60,6]]],'control replay')
        return
    check(origin.op.CLASSES[5]=='IOAESAccelerator' and origin.op.LABELS[54]=='waitForMatchingService'
          and origin.op.LABELS[64]=='service','label inventory')
    check(sequence[pos+2:]==[
          ['lock',38,8,0,1],['resume'],['build',64,100,5],['built'],['match',1,1,1],
          ['peer',54,100],['peer',34,1],['peer',26,1]],'platform matching sequence')
    check(0<events[pos+1][1]<wake and 0<=events[pos+3][1]-sleep<100 and
          0<=events[pos+6][1]-events[pos+4][1]<100 and
          trace['boot']['last_ms']-events[-1][1]>60000,'observation window')


def validate(data):
    check(set(data)=={'control','ports','md'},'three profiles required')
    for mode,r in data.items(): validate_one(r,mode)
    check(data['md']['mount']['api_sha']!=data['ports']['mount']['api_sha'],'duplicate mount')


def encode(rows):
    validate(rows)
    return re.sub(r'\[[^\[\]{}]*\]',lambda m: json.dumps(json.loads(m[0])),
                  json.dumps(rows,sort_keys=True,indent=2))+'\n'


def verify(build=None,inputs=None):
    validate(json.loads((BASE/'wait.log').read_text(encoding='ascii')))
    old=(BASE/'origin.sha').read_text().splitlines()
    check((BASE/'wait.sha').read_text().splitlines()==old[:4]+[
          v+'  '+k for k,v in FILES.items()]+old[-1:],'input set')
    if build:
        for name,digest in FILES.items():
            if name.endswith('.so') and not (build/name).exists(): continue
            check(sha256((build/name).read_bytes()).hexdigest()==digest,name)
    if inputs:
        kernel=(inputs/'KernelCache.raw').read_bytes()
        check(sha256(kernel).hexdigest()==origin.op.DIGEST,'kernel version')
        names=list(images(kernel))
        for i,name in ((8,'AppleARMPlatform'),(81,'AppleUSBAudio'),(100,'AppleVirtualPlatform')):
            check(names[i-1]=='com.apple.driver.'+name,'unexpected image order')
    print('A1 wait trace: AppleUSBAudio lookup results and two AppleVirtualPlatform wait sequences checked')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',type=Path)
    p.add_argument('--build',type=Path)
    p.add_argument('--inputs',type=Path)
    a=p.parse_args()
    if a.collect:
        print(encode({k:collect_one(a.collect/k,k) for k in ('control','ports','md')}),end='')
    else:
        verify(a.build,a.inputs)
