"""Verify local menu navigation and the two independent eMMC sessions it launched."""
import argparse
from hashlib import sha256
from pathlib import Path
import re

from handoff import check
import check_panel

BASE=Path(__file__).resolve().parent
BINARIES={'menu.elf':'41395979234fec22fd2ee83a8cbf4a777bbe43b9f7cfcb33137f8c7e891b40dc',
          'key-panel.elf':'3ac80728bf6bcb10af2caeec83e83c0151e5b08d3a9014c8c97e913a0557ad62'}
IMAGE='6134835f0937442f67f02192556fe388d72507631b2ce94d9a63b0c5b9858097'


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def validate_ui(ui,*,large=False,by_volume=False):
    rows=ui.splitlines()
    steps=[('tour',3,2),('demo',2,1),('prepare',1,-1),('passed',1,-1)]
    if large:
        check(len(rows)==7 and rows[2]==('profile=select' if by_volume else 'profile=large'),
              'explicit 4 GiB selection')
        del rows[2]
        steps=steps[1:]
    check(len(rows)==2*len(steps),'menu steps')
    for i,(mode,n,act) in enumerate(steps):
        m=re.fullmatch(r'displayed=DSI-1 refresh_ns=(\d+) flags=7 matched=1',rows[i*2])
        check(m and 16000000<int(m[1])<17500000,'menu presentation')
        check(rows[i*2+1]==f'menu mode={mode} shown={n} matched={n} dropped=0 action={act}',
              'menu order, presentation or outcome')


def validate(ui,boot):
    validate_ui(ui)
    check(boot.splitlines()!=(BASE/'panel-local.log').read_text().splitlines(),'old session')
    return check_panel.validate_local(boot)


def collect(tour,demo):
    for path in (tour,demo):
        check(not (path/'ui.err').read_bytes(),'menu stderr')
        check(digest(path/'launcher.png')==IMAGE,'unexpected menu pixels')
    ui=''.join((p/'ui').read_text(encoding='ascii') for p in (tour,demo))
    boot=check_panel.collect_local(demo)
    validate(ui,boot)
    return ui,boot


def verify(build=None):
    files=BINARIES | {name:digest(BASE/name) for name in
                      ['key-panel.sha','local.sha','local-session.sh','run-local.sh','run-menu.sh']}
    check(check_panel.manifest('menu.sha')==files,'menu manifest')
    expected=check_panel.manifest('usb-panel.sha') | {'usb-panel.elf':BINARIES['key-panel.elf']}
    check(check_panel.manifest('key-panel.sha')==expected,'eMMC menu profile')
    if build:
        for name,h in BINARIES.items():
            if (build/name).exists():
                check(digest(build/name)==h,'menu binary '+name)
    check(digest(BASE/'Launcher.png')==IMAGE,'menu preview')
    data=validate(*[(BASE/name).read_text(encoding='ascii') for name in ('menu.log','menu-boot.log')])
    print('DSI launcher tour and demo,',sum(b['submitted'] for b in data),
          'guest frames, 10 synthetic USB dispatches, no XNU EL0')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build',type=Path)
    p.add_argument('--collect',type=Path,nargs=2,metavar=('TOUR','DEMO'))
    args=p.parse_args()
    if args.collect:
        print(''.join(collect(*args.collect)),end='')
    else:
        verify(args.build)
