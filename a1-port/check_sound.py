"""Verify only the A1 playback tests. Never publish raw USB records, PCM or serial logs."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import struct

import check_root as root
from handoff import check

BASE=Path(__file__).resolve().parent
INPUTS=dict(zip(('usb-run/SHA256SUMS','usb-run/qemu-system-aarch64',
                 'sound.Image','sound.cpio','sound-relay.elf'),(
    '0681cfecb76a9c236b256b97c98fc82a4905e58b2bea44e61f88c9c36affcaf8',root.DIST,
    'b273f8e60f93b20cbfba700ebaa2bceb64423b98289a911fc432e6b1c14c084a',
    '8591408a34f57c69488d503e3c0fcd4f5829d1a2fd11699ca48a986cabce423f',
    'fa04ab80d290a535cf399346aed54373ae7b25d18b3cd5b3891509741bf760d6')))
NAMES=('file','codec1','codec2','md','repeat','ports')
SERIAL=(['A1SOUND playback=usb rate=48000 channels=2 format=S16_LE period=480 buffer=11520']+
        ['A1SOUND running='+str(n*48000) for n in range(1,7)]+['A1SOUND drained=288000'])
HW=['access: RW_INTERLEAVED','format: S16_LE','subformat: STD','channels: 2',
    'rate: 48000 (48000/1)','period_size: 2400','buffer_size: 9600']


def pcm(w):
    check(len(w)>=44 and (len(w)-44)%4==0,'WAV size')
    riff,n,fmt,h,kind,ch,rate,bps,align,bits,data,m=struct.unpack_from('<4sI8sIHHIIHH4sI',w)
    check((riff,fmt,h,kind,ch,rate,bps,align,bits,data)==
          (b'RIFF',b'WAVEfmt ',16,1,2,48000,192000,4,16,b'data'),'WAV format')
    # The observed QEMU backend may leave both placeholder lengths zero.
    check((n,m) in [(0,0),(len(w)-8,len(w)-44)] and not any(w[44:]),'length or nonzero PCM')
    return (len(w)-44)//4


def packets(s):
    check(len(s)>=24 and struct.unpack_from('<IHHIIII',s)==
          (0xa1b2c3d4,2,4,0,0,4160,220),'USB capture header')
    o=24
    pending={}
    counts=Counter(dict(config=0,alt0=0,alt1=0,iso=0,set_res_errors=0,controls=0))
    streaming=False
    first=None
    last=None
    switches=[]
    while o<len(s):
        check(o+16<=len(s),'capture record')
        sec,usec,n,orig=struct.unpack_from('<4I',s,o)
        o+=16
        check(usec<1000000 and 64<=n<=4160 and o+n<=len(s),'record bounds')
        pkt=s[o:o+n]
        o+=n
        ident,ty,xfer,ep=struct.unpack_from('<QBBB',pkt)
        status,size,cap=struct.unpack_from('<iII',pkt,28)
        check(xfer in (0,2) and cap==n and orig==size+64 and n==orig,'USB packet extent')
        if ty==ord('S'):
            check(ident not in pending and status==0,'duplicate submission or status')
            pending[ident]=(xfer,ep,struct.unpack_from('<BBHHH',pkt,40))
            if xfer==0:
                check(streaming and ep==1 and size==192 and not any(pkt[64:]),'unexpected ISO OUT')
                stamp=sec*1000000+usec
                if first is None: first=stamp
                check(last is None or stamp>=last,'timestamps went backwards')
                last=stamp
            else:
                check(ep in (0,128),'control endpoint')
            continue
        check(ty==ord('C') and ident in pending,'unpaired completion')
        a,b,request=pending.pop(ident)
        check((a,b)==(xfer,ep),'changed transfer type or endpoint')
        if xfer==0:
            check(status==size==0,'failed ISO completion')
            counts['iso']+=1
            continue
        counts['controls']+=1
        if status:
            check(request==(33,4,513,512,2) and status==-121,'unexpected USB control failure')
            counts['set_res_errors']+=1
        elif request==(0,9,1,0,0):
            counts['config']+=1
        elif request[:2]==(1,11):
            check(request[2] in (0,1) and request[3:]==(1,0) and counts['config'],'stream interface')
            streaming=bool(request[2])
            counts['alt'+str(request[2])]+=1
            switches.append([request[2],counts['iso']])
    check(not pending,'incomplete USB transfers')
    return dict(counts,switches=switches,span_us=0 if first is None else last-first)


def guest(folder):
    def get(n):
        return (folder/n).read_text(encoding='ascii')
    mode=get('mode').strip()
    check(mode in ('file','codec') and get('status')=='verified\n' and not get('qemu'),'QEMU status')
    serial=get('serial').splitlines()
    check([s for s in serial if s.startswith('A1SOUND')]==SERIAL and
          all('WARNING:' not in s and 'panic' not in s for s in serial),'guest sequence')
    root.ordered('\n'.join(serial),['Linux version 6.1.75 (a1@sdk)',
                 'usb 1-5: new full-speed USB device',*SERIAL,'reboot: Power down'])
    ptr=[]
    if mode=='codec':
        check(get('hw').splitlines()==HW and not get('aplay') and get('codec')=='closed\n' and
              get('relay')=='A1RELAY frames=192000 bytes=768000 nonzero=0\n','codec output')
        ptr=list(map(int,get('pointers').splitlines()))
    return dict(mode=mode,pointers=ptr)


def mount_observation(folder,name):
    if name!='md' or (folder/'sound-mode').exists():
        check((folder/'sound-mode').read_text().strip()==('ports' if name=='ports' else 'playback'),
              'XHCI profile')
    r=root.collect(folder,'md')
    block,directory=root.coverage(r)
    check(r['runtime']==root.DIST and r['mounted']=='md0s1' and block is not None and
          directory is None and r['states'][-1][0]-block>60000,'mount observations')
    calls=r['calls']
    check(calls['vfs_init_io_attributes'][0]==1 and calls['vfs_statfs'][0]>0 and
          calls['devfs_make_node'][0]>0 and all(calls[k][0]==0 for k in
          ('vnode_open','vfs_rootvnode','proc_isinitproc')),'new file or process activity')
    serial=(folder/'guest.serial').read_text(errors='replace')
    marks=[int(tag in serial) for tag in ('AppleUSBAudioStreamNode','AppleUSBAudioControlNub')]
    return dict(mode=name,samples=r['samples'],counts=r['counts'],mounted=r['mounted'],
                api_sha=r['evidence']['pci.api'],block_ms=block,audio_marks=marks,
                lookup=calls['vnode_lookup'],lookupat=calls['vnode_lookupat'])


def collect(base):
    result={}
    for name in NAMES:
        folder=base/name
        if name in ('md','repeat','ports'):
            row=mount_observation(folder,name)
            if name=='ports':
                check(not any((folder/n).exists() for n in ('usb.pcap','stream.wav')),'ports only')
                result[name]=row
                continue
        else:
            row=guest(folder)
        usb=(folder/'usb.pcap').read_bytes()
        wave=(folder/'stream.wav').read_bytes()
        row.update(usb=packets(usb),frames=pcm(wave),capture_sha=sha256(usb).hexdigest())
        result[name]=row
    return result


def validate(rows):
    check(set(rows)==set(NAMES),'missing run')
    check(len({r['capture_sha'] for k,r in rows.items() if k!='ports'})==5,'duplicate capture')
    check(len({rows[k]['api_sha'] for k in ('md','repeat','ports')})==3,'duplicate root record')
    for k,r in rows.items():
        if k!='ports':
            check(re.fullmatch('[0-9a-f]{64}',r['capture_sha']),'capture digest')
        keys={'mode','frames','usb','capture_sha'}
        if k in ('md','repeat','ports'):
            fields={'mode','samples','counts','mounted','block_ms','lookup','lookupat','api_sha','audio_marks'}
            check(set(r)==(fields if k=='ports' else fields|keys) and
                  r['mode']==k and r['mounted']=='md0s1' and r['samples']>500 and
                  re.fullmatch('[0-9a-f]{64}',r['api_sha']),'APFS boot')
            c=r['counts']
            check(set(c)==set(root.cv.COUNT) and 178<=c['elapsed']<=183 and c['kernel']>500 and
                  c['boot']==11 and c['reads']==c['writes']==c['user']==c['back']==c['svc']==0,
                  'new boot observations')
            check(0<r['block_ms']<120000,'root block sample')
            for key in ('lookup','lookupat'):
                n,a,b=r[key]
                if k=='ports':
                    check(n==a==b==0,'file lookup in ports-only run')
                else:
                    check(n==2 and 0<a<=b<r['block_ms'],'unexpected lookup count or timing')
            if k=='ports':
                check(r['audio_marks']==[0,0],'unexpected USB audio')
                continue
            check(r['audio_marks']==[1,1] and
                  r['usb']==dict(config=1,controls=15,alt0=0,alt1=0,iso=0,set_res_errors=0,
                                 switches=[],span_us=0) and
                  r['frames']==0,'new XNU playback activity or enumeration changed')
            continue
        span=r['usb']['span_us']
        check(set(r)==keys|{'pointers'} and 5800000<span<6200000 and
              r['usb']==dict(config=1,controls=48,alt0=3,alt1=2,iso=5995,set_res_errors=10,
                             switches=[[0,0],[1,0],[0,0],[1,0],[0,5995]],span_us=span),
              'USB control or transfer count')
        check(r['frames'] in (287712,287760),'review new backend frame count')
        q=r['pointers']
        if k=='file':
            check(r['mode']=='file' and q==[],'file-only run')
        else:
            check(r['mode']=='codec' and len(q)==3 and
                  all(type(n)==int and 0<n<192000 for n in q) and
                  all(36000<=b-a<=60000 for a,b in zip([0]+q,q)),'codec motion')


def verify(build=None):
    rows=json.loads((BASE/'sound.log').read_text(encoding='ascii'))
    validate(rows)
    check((BASE/'sound.sha').read_text().splitlines()==[v+'  '+k for k,v in INPUTS.items()],
          'input manifest changed')
    if build:
        check(sha256((build/'sound-relay.elf').read_bytes()).hexdigest()==INPUTS['sound-relay.elf'],
              'relay binary')
        for n in ('sound.cpio','sound.Image'):
            if (build/n).exists():
                check(sha256((build/n).read_bytes()).hexdigest()==INPUTS[n],n)
    print('A1 audio: 5995 USB OUT completions per Linux run, 2 silent ES8388 relays, XNU 0 OUT')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build',type=Path)
    p.add_argument('--collect',type=Path)
    args=p.parse_args()
    if args.collect:
        rows=collect(args.collect)
        print(json.dumps(rows,sort_keys=True,indent=2))
        validate(rows)
    else:
        verify(args.build)
