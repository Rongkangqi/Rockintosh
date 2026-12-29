"""Verify two A1 hardware presentations against pixel, storage and input records."""
import argparse
from hashlib import sha256
from pathlib import Path
import re

import check_local
import gpu_args
from handoff import check

BASE=Path(__file__).resolve().parent


def figures(block,sw,sh):
    duration=re.fullmatch(r'darwin=27\.2\.0 root=disk1s1 mounted=ramdisk panic=0 elapsed=(\d+)',block[15])
    check(duration,'GPU duration')
    return panel_figures(block[3:13],sw,sh,int(duration[1]))


def panel_figures(block,sw,sh,duration):
    check(len(block)==10,'panel record length')
    check(block[1]=='arm_release_ver: g13p0-01eac0, rk_so_ver: 10','board driver release')
    check(block[2]=='renderer=Mali-G52 device=mali0 egl=1.4 gles=3.2','host GPU')
    check(block[3]=='offscreen_rgb=exact','channel calibration')
    def fields(n,fmt):
        m=re.fullmatch(fmt,block[n])
        check(m,'GPU totals or pixel comparison')
        return tuple(map(int,m.groups()))
    a,b,actual,equiv,span=fields(6,r'full=(\d+) partial=(\d+) uploaded=(\d+) full_equivalent=(\d+) span_ms=(\d+)')
    screened,visible,pixels=fields(7,r'verified_frames=(\d+) nonblack=(\d+) verified_pixels=(\d+) mismatches=0')
    sent,shown,matched=fields(9,r'submitted=(\d+) presented=(\d+) matched=(\d+) discarded=0 contacts=1 acknowledged=3')
    check(0<span<=(duration+1)*1000 and a>0 and b>0,'partial frames or time')
    check(a+b==sent==screened==shown==matched and 2<=visible<=screened and
          pixels==480*800*sent,'all frames verified')
    check(equiv==sent*sw*sh*4 and a*sw*sh*4+b*4<=actual<=equiv-b*4 and actual%4==0,
          'source rectangle accounting')
    return dict(submitted=sent,pixels=pixels,uploaded=actual,full_bytes=equiv)


def validate(text):
    rows=text.splitlines()
    check(len(rows)==39 and rows[:3]==check_local.HEADER+['geometry ok'] and rows[-2:]==check_local.FOOTER,
          'GPU run pair')
    common=rows[:2]
    report=[]
    for i,shape in enumerate(((480,800),(1280,720))):
        block=rows[3+17*i:20+17*i]
        report.append(figures(block,*shape))
        common.extend(block[:4]+block[7:9]+block[11:])
    # Validate the actual layout of both windows, plus FD access, timing, QMP,
    # APFS, exceptions, probe coverage, process separation and cleanup.
    check_local.validate('\n'.join(common+rows[-2:]),second_wide=True)
    return report


def collect(raw):
    check((raw/'rc').read_text().strip()=='0' and not (raw/'err').read_bytes(),'runner failed')
    rows=(raw/'log').read_text(encoding='ascii').splitlines()
    check(len(rows)==40 and re.fullmatch(r'result=\./local\.[A-Za-z0-9]{6}',rows[3]),'output path')
    del rows[3]
    result='\n'.join(rows)+'\n'
    validate(result)
    return result


def verify(build=None):
    report=validate((BASE/'mali.log').read_text(encoding='ascii'))
    cpu=(BASE/'cpu-recheck.log').read_text(encoding='ascii')
    check_local.validate(cpu)
    check(cpu!=(BASE/'local.log').read_text(encoding='ascii'),'CPU retest must be independent')
    hashes={}
    for line in (BASE/'gpu.sha').read_text(encoding='ascii').splitlines():
        digest,entry=line.split('  ')
        check(entry not in hashes and re.fullmatch('[0-9a-f]{64}',digest),'viewer manifest')
        hashes[entry]=digest
    check(set(hashes)=={'gpu.elf','wide-msi.args'},'GPU files')
    check(sha256(gpu_args.generate()).hexdigest()==hashes['wide-msi.args'],'wide video profile')
    if build and (build/'gpu.elf').is_file():
        check(sha256((build/'gpu.elf').read_bytes()).hexdigest()==hashes['gpu.elf'],'Mali viewer')
    print('A1 Mali-G52: portrait and scaled widescreen verified,',
          sum(t['submitted'] for t in report),'presented frames,',sum(t['pixels'] for t in report),'compared pixels')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',type=Path)
    args=p.parse_args()
    if args.collect: print(collect(args.collect),end='')
    else: verify()
