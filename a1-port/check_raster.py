"""Check the A1 RGA, generated NV12 previews and XNU evidence separately."""
from hashlib import sha256
from pathlib import Path
import re
import argparse

from check_smp import fields
from check_panel import manifest, DISPATCH
from handoff import check
import check_local

BASE=Path(__file__).resolve().parent
API='rga_api version 1.10.1_[0]'
CASES=(('xrgb','480x800',480,800),('xrgb','1280x720',1280,270),
       ('nv12','1280x720',1344,270),('nv12','1920x1080',1920,270))


def display(rows):
    m=re.fullmatch(r'displayed=DSI-1 refresh_ns=(\d+) flags=7 matched=1',rows[1])
    check(rows[0]==API and m and 16000000<int(m[1])<17500000,'presentation')


def validate_bars(rows):
    check(len(rows)==22 and rows[-1]=='tainted=0','standalone length')
    for k in (0,6):
        check(rows[k]==f'trial={1+k//6}' and rows[k+5]=='rga_sync=32 query=2 errors=0',
              'device count')
        for row,(fmt,size,stride,h) in zip(rows[k+1:k+5],CASES):
            head=f'input={fmt} size={size} stride={stride} output=480x{h} '
            check(row.startswith(head),'raster geometry')
            f=fields(row[len(head):],'frames pixels peak bad')
            check(f['frames']==8 and f['pixels']==8*8*54*(h-5)
                  and f['peak']<=(4 if fmt=='nv12' else 1) and f['bad']==0,'color blocks')
    check(rows[12:15]==['layout=7 payload=8 stream=0','input=absent power=0 stream=0',
                        'probe_exit=3'],'no physical signal expected in this record')
    for i,(_,size,stride,_) in zip((15,18),CASES[2:]):
        display(rows[i:i+2])
        check(rows[i+2]==f'source=pattern size={size} stride={stride} submitted=8 '
              'presented=8 matched=8 discarded=0 pending=0','generated source')


def validate_boot(rows):
    check(len(rows)==37 and rows[2]=='geometry ok','boot length')
    reduced=rows[:2]
    counts=[]
    for wide,i in enumerate((3,19)):
        b=rows[i:i+16]
        display(b[4:6])
        head='device=rga heap=system '
        check(b[7].startswith(head) and b[12]==DISPATCH and b[13]=='pages16k=262144',
              'raster, USB or RAM')
        f=fields(b[7][len(head):],'blits verified flat edges margins lit')
        n=f['blits']
        area=n*480*(270 if wide else 800)
        check(n>=2 and f['verified']==n and 0<f['lit']<=area and
              f['margins']==n*480*800-area and f['flat']+f['edges']==area and
              (0<f['edges']<area//10 if wide else f['edges']==0),'pixel accounting')
        check(b[9].startswith(f'submitted={n} presented={n} matched={n} discarded=0 '),
              'blit and presentation count')
        reduced.extend(b[:4]+b[5:7]+b[8:12]+b[14:])
        counts.append(n)
    check_local.validate('\n'.join(reduced+rows[-2:]),second_wide=True,usb=True)
    return counts


def validate(text):
    parts=text.split('\n---\n')
    check(len(parts)==2,'standalone and boot sections')
    validate_bars(parts[0].splitlines())
    return validate_boot(parts[1].splitlines())


def collect(folder):
    check((folder/'rc').read_text().strip()=='0' and not (folder/'err').read_bytes(),'runner')
    rows=(folder/'log').read_text(encoding='ascii').splitlines()
    check(len(rows)==38 and re.fullmatch(r'result=\./local\.[A-Za-z0-9]{6}',rows[3]),'scratch')
    del rows[3]
    raw=(folder/'standalone').read_text(encoding='ascii').rstrip('\n')
    result=raw+'\n---\n'+'\n'.join(rows)+'\n'
    validate(result)
    return result


def verify(build=None):
    hashes=manifest('raster.sha')
    shared=manifest('large.sha')
    check(set(hashes)=={'high.adt','large.args','large-wide.args','raster-panel.elf'} and
          all(hashes[k]==v for k,v in shared.items() if not k.endswith('.elf')),'large inputs')
    script=(BASE/'run-raster.sh').read_text()
    for name in ('raster-test.elf','rx-view.elf'):
        match=re.findall(r'sha256sum '+re.escape(name)+r" \| cut -d' ' -f1\)"+'" = ([a-f0-9]{64})',script)
        check(len(match)==1,'executable digest')
        hashes[name]=match[0]
    if build and any((build/n).exists() for n in hashes if n.endswith('.elf')):
        for name,h in hashes.items():
            if name.endswith('.elf'):
                check(sha256((build/name).read_bytes()).hexdigest()==h,name)
    counts=validate((BASE/'raster.log').read_text(encoding='ascii'))
    print(f'RGA 64 test blits, 16 DSI pattern frames, {sum(counts)} XNU frames, no HDMI signal or EL0')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',type=Path)
    a=p.parse_args()
    if a.collect:
        print(collect(a.collect),end='')
    else:
        verify()
