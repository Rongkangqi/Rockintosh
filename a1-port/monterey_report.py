"""Extract only fixed boot milestones and numeric counters from a private run."""
from pathlib import Path
import argparse
import json
import re

from handoff import check

EVENTS = {
    'darwin21': 'Darwin Kernel Version 21.6.0',
    'hfs': 'hfs: mounted StarSecurityRome21G115',
    'swap': 'VM Swap Subsystem is ON',
    'hvc3': 'unsupported HVC 00000000c1000003',
    'init': 'load_init_program: attempting to load /sbin/launchd',
    'amfi': 'platform identifier not in trust cache',
    'pid1_killed': 'unexpected SIGKILL of launchd',
    'restore_running': 'Successfully spawned restored_external',
    'tmpfs_request': 'executing /sbin/mount_tmpfs /mnt5',
    'usb_stage': '] enable_usb',
    'tmpfs_failed': 'failed to mount tmpfs',
    'system_mount': 'mounting volume Macintosh HD',
    'no_group': 'Volume Macintosh HD is not in a volume group',
    'missing_snapshot_data': 'The global payload bytes pointer is NULL',
    'base_name': 'for volume macOS Base System',
    'nx_check': 'sanity checking all recently-changed container state',
    'base_mount': 'mounting volume macOS Base System',
    'no_blob': 'could not retrieve system-volume-auth-blob',
    'root_rejected': 'rootvp not authenticated',
    'panic': 'panic(cpu',
    'context_ok': '[A1CTX] B restore, EL1 restore, EL0 SVC and user A round trip OK',
}
MODES = ('context-check','empty','ram','usb','ram-observe','vm-ram','ctx-ram',
         'recovery','large','os','volume','object','base','mapped','panel')


def summarize(path, mode):
    check(mode in MODES, 'unknown mode')
    serial = (path/'serial').read_bytes().decode('utf8','replace').replace('\r','')
    out = {'mode':mode, 'events':[key for key,s in EVENTS.items() if s in serial]}
    if mode=='context-check':
        check(out['events']==['context_ok'] and '[A1CTX] FAIL' not in serial,'selftest')
        return out
    counts = (path/'counts').read_text(encoding='ascii')
    out['rc'] = int((path/'rc').read_text())
    for pattern in (r'^boot \d+ kernel \d+ user \d+ back \d+ svc \d+ clock \d+$',
                    r'^rd \d+ bytes \d+ wr \d+'):
        record, = re.findall(pattern,counts,re.M)
        it = iter(record.split())
        out.update({k:int(v) for k,v in zip(it,it)})
    # Preflight USB pilot printed sectors in the bytes column.
    if mode=='usb' and ' io 0 errors 0' in counts:
        out['bytes'] *= 512
    roots = re.findall(r'BSD root: (md0|disk0|disk1s1),',serial)
    check(len(roots)<=1, 'multiple boots')
    out['root'] = roots[0] if roots else '-'
    out['mount_changes'] = counts.count(' mount_change ')
    out['pages'] = sum(int(x) + int(y) for x,y in re.findall(
        r'vm_page_bootstrap: (\d+) free pages, (\d+) wired pages', serial))
    out['launchd'] = serial.count('com.apple.xpc.launchd|')
    out['root_node'] = counts.count(' root_node ')
    out['platform'] = [[int(t),event] for t,event in re.findall(
        r'^A1PAIR (\d+) \d+ IOAESAccelerator (wait_match|returned) (?:unbounded|object)$',
        counts,re.M)]
    check(('first-user' in counts)==(out['user']!=0),'transition record')
    if mode=='panel':
        view=(path/'view').read_text(encoding='ascii')
        check('output=DSI-1 ' in view and 'guest=480x800 ' in view and 'mode=view ' in view,'panel')
        seconds,=re.findall(r'^user_seen_s=(\d+)$',view,re.M)
        line,=re.findall(r'^submitted=\d+ presented=\d+ matched=\d+ discarded=\d+ contacts=\d+ acknowledged=\d+$',view,re.M)
        out['view_after_s']=int(seconds)
        out.update({k:int(v) for k,v in re.findall(r'([a-z]+)=(\d+)',line)})
    return out


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=MODES)
    p.add_argument('path',type=Path)
    a=p.parse_args()
    print(json.dumps(summarize(a.path,a.mode),separators=(',',':')))
