"""Check two local A1 starts from one installation, then a stock boot."""
import argparse
import re
from hashlib import sha256
from pathlib import Path

import check_select
from check_panel import manifest
from check_restart import MARKERS
from handoff import check

BASE=Path(__file__).resolve().parent
PREVIEW='10e3c1eb380e678807a06938a6742dc97e610728416a2d9542e55d9ad85335fa'
RETURN='bab0fb8085e9eadd17b23edefb05a674ba46b5a76cd111de9c784335ecb6577a'
POST='same_board=1 distinct=1 base_init=1 idle=1 dsi=1 next='


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def display(line):
    m=re.fullmatch(r'displayed=DSI-1 refresh_ns=(\d+) flags=7 matched=1',line)
    check(m and 16_000_000<int(m[1])<17_500_000,'presentation feedback')


def countdown(rows,mode):
    check(mode in ('selftest','fallback') and len(rows)==3,'timed selection')
    display(rows[0])
    elapsed=re.fullmatch(r'countdown=12 touched=0 expired=1 elapsed_ms=(\d+)',rows[1])
    check(elapsed and 12000<=int(elapsed[1])<13000,'menu expiration')
    choice=1 if mode=='selftest' else 2
    check(rows[2]==f'menu mode={mode} shown=12 matched=12 dropped=0 action={choice}',
          'wrong default or presentation count')


def validate(raw):
    sections=raw.rstrip('\n').split('\n---\n')
    check(len(sections)==4,'return, two XNU trials and a stock boot')
    countdown(sections[0].splitlines(),'fallback')
    result=[]
    for slot in (1,2):
        rows=sections[slot].splitlines()
        check(rows[:7]==MARKERS[:5]+[f'A1-CYCLE-DISARMED {slot}',f'A1-CYCLE-PASS {slot}'],
              'console milestones')
        rows=rows[7:]
        check(len(rows)==(37 if slot==1 else 36),'boot report length')
        info=re.fullmatch(rf'slot={slot} route=selftest entry=(\d+) boot=changed board=same hook=removed',rows[0])
        menu=re.fullmatch(r'menu_at=(\d+)',rows[3])
        check(info and menu and rows[1:3]==['offline ok','geometry ok'],'init checks')
        entry,start=int(info[1]),int(menu[1])
        check(0<=entry<120 and entry<=start<=entry+95,'menu start')
        countdown(rows[4:7],'selftest')
        frames,session_end=check_select.validate_session(rows[7:28],slot-1,start+12)
        display(rows[28])
        check(rows[29:31]==['menu mode=prepare shown=1 matched=1 dropped=0 action=-1',
                            'integrity=verified'],'preparation feedback or file changes')
        display(rows[31])
        check(rows[32]=='menu mode=passed shown=1 matched=1 dropped=0 action=-1','summary screen')
        check(rows[33]==('stage=retained next=2' if slot==1 else 'stage=removed'),'lifetime')
        done=re.fullmatch(r'exit=0 end=(\d+)',rows[34])
        check(done and session_end<int(done[1])<entry+360,'end time')
        if slot==1:
            inc=re.fullmatch('step=([0-9]+)',rows[35])
            check(inc and session_end<=int(inc[1])<=int(done[1]),'guest clock did not advance')
        check(rows[-1]==POST+('2' if slot==1 else '0'),'post-boot audit')
        result.append((frames,int(done[1])))
    control=sections[3].splitlines()
    check(control[:5]==MARKERS[:5] and len(control)==6 and control[-1]==POST+'0',
          'stock boot or hook still present')
    return result


def collect(root):
    def read(folder,name):
        return (folder/name).read_text(encoding='ascii').rstrip('\n')
    fallback=root/'fallback'
    check(digest(fallback/'launcher.png')==RETURN and not (fallback/'err').read_bytes(),'return UI')
    groups=[read(fallback,'ui')]
    for i in range(1,4):
        folder=root/str(i)
        group=[read(folder,'markers')]
        if i<3:
            check(digest(folder/'launcher.png')==PREVIEW and not (folder/'err').read_bytes()
                  and read(folder,'rc')=='0','boot files')
            log=read(folder,'log')
            lines=log.splitlines()
            check(read(folder,'session')=='\n'.join(lines[8:28]) and
                  read(folder,'progress')=='\n'.join(lines[28:30]),'overlapping records')
            group.append(log)
        group.append(read(folder,'post'))
        groups.append('\n'.join(group))
    data='\n---\n'.join(groups)+'\n'
    validate(data)
    return data


def verify(build=None):
    files=manifest('cycle.sha')
    check(set(files)=={'cycle-init.sh','cycle-control.sh','cycle.elf'},'cycle files')
    for name in ['cycle-init.sh','cycle-control.sh']:
        check(files[name]==digest(BASE/name),'changed '+name)
    if build and (build/'cycle.elf').is_file():
        check(files['cycle.elf']==digest(build/'cycle.elf'),'menu binary')
    check(digest(BASE/'Startup.png')==PREVIEW,'countdown preview')
    result=validate((BASE/'cycle.log').read_text(encoding='ascii'))
    print('A1, two eMMC menu boots from one staging, frames',
          result[0][0],result[1][0],'then stock Buildroot. No guest EL0.')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',type=Path)
    p.add_argument('--build',type=Path)
    args=p.parse_args()
    if args.collect:
        print(collect(args.collect),end='')
    else:
        verify(args.build)
