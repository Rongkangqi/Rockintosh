"""Validate the four-vCPU, 4 GiB A1 display, USB and eMMC experiment."""
from hashlib import sha256
from pathlib import Path
import re
import sys

from handoff import check
from check_smp import fields
import check_panel
import check_menu
import quad_args

BASE=Path(__file__).resolve().parent


def validate_large(text):
    rows=text.splitlines()
    check(len(rows)==43,'large pair length')
    reduced=rows[:3]
    for index in (3,22):
        block=rows[index:index+19]
        check(block[16]=='pages16k=262144','single CPU guest pages')
        reduced.extend(block[:16]+block[17:])
    return check_panel.validate_local('\n'.join(reduced+rows[-2:]))


def validate_menu(text):
    ui,*boot=text.split('\n---\n')
    check(len(boot)==1,'one menu launch')
    check_menu.validate_ui(ui,large=True)
    check(boot[0].splitlines()!=(BASE/'large.log').read_text().splitlines(),'duplicate boot')
    return validate_large(boot[0])


def validate(text):
    # This guest reached APFS, but its HID readiness gate did not open before timeout.
    r=text.splitlines()
    check(len(r)==28 and r[:4]==['offline ok','geometry ok','geometry ok','launch=scripted'],
          'quad start')
    check(re.fullmatch(r'offline=lo stdin=null no_new_privs=1 offset=\d+',r[4]) and
          r[5]=='part=179:8 fs=ext4 exe=local libs=local flags=02600000' and
          re.fullmatch(r'output=DSI-1 size=480x800 guest=480x800 area=0,0,480,800 mode=scripted seat_touch=[01]',r[6]),
          'local disk or geometry')
    check(r[7:10]==['arm_release_ver: g13p0-01eac0, rk_so_ver: 10',
                    'renderer=Mali-G52 device=mali0 egl=1.4 gles=3.2','offscreen_rgb=exact'],
          'Mali setup')
    v=fields(r[10].removeprefix('displayed=DSI-1 '),'refresh_ns flags matched')
    check(r[10].startswith('displayed=DSI-1 ') and 16000000<v['refresh_ns']<17500000 and
          v['matched']==1 and v['flags']==7,'first presentation')
    f=fields(r[11],'full partial uploaded full_equivalent span_ms')
    pixel=fields(r[12],'verified_frames nonblack verified_pixels mismatches')
    n=pixel['verified_frames']
    check(n==pixel['nonblack']==f['full']+f['partial'] and
          0<f['full']<n and 0<f['span_ms']<215000 and pixel['mismatches']==0 and
          pixel['verified_pixels']==n*480*800 and f['full_equivalent']==4*pixel['verified_pixels']
          and 480*800*4*f['full']<f['uploaded']<f['full_equivalent'],'rendered pixels')
    check(r[13]=='reads=65 bytes=257024 completed=65 errors=0 writes=0' and
          re.fullmatch(r'boot=20 kernel=[1-9]\d* user=0 back=0 svc=0 plugin=1 reports=0',r[14]) and
          r[15]=='key=0 pointer=0 driver=0 service=0 finished=1','disk or HID state changed')
    for i,line in enumerate(r[16:20]):
        cpu=fields(line,'cpu high unmask init find irq')
        check(cpu['cpu']==i and cpu['high']>0,'all CPUs executed')
        if not i:
            check(cpu['unmask'] and cpu['init']==cpu['find']==1 and cpu['irq']>0,
                  'primary and APFS')
        else:
            check(not any(cpu[k] for k in ('unmask','init','find','irq')),
                  'secondary state changed')
    pages=re.fullmatch(r'vm_page_bootstrap: (\d+) free pages, (\d+) wired pages',r[21])
    check(pages and sum(map(int,pages.groups()))==262144 and r[20]=='Darwin Kernel Version 27.2.0'
          and r[22:]==['deferred rematching count 0','BSD root: disk1s1',
          'disk1s1 mount-complete volume ramdisk','viewer_exit=124','volatile=removed',
          'cleanup=verified'],'boot labels or exit')
    return n


def collect(out,large=False,menu=False):
    expect='0' if large else '124'
    check((out/'rc').read_text().strip()==expect and not (out/'err').read_bytes(),'session exit')
    rows=(out/'log').read_text(encoding='ascii').splitlines()
    check(len(rows)>3 and re.fullmatch(r'result=\./local\.[A-Za-z0-9]{6}',rows[3]),'temporary path')
    del rows[3]
    if not large and len(rows)==23:
        # Earlier launch saved these same five allowlisted labels while running.
        rows[20:20]=(out/'labels').read_text(encoding='ascii').splitlines()
    text='\n'.join(rows)+'\n'
    if menu:
        check(large and not (out/'ui.err').read_bytes() and
              check_menu.digest(out/'launcher.png')==check_menu.IMAGE,'menu UI')
        text=(out/'ui').read_text(encoding='ascii').rstrip()+'\n---\n'+text
        validate_menu(text)
    elif large: validate_large(text)
    else: validate(text)
    return text


def verify(build=None,inputs=None):
    def digest(data):
        return sha256(data).hexdigest()
    hashes=check_panel.manifest('quad.sha')
    check(set(hashes)==set(('quad.adt quad.args quad-wide.args smp4.bin quad-panel.elf '
                            'index-qemu core-watch.so quad-hid.so').split()),'quad digests')
    check(hashes['smp4.bin']==check_panel.manifest('smp.sha')['smp/smp4.bin'] and
          hashes['quad.args']==digest(quad_args.args()) and
          hashes['quad-wide.args']==digest(quad_args.args(True)),'profile arguments')
    large=check_panel.manifest('large.sha')
    check(large=={'quad-panel.elf':hashes['quad-panel.elf'],
                  'high.adt':check_panel.manifest('high.sha')['high.adt'],
                  'large.args':digest(quad_args.args(quad=False)),
                  'large-wide.args':digest(quad_args.args(True,False))},'single CPU panel inputs')
    hashes.update(large)
    if inputs:
        for name,data in quad_args.generate((inputs/'DeviceTree.raw').read_bytes()).items():
            check(digest(data)==hashes[name],'quad private profile')
    if build:
        for name in ('smp4.bin','quad-panel.elf','quad-hid.so','core-watch.so'):
            if (build/name).exists():
                check(digest((build/name).read_bytes())==hashes[name],'quad binary '+name)
    n=validate((BASE/'quad.log').read_text(encoding='ascii'))
    stats=validate_large((BASE/'large.log').read_text(encoding='ascii'))
    stats.extend(validate_menu((BASE/'large-menu.log').read_text(encoding='ascii')))
    print('4 GiB quad APFS,',n,'pixel checks, HID timeout. Single CPU:',
          sum(s['submitted'] for s in stats),'DSI frames, 20 USB dispatches')


if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1] in ('quad','large','demo-large'):
        print(collect(Path(sys.argv[2]),sys.argv[1]!='quad',sys.argv[1]=='demo-large'),end='')
    else:
        verify()
