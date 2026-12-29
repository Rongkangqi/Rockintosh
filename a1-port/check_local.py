"""Validate the redacted two-start record. No guest data or device IDs are exported."""
import argparse
from hashlib import sha256
from pathlib import Path
import re

from handoff import check
from check_network import INPUT

BASE=Path(__file__).resolve().parent
HEADER=['offline ok','geometry ok']
FOOTER=['integrity=verified','cleanup=verified']


def validate(text,*,second_wide=False,usb=False):
    rows=text.splitlines()
    check(len(rows)==28 and rows[:2]==HEADER and rows[-2:]==FOOTER,'complete two-start record')
    last=0
    for i,name in enumerate(('scripted','plain')):
        block=rows[2+12*i:14+12*i]
        check(block[0]=='launch='+name and block[11]=='volatile=removed','session boundary')
        def fields(idx,pattern):
            m=re.fullmatch(pattern,block[idx])
            check(m,'unexpected '+name+' record at '+str(idx))
            return [int(g) for g in m.groups()]
        offset,=fields(1,r'offline=lo stdin=null no_new_privs=1 offset=(\d+)')
        check(offset>=last,'sessions overlap')
        flags,=fields(2,r'part=179:8 fs=ext4 exe=local libs=local flags=([0-7]+)')
        check(int(str(flags),8)&0o200003==0o200000,'require direct read only')
        geometry='1280x720 area=0,265,480,270' if second_wide and i==1 else '480x800 area=0,0,480,800'
        fields(3,r'output=DSI-1 size=480x800 guest='+geometry+r' mode=scripted seat_touch=[01]')
        refresh,=fields(4,r'displayed=DSI-1 refresh_ns=(\d+) flags=\d+ matched=1')
        check(16_000_000<refresh<17_500_000,'panel refresh')
        ready='root mounted, USB HID opened=2, monitor connected' if usb else 'root mounted, monitor connected'
        check(block[5:7]==[ready,'keyboard mode=scripted acknowledged=2 active=0'],
              'monitor and keyboard')
        a,b,c,d=fields(7,r'submitted=(\d+) presented=(\d+) matched=(\d+) discarded=(\d+) contacts=1 acknowledged=3')
        check(a==b+d and b==c and b>0,'presentation feedback')
        check(block[8]=='reads=65 bytes=257024 completed=65 errors=0 writes=0','disk activity')
        kernel,plugin,reports=fields(9,r'boot=11 kernel=(\d+) user=0 back=0 svc=0 plugin=(\d+) reports=(\d+)')
        if usb:
            check(kernel>0 and plugin==1 and reports>=5,'USB observer')
        else:
            check(kernel>0 and (plugin,reports)==((1,5) if i==0 else (0,0)),'probe and control')
        duration,=fields(10,r'darwin=27\.2\.0 root=disk1s1 mounted=ramdisk panic=0 elapsed=(\d+)')
        check(0<duration<165,'bounded run')
        last=offset+duration


def collect(raw):
    check((raw/'rc').read_text().strip()=='0' and not (raw/'err').read_bytes(),'runner failed')
    rows=(raw/'log').read_text(encoding='ascii').splitlines()
    check(len(rows)==29 and re.fullmatch(r'result=\./local\.[A-Za-z0-9]{6}',rows[2]),'private output path')
    del rows[2]
    text='\n'.join(rows)+'\n'
    validate(text)
    return text


def verify(build=None,inputs=None):
    validate((BASE/'local.log').read_text(encoding='ascii'))
    hashes={}
    for line in (BASE/'local.sha').read_text().splitlines():
        h,n=line.split('  ')
        check(n not in hashes and re.fullmatch('[0-9a-f]{64}',h),'manifest')
        hashes[n]=h
    check(set(hashes)=={'input-qemu','msi.adt','msi.bin','msi.args','root.img','KernelCache.raw',
                         'local.elf','offline.elf','local-session.sh','libnettle.so.8','libfdt.so.1','hid.so'},
          'local file set')
    check(hashes['input-qemu']==INPUT and hashes['root.img']==
          '4fbcfe0b8c4b556617eb7a573d3ec277f70ec4f6395e9cb06b78a7e2fe7b133b','runtime inputs')
    def file(root,n):
        check(sha256((root/n).read_bytes()).hexdigest()==hashes[n],n)
    file(BASE,'local-session.sh')
    if build:
        for n in ('offline.elf','msi.bin'): file(build,n)
        if (build/'local.elf').is_file(): file(build,'local.elf')
    if inputs: file(inputs,'KernelCache.raw')
    print('Two eMMC sessions: offline, read-only APFS, DSI, scripted input, HID probe and control OK')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',type=Path)
    args=p.parse_args()
    if args.collect: print(collect(args.collect),end='')
    else: verify()
