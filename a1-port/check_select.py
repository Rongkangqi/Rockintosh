"""Check selection by APFS volume UUID on a sparse A1 GPT disk."""
from pathlib import Path
from hashlib import sha256
from zlib import crc32
import argparse
import json
import re
import struct

import boot_volume as b
import volume
from handoff import check
from check_panel import manifest
from check_smp import fields

BASE=Path(__file__).resolve().parent
OFFSET=b.START//512
LIMIT=OFFSET+b.recovery.SIZE//512


def validate_gpt(front,back,sector):
    check(sector in (512,4096) and len(front)==len(back)==b.MIB,'frame size')
    last=b.DISK_BYTES//sector-1
    n=16384//sector
    check(front[510:512]==b'\x55\xaa' and front[450]==238 and
          struct.unpack_from('<II',front,454)==(1,last),'protective MBR')
    for data,base,here,other,table in (
            (front,0,1,last,2),(back,last+1-b.MIB//sector,last,1,last-n)):
        pos=(here-base)*sector
        header=bytearray(data[pos:pos+92])
        v=struct.unpack(volume.FIELDS,header)
        header[16:20]=bytes(4)
        check(v[:3]==(b'EFI PART',65536,92) and crc32(header)==v[3] and
              v[4:13]==(0,here,other,2+n,last-1-n,volume.DISK,table,128,128),'GPT header')
        start=(table-base)*sector
        raw=data[start:start+16384]
        check(crc32(raw)==v[-1] and not any(raw[256:]),'partition table CRC')
        if base==0:
            primary=raw
        else:
            check(primary==raw,'GPT tables differ')
        for i,(id1,id2,off,size) in enumerate(((b.HFS,b.TEST,b.MIB,30*b.MIB),
                                               (volume.APFS,volume.PART,b.START,b.recovery.SIZE))):
            kind,part,first,end,flags=struct.unpack_from('<16s16sQQQ',raw,i*128)
            check(kind==id1 and part==id2 and flags==0 and first*sector==off and
                  (end+1-first)*sector==size and 2+n<=first<=end<last-n,'partition bounds')


# Recheck the two media geometries and the two negative controls.
CASES=[('match',0),('match',1),('absent',1),('resource',1)]


def validate_run(report,reads,kind,extra):
    rows=report.splitlines()
    check(len(rows)==8 and rows[1]=='media=179:8 ext4=1 direct=1 readonly=1' and
          rows[-2:]==['status=124 regions=4 inputs=verified','cleanup=verified'],'file lifecycle')
    m=re.fullmatch(rf'selector={kind} sector=4096 extra={extra} bytes=34359738368 allocated512=(\d+)',rows[0])
    check(m and 0<int(m[1])<=1048576,'sparse image')
    io=fields(rows[2],'reads bytes high writes done errors bad')
    dev=fields(rows[3],'drives rw paired other')
    obs=fields(rows[4],'end ms samples failed find vfs block root el0 back svc')
    good=kind=='match'
    name=f'disk{extra+1}s1' if good else 'none'
    prop=int(kind!='resource')
    check(rows[5]==f'darwin=1 pages=262144 resource={1-prop} property={prop} '
          f'containers={1+good} devices={int(good)} roots={int(good)} name={name} '
          f'mounts={int(good)} same={int(good)} fatal=0','boot selection and mount')
    check(obs['end']==obs['find']==1 and 97000<obs['ms']<104000 and obs['samples']>=500 and
          obs['vfs']==int(good) and (obs['block']>0)==good and
          not any(obs[k] for k in ('failed','root','el0','back','svc')),'root progress')
    per_drive={}
    check(isinstance(reads,list) and len(reads)==io['reads'] and len(reads)<512,'read count')
    for r in reads:
        check(isinstance(r,list) and len(r)==3 and all(type(x)==int for x in r),'trace syntax')
        disk,sec,length=r
        check(1<=disk<=extra+1 and sec>=0 and 0<length<=256 and sec+length<=b.DISK_BYTES//512,
              'read request')
        per_drive.setdefault(disk,[]).append((sec,length))
    check(dev['drives']==len(per_drive)==1+extra and
          dev['rw']==dev['paired']==io['reads']==io['done']-dev['other'] and
          dev['other']==extra and io['errors']==io['bad']==io['writes']==0 and
          io['bytes']==sum(512*r[2] for r in reads),'I/O or extra command')
    ids=[d for d,ops in per_drive.items() if any(sec>=OFFSET for sec,_ in ops)]
    check(len(ids)==1,'high offset target')
    target=per_drive.pop(ids[0])
    check(all(sec+length<=131072 for ops in per_drive.values() for sec,length in ops),'blank disk')
    check(target[:3]==[(0,8),(8,8),(16,32)] and
          all(sec%8==length%8==0 for sec,length in target),'4 KiB GPT requests')
    upper=[(sec,n) for sec,n in target if sec>=OFFSET]
    check(len(upper)==io['high'] and len(upper)==(54 if good else 26) and upper[0]==(OFFSET,8)
          and all(sec+n<=LIMIT for sec,n in upper),'APFS range')
    return target


def validate(data):
    check(isinstance(data,list) and len(data)==len(CASES),'four runs')
    result=[]
    for row,(kind,extra) in zip(data,CASES):
        check(set(row)=={'report','reads'},'unexpected run fields')
        result.append(validate_run(row['report'],row['reads'],kind,extra))
    check(result[0]==result[1] and result[2]==result[3] and
          result[0][:len(result[2])]==result[2],'primary disk traces')
    return result


def collect(paths):
    data=[]
    for path in paths:
        reads=[]
        for line in (path/'reads').read_text(encoding='ascii').splitlines():
            check(re.fullmatch(r'[12] [0-9]+ [0-9]+',line),'read record')
            reads.append(list(map(int,line.split())))
        data.append({'report':(path/'report').read_text(encoding='ascii').rstrip('\n'),'reads':reads})
    validate(data)
    return json.dumps(data,separators=(',',':'))+'\n'


def validate_session(r,i,end=0):
    import check_mali
    import check_panel
    check(i in (0,1) and len(r)==21,'session index or length')
    mode,w,h,area=[('scripted',480,800,'0,0,480,800'),
                   ('plain',1280,720,'0,265,480,270')][i]
    offset=re.fullmatch(r'offline=lo stdin=null no_new_privs=1 offset=(\d+)',r[1])
    check(r[0]=='launch='+mode and offset and int(offset[1])>=end and
          r[2]=='part=179:8 fs=ext4 exe=local libs=local flags=02600000','session source')
    check(re.fullmatch(f'output=DSI-1 size=480x800 guest={w}x{h} area={area} mode=scripted seat_touch=[01]',r[3])
          and r[8]==check_panel.READY and r[11]=='keyboard mode=scripted acknowledged=2 active=0',
          'display and input readiness')
    first=re.fullmatch(r'displayed=DSI-1 refresh_ns=(\d+) flags=7 matched=1',r[7])
    check(first and 16000000<int(first[1])<17500000,'target')
    drives=fields(r[13],'drives read_completions')
    io=fields(r[14],'reads bytes completed errors writes')
    check(drives['drives']==1+i and drives['read_completions']==io['reads']==65+7*i
          and io['bytes']==257024+4608*i and io['completed']==io['reads']+i and
          io['errors']==io['writes']==0,'local media')
    events=fields(r[15],'boot kernel user back svc plugin reports')
    check(events['boot']==11 and events['kernel'] and events['plugin']==1 and
          events['reports']>=5 and events['user']==events['back']==events['svc']==0,
          'EL0 or USB changed')
    check(r[16:19]==[check_panel.DISPATCH,'pages16k=262144',f'property=UUID extra={i}'],
          'dispatch and selection')
    stop=re.fullmatch(rf'darwin=27\.2\.0 root=disk{i+1}s1 mounted=ramdisk panic=0 elapsed=(\d+)',r[19])
    check(stop and 0<int(stop[1])<=215 and r[20]=='volatile=removed','root number')
    end=int(offset[1])+int(stop[1])
    return check_mali.panel_figures(r[3:13],w,h,int(stop[1]))['submitted'],end


def validate_menu(text):
    import check_local
    import check_menu
    ui,boot=text.split('\n---\n')
    check_menu.validate_ui(ui,large=True,by_volume=True)
    rows=boot.splitlines()
    check(len(rows)==47 and rows[:3]==check_local.HEADER+['geometry ok'] and
          rows[-2:]==check_local.FOOTER,'menu sessions')
    total=0
    end=0
    for i in range(2):
        frames,end=validate_session(rows[3+21*i:24+21*i],i,end)
        total+=frames
    return total


def collect_menu(path):
    import check_menu
    check((path/'rc').read_text().strip()=='0' and not (path/'err').read_bytes() and
          not (path/'ui.err').read_bytes() and
          check_menu.digest(path/'launcher.png')==check_menu.IMAGE,'local session state')
    rows=(path/'log').read_text(encoding='ascii').splitlines()
    check(len(rows)>3 and re.fullmatch(r'result=\./local\.[A-Za-z0-9]{6}',rows[3]),'private directory')
    del rows[3]
    result=(path/'ui').read_text(encoding='ascii').rstrip('\n')+'\n---\n'+'\n'.join(rows)+'\n'
    validate_menu(result)
    return result


def verify(build=None,inputs=None):
    main=manifest('select.sha')
    panel=manifest('select-panel.sha')
    check(panel.keys()==set('select.bin select-panel.elf panel.args wide.args match.adt'.split()) and
          panel['select.bin']==main['select.bin'] and panel['match.adt']==main['select/match.adt'],
          'panel and headless inputs')
    known=manifest('disk.sha')
    common=set('volume/input-qemu volume/msi.bin guest/KernelCache.raw recovery/restore.img '
               'storage/empty.img usb-run/libfdt.so.1 usb-run/libnettle.so.8 root.so'.split())
    generated={f'select/{n}.{ext}' for n in b.SELECTORS for ext in ('adt','args')}
    for sector in (512,4096):
        front,back=b.frame(sector)
        validate_gpt(front,back,sector)
        for label,blob in [('front',front),('back',back)]:
            name=f'select/{label}.{sector}'
            generated.add(name)
            check(sha256(blob).hexdigest()==main[name],'GPT image')
    check(main.keys()==common|generated|{'select.bin'} and all(main[k]==known[k] for k in common),
          'runtime digests')
    if inputs and (inputs/'restore.img').exists():
        for name,data in b.generate(inputs).items():
            want=panel[name] if name in panel else main['select/'+name]
            check(sha256(data).hexdigest()==want,'volume selection '+name)
    if build:
        for name in ('select.bin','select-panel.elf'):
            if name.endswith('.elf') and not (build/name).is_file():
                continue
            check(sha256((build/name).read_bytes()).hexdigest()==panel[name],name)
    validate(json.loads((BASE/'select.log').read_text(encoding='ascii')))
    n=validate_menu((BASE/'select-menu.log').read_text(encoding='ascii'))
    print(f'A1 APFS UUID, disk1s1 and disk2s1 on sparse 32 GiB media, two controls, {n} panel frames')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--collect',nargs=4,type=Path)
    mode.add_argument('--menu',type=Path)
    args=p.parse_args()
    if args.collect:
        print(collect(args.collect),end='')
    elif args.menu:
        print(collect_menu(args.menu),end='')
    else:
        verify()
