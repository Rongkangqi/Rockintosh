"""Validate and reduce the A1 clock and startup trials. No raw addresses exported."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import re

from check_devices import md0
from handoff import check
import rtc
import startup_map

BASE = Path(__file__).resolve().parent
PROFILES = ('baseline', 'rtc', 'observe', 'paired', 'control', 'model')
RUNTIME = '9fe3f9cc20dbf2e1207b6a1892289cdba33193be89b4bd7792ef46f10a8dc7f4'
READY = 'A1MODEL ready spi=11'
STOP = 'A1MODEL unavailable hardware identity, stopping'
FIELDS = 'elapsed boot kernel user back svc irq reads writes'.split()
ROW = re.compile(' '.join(k+r'=(\d+)' for k in FIELDS))
READ = re.compile(r'pl031_read addr 0x([0-9a-f]{8}) value 0x([0-9a-f]{8})')
PAIR = re.compile(r'A1PAIR (\d+) (\d+) (IOAESAccelerator|IORTC|IODTNVRAM|AppleUSBHostResources) '
                  r'(wait_service|wait_match|returned) (unbounded|explicit|object|empty|bounded|default)')
API = re.compile(r'A1API \d+ (?:publish IORTC|service (?:IORTC|AppleAPFSContainer|IOAESAccelerator)|root_search -)')
MOUNT = ['Darwin Kernel Version 27.2.0:', 'RELEASE_ARM64_VMAPPLE',
         'Added memory device md0/rmd0', '0000000016400000',
         'BSD root: md0, major 3, minor 0', 'boot from ramdisk /dev/md0',
         'md0 device_handle block size 512 block count 729088',
         'md0s1 Volume ramdisk role 0x0 is not a System or Data volume',
         'md0s1 mount-complete volume ramdisk, requested by: kernel_task (pid 0)']


def reduce_trial(folder, mode):
    def read(name):
        return (folder/name).read_text(encoding='utf8', errors='replace').strip()
    serial = read('guest.serial')
    md0(serial)
    lines = [read('settings'), read('timing'), 'rc='+read('status')]
    if mode in ('control', 'model'):
        lines.append(read('runtime.sha'))
    names = ['guest.serial', 'counts']
    if mode not in ('baseline', 'rtc'):
        names.append('driver.log')
    for name in names:
        lines.append('# '+sha256((folder/name).read_bytes()).hexdigest()+'  '+name)
    lines.extend(read('counts').splitlines())
    # Exact matched fragments only. Preserve event order within each stream.
    lines.extend(MOUNT)
    if 'driver.log' in names:
        events = read('driver.log').splitlines()
        for line in events:
            if API.fullmatch(line) or PAIR.fullmatch(line) or line.startswith(('A1API init ', 'A1API done ')):
                lines.append(line)
        check(events[-1] == 'A1API done records='+str(sum(bool(re.match(r'A1API \d+ ', x))
                                                        for x in events)), 'incomplete API log')
    result = '\n'.join(lines)
    trial(result, mode)
    return result


def observations(lines, mode, duration):
    if mode in ('baseline', 'rtc'):
        check(not lines, 'unexpected observer')
        return
    check(lines[0]=='A1API init api=7 x0=1 points=19' and
          re.fullmatch(r'A1API done records=[1-9]\d{2}', lines[-1]), 'observer limits')
    calls, waits, returns = [], {}, set()
    last = 0
    for line in lines[1:-1]:
        pair = PAIR.fullmatch(line)
        check(pair or API.fullmatch(line), 'unexpected observer output')
        ms = int(line.split()[1])
        check(last<=ms<=(duration+2)*1000, 'observer clock')
        last = ms
        if not pair:
            calls.append(line.split(' ', 2)[2])
            continue
        _, ident, name, action, kind = pair.groups()
        if action=='returned':
            check(waits.get(ident)==name and ident not in returns and kind=='object',
                  'uncorrelated return')
            returns.add(ident)
        else:
            check(ident not in waits and (action, kind) in
                  [('wait_match','unbounded'), ('wait_service','explicit')], 'wait parameters')
            if name=='IOAESAccelerator':
                check((action, kind)==('wait_match','unbounded') and
                      calls[-1]=='service IOAESAccelerator', 'accelerator request')
            waits[ident] = name
    check(calls==['service IOAESAccelerator','publish IORTC','service IORTC','root_search -',
                  'service AppleAPFSContainer','service IOAESAccelerator'], 'IOKit order')
    if mode=='observe':
        check(not waits, 'unexpected pairs')
        return
    check({waits[i] for i in returns}=={'AppleUSBHostResources','IODTNVRAM','IORTC'},
          'missing positive control')
    check([v for i,v in waits.items() if i not in returns]==['IOAESAccelerator']*2,
          'unmatched pairs changed')


def trial(text, mode):
    lines = text.splitlines()
    check(mode in PROFILES and lines[0].startswith('profile='+mode+' utc='), 'profile')
    start = datetime.strptime(lines[0].split(' utc=')[1], '%Y-%m-%dT%H:%M:%S')
    epoch = int(start.replace(tzinfo=timezone.utc).timestamp())
    check(re.fullmatch(r'serial_last_sec=\d+', lines[1]), 'serial time')
    serial = int(lines[1].split('=')[1])
    model = mode=='model'
    check(lines[2]==('rc=86' if model else 'rc=124'), 'stop status')
    pos = 3
    if mode in ('control', 'model'):
        check(lines[pos]==RUNTIME+'  rtc/a1-qemu','unexpected QEMU')
        pos += 1
    for name in ['guest.serial','counts']+(['driver.log'] if mode not in ('baseline','rtc') else []):
        check(re.fullmatch(r'# [0-9a-f]{64}  '+re.escape(name),lines[pos]), 'log hash')
        pos += 1
    end = lines.index(MOUNT[0])
    check(lines[end:end+len(MOUNT)]==MOUNT, 'APFS mount')
    data = lines[pos:end]
    if model:
        check(data[0]==READY and data[-2]==STOP, 'identity stop required')
        data = data[1:-2]+data[-1:]
    prev, reads, count = [0]*len(FIELDS), [], 0
    for line in data:
        read = READ.fullmatch(line)
        if read:
            reads.append(tuple(int(v,16) for v in read.groups()))
            continue
        row = ROW.fullmatch(line)
        check(row, 'unexpected counter')
        cur = list(map(int,row.groups()))
        check(all(y>=x for x,y in zip(prev,cur)) and cur[3:6]==[0,0,0] and
              cur[7]==len(reads), 'counter regression, EL0 transition or missing sample')
        prev = cur
        count += 1
    elapsed, boot, kernel, _, _, _, irq, nr, nw = prev
    check(boot>0 and kernel>100 and irq>0 and 0<serial<=elapsed+1, 'boot coverage')
    check((2<=count and elapsed<240) if model else (count>=8 and 239<=elapsed<=243),
          'analysis window')
    if mode=='baseline':
        check((nr,nw)==(0,0),'baseline clock')
    else:
        check((nr,nw)==(3,1) and reads[0]==(12,1) and reads[1][0]==reads[2][0]==0 and
              epoch<=reads[1][1]<=reads[2][1]<=epoch+elapsed+1,'PL031 configuration and UTC')
    observations(lines[end+len(MOUNT):],mode,elapsed)
    return serial


def verify(build=None, inputs=None):
    proof = (BASE/'selftest.log').read_text().splitlines()
    positive = 'control limit=2 rc=124 EL2_EL1=1 EL1_EL1=0 EL1_EL0=3 EL0_EL1=3 EL0_SVC=3'
    check(proof==['original '+RUNTIME+'  rtc/a1-qemu', positive,
                  'rebuilt 517c6d38723f2b7586f73d748c93afddbe139ff3ddfbad51420f6f55badad2bf  rtc/a1-rebuilt',
                  positive], 'emulator control')
    trials = (BASE/'clock.log').read_text(encoding='ascii').strip().split('\n\n')
    check(len(trials)==len(PROFILES),'missing profile')
    times = [trial(text,mode) for text,mode in zip(trials,PROFILES)]
    checksums = {}
    for name in ['rtc.sha','model.sha','io-clock.sha']:
        for row in (BASE/name).read_text().splitlines():
            digest, path = row.split('  rtc/')
            checksums[path] = digest
    if inputs:
        items = rtc.device((inputs/'DeviceTree.raw').read_bytes())
        items.update(rtc.prepare((inputs/'DeviceTree.raw').read_bytes(), empty=True))
        for name, data in items.items():
            check(sha256(data).hexdigest()==checksums[name], name)
        startup_map.generate((inputs/'KernelCache.raw').read_bytes())
    if build:
        for name in ('rtc.bin','model.bin'):
            check(sha256((build/name).read_bytes()).hexdigest()==checksums[name], name)
    print('Serial last activity by profile (s)',dict(zip(PROFILES,times)))
    print('PL031 reads, APFS, IOKit correlation and protected stop verified. No EL0 observed.')


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reduce', type=Path, help='parent of private clock-PROFILE folders')
    p.add_argument('--output', type=Path)
    args = p.parse_args()
    if args.reduce:
        if not args.output:
            p.error('choose a fresh --output file')
        sections = [reduce_trial(args.reduce/('clock-'+mode),mode) for mode in PROFILES]
        with args.output.open('xb') as fp:
            fp.write(('\n\n'.join(sections)+'\n').encode('ascii'))
    else:
        verify()
