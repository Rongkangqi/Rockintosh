"""Match the A1 16 KiB control against the private-volume inventory and QEMU."""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path

from handoff import check
import runtime_layout as layout

BASE=Path(__file__).resolve().parent
CONTROL='aa0669968ea3ccbafdb6f14fc64d8fafeb7d757f16ea4b3b031509d1ea9d7c2e'
PLAN='3e9bbd022fa4b5718d21bb3121081ea8e7c02287975267182253e4b0f9f07844'
RECORD='538b2773b77bd90590c51a66d8912d1fef41f98d9d05e45923c882f3c550048a'


def expected(data):
    layout.validate(data)
    lines=['PAGES granule=16384 spaces=8 asid_bits=16']
    totals=Counter()
    for no,order in enumerate(([1,2,3,4,5,6,7,8],[5,8,3,6,1,4,7,2]),1):
        for index in order:
            r=data['profiles'][index-1]
            pages=r['pages']
            groups=Counter()
            for role,n,reps in r['runs']:
                groups[role]+=reps
            guard=sum(groups.values())
            attempts=groups['ro']+groups['rx']
            jumps=groups['ro']+groups['rw']
            amount=sum(pages.values())
            totals.update(read=amount,run=pages['rx'],atomic=pages['rw'],
                          guard=guard,write_denied=attempts,execute_denied=jumps,svc=1)
            lines.append(f"PAGES pass={no} id={index} read={amount} run={pages['rx']} atomic={pages['rw']} "
                         f"guard={guard} write_denied={attempts} execute_denied={jumps}")
    data_faults=totals['guard']+totals['write_denied']
    code_faults=totals['execute_denied']
    svc=totals['svc']
    count=data_faults+code_faults+svc
    lines.extend(['PAGES done=16',
                  f'boot=1 kernel=0 user={count} back={count} svc={svc} data={data_faults} code={code_faults}',
                  'status=0 integrity=verified'])
    return lines,totals


def validate(text,data):
    lines,totals=expected(data)
    check(text.splitlines()==lines,'wrong workload order, page totals, trap evidence or exit status')
    return totals


def collect(raw,data):
    def read(k):
        return (raw/k).read_text(encoding='ascii')
    lines=read('serial').splitlines()+read('counts').splitlines()
    lines.append('status='+read('status').strip()+' integrity='+read('integrity').strip())
    text='\n'.join(lines)+'\n'
    validate(text,data)
    return text


def verify(build=None,image=None,tool='7z'):
    data=layout.load()
    check(sha256(layout.encode(data).encode('ascii')).hexdigest()==RECORD,'inventory identity')
    check(sha256(layout.workload(data)).hexdigest()==PLAN,'page histogram')
    head=(BASE/'sched.sha').read_text().splitlines()[:3]
    check((BASE/'pages.sha').read_text().splitlines()==head+[
          CONTROL+'  pages.bin',PLAN+'  user-pages.bin'],'workload inputs')
    if image:
        check(layout.collect(image,tool)==data,'volume does not reproduce metadata')
    if build:
        for name,want in [('pages.bin',CONTROL),('user-pages.bin',PLAN)]:
            check(sha256((build/name).read_bytes()).hexdigest()==want,name)
    t=validate((BASE/'pages.log').read_text(encoding='ascii'),data)
    print('A1 16 KiB control: 8 spaces, 2 passes,',t['read'],'page visits,',
          t['svc'],'synthetic SVCs, no Apple program executed')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect',type=Path)
    p.add_argument('--build',type=Path)
    p.add_argument('--image',type=Path)
    p.add_argument('--tool',default='7z')
    a=p.parse_args()
    if a.collect: print(collect(a.collect,layout.load()),end='')
    else: verify(a.build,a.image,a.tool)
