"""Cross-check timing, disk, core, GIC, and aggregate exception observations."""
from pathlib import Path
import re
import sys

from handoff import check
from check_cores import EVENTS,TIMER
from core_points import CALLS
from check_smp import fields,BOOT,ROOT

BASE=Path(__file__).resolve().parent
ORDER=(('timers','ic2'),('2','wall'),('2','ic5'),('2','ic2'),('4','ic2'))


def validate(text):
    lines=iter(text.splitlines())
    def take():
        s=next(lines,None)
        check(s is not None,'truncated timing data')
        return s
    result=[]
    for profile,mode in ORDER:
        control=profile=='timers'
        n=4 if control else int(profile)
        stop=45 if control else 210
        mounted=not control and mode=='ic2'
        check(take()==f'cpus={profile} tcg=single' and take()==f'time={mode}' and
              take()=='index=2 timeout=124','time profile')
        if control:
            check(take()==TIMER,'timer test')
        else:
            boot=[take() for _ in BOOT]
            check(boot==BOOT or boot==[BOOT[0],BOOT[3],BOOT[1],BOOT[2]],'PSCI or PCI labels')
            if mounted:
                check([take(),take()]==ROOT,'APFS labels')
        t=fields(take(),'sec el2 el1 el0 svc reads bytes done errors writes')
        check(stop<=t['sec']<=stop+2 and not any(t[k] for k in ('el0','svc','errors','writes')),
              'run time or unexpected guest change')
        disk=(65,257024) if mounted else (11,38400) if mode=='ic5' else (0,0)
        check((t['reads'],t['bytes'])==disk and t['done']==t['reads'],'disk accounting')
        cpus=[fields(take(),'cpu irq hvc smc') for _ in range(n)]
        check(take()=='errors=0','GIC errors')
        gic=[fields(take(),'cpu generated pending raised ack eoi spurious fiq') for _ in range(n)]
        exc=[{} for _ in range(n)]
        while True:
            line=take()
            if line=='unparsed=0': break
            v=fields(line,'cpu exception count last')
            i,num=v['cpu'],v['exception']
            check(i<n and num in (1,4,5,6,11,13) and num not in exc[i] and
                  v['count']>0 and v['last']<=t['sec'],'exception set')
            exc[i][num]=v['count']
        stats=[]; stamps=[]
        for i in range(n):
            s={}; times={}
            for _ in EVENTS:
                m=re.fullmatch(fr'A1CORE {i} (\w+) (\d+) (\d+) (\d+)',take())
                check(m and m[1] in EVENTS and m[1] not in s,'core fields')
                count,a,b=map(int,m.groups()[1:])
                check(0<=a<=b<=t['sec']*1000+1000 and (count>0 or b==0),'timeline')
                s[m[1]]=count
                times[m[1]]=(a,b)
            stats.append(s)
            stamps.append(times)
        end=re.fullmatch(fr'A1CORE end {n} {len(EVENTS)} (\d+)',take())
        check(end and (stop-1)*1000<int(end[1])<=(stop+2)*1000 and
              all(last<=int(end[1]) for row in stamps for a,last in row.values()),'observer lifetime')
        for i,(c,g,x,s) in enumerate(zip(cpus,gic,exc,stats)):
            row=take()
            check(row.startswith('GIC '),'GIC fields')
            p=fields(row[4:],'cpu rd wr wake enable group pmr ppi27 ppi30 others')
            check(i==c['cpu']==g['cpu']==p['cpu'] and
                  all(p[k]>0 for k in ('rd','wr','wake','enable','group','pmr')) and
                  p['ppi27']+p['ppi30']+p['others']==g['raised'] and
                  g['ack']==g['eoi']==c['irq']+g['fiq'] and g['spurious']==0,'GIC counts')
            check((x.get(5,0),x.get(6,0),x.get(11,0),x.get(13,0))==
                  (c['irq'],g['fiq'],c['hvc'],c['smc']),'exception labels')
            if control:
                want=3 if i==0 else 1
                check(c['irq']==g['generated']==g['pending']==want and
                      s['vcval']==s['pcval']==p['ppi27']==p['ppi30']==8 and g['fiq']==16 and
                      s['unmask']==s['vbar']==1 and s['high']==0 and
                      not any(s[k] for k in CALLS),'timer control')
            elif not i:
                check(s['ml_processor_register']==n and c['smc']==n and g['fiq'] and
                      s['unmask'] and s['PE_cpu_machine_init']==1 and
                      s['IOFindBSDRoot']==s['vfs_init_io_attributes']==int(mounted),
                      'primary and root stages')
                if mounted:
                    check(stamps[i]['IOFindBSDRoot'][0]<=stamps[i]['vfs_init_io_attributes'][0],
                          'VFS order')
            else:
                check(s['low'] and s['high'] and s['vbar'] and c['hvc']==1 and
                      x=={1:24,4:2,11:1} and p['ppi27']==int(mode!='ic2') and
                      s['wfe']>1000 and stamps[i]['wfe'][1]-stamps[i]['wfe'][0]>=60000 and
                      not any((s['PE_cpu_machine_init'],s['unmask'],g['ack'],s['IOFindBSDRoot'])),
                      'secondary execution or progress changed')
        check(t['el2']==n+sum(c['hvc'] for c in cpus) and t['el1']>0,'EL transitions')
        check(take()=='end','group boundary')
        result.append((t,gic,exc,stats,stamps))
    check(next(lines,None) is None,'extra data')
    return result


def verify():
    validate((BASE/'timing.log').read_text(encoding='ascii'))
    print('A1 icount 2 and 4 vCPU APFS mounts, no secondary interrupt acknowledgments')


if __name__=='__main__':
    if len(sys.argv)==2:
        text=Path(sys.argv[1]).read_text(encoding='ascii')
        validate(text)
        print(text,end='')
    else:
        verify()
