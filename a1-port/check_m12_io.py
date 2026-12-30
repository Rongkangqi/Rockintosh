"""Read local QMP measurements without publishing addresses, device IDs or guest logs."""
import argparse
import json
import re
from pathlib import Path

from check_cycle import digest
from handoff import check
from monterey_report import summarize

ROOT = Path(__file__).resolve().parent
ROLES = {'kbd':(18,2),'ptr':(18,2),'nic':(1,3),'snd':(25,4)}
FLAGS = {'ACKNOWLEDGE', 'DRIVER', 'FEATURES_OK', 'DRIVER_OK'}
FIELDS = ('vring-num','last-avail-idx','used-idx','shadow-avail-idx','inuse')
MODES = ('probe','events','burst','audio','combo','late','spaced')


def packets(raw):
    responses = {}
    for line in raw.splitlines():
        msg = json.loads(line)
        if 'QMP' in msg or 'event' in msg:
            continue
        check('error' not in msg and 'return' in msg, 'QMP error')
        key = msg['id']
        check(key not in responses, 'duplicate QMP response')
        responses[key] = msg['return']
    check(responses.pop('caps') == {}, 'QMP handshake')
    return responses


def device(table, when, role):
    key = when+'-'+role
    status = table.pop(key)
    check((status['device-id'],status['num-vqs']) == ROLES[role] and
          not status['broken'] and not status['disabled'], 'device type or error')
    flags = {v.split(':')[0].removeprefix('VIRTIO_CONFIG_S_') for v in status['status']['statuses']}
    check(flags == (FLAGS if status['started'] else set()), 'driver status')
    values = [int(status['started']),status['isr']]
    for q in range(2):
        entry = table.pop(key+'-'+str(q))
        check(entry['queue-index'] == q and entry['name'] == status['name'], 'wrong queue')
        values.extend(entry[f] for f in FIELDS)
    return values


def read_trial(folder, mode):
    table = packets((folder/'stdout').read_text(encoding='ascii'))
    roles = list(ROLES) if mode in ('probe','audio','combo','late','spaced') else list(ROLES)[:3]
    paths = [r['path'] for r in table.pop('list')]
    check(sorted(paths) == sorted('/machine/peripheral/'+r+'/virtio-backend' for r in roles),
          'unexpected device')
    row = summarize(folder,'large')
    row['mode'] = mode
    nr = 6 if mode in ('burst','combo','late','spaced') else 1 if mode == 'events' else 0
    for i in range(nr):
        for action in ('shift','pointer'):
            check(table.pop(action+('-'+str(i+1) if i else '')) == {}, 'input acknowledgement')
    row['pairs'] = nr
    row['samples'] = {}
    for when in ('initial','mid','user','service','after','burst','late'):
        if when+'-kbd' in table:
            row['samples'][when] = {r:device(table,when,r) for r in roles}
    check(not table and not (folder/'query-err').read_bytes(), 'extra response or query error')
    counts = (folder/'counts').read_text(encoding='ascii')
    stats, = re.findall(r'^audio (\d+) status15 (\d+) pop (\d+) events (\d+)$',counts,re.M)
    row['io'] = [int(x) for x in stats]
    full = re.findall(r'^queue_full (\d+)$',counts,re.M)
    check(len(full)<=1, 'multiple queue reports')
    if full:
        row['queue_full'] = int(full[0])
    if mode in ('late','spaced'):
        delay = int((folder/'wait-s').read_text(encoding='ascii'))
        check(1<=delay<=78, 'recovery service wait')
        row['wait_s'] = delay
    row['irqs'] = {str(int(i,16)):int(n) for i,n in
                    re.findall(r'^irq (0x[0-9a-f]+) (\d+)$',counts,re.M)}
    return row


def valid_samples(row, order):
    samples = row['samples']
    mode = row['mode']
    check(tuple(samples) == order, 'snapshot order')
    roles = set(ROLES) if mode in ('probe','audio','combo','late','spaced') else set(ROLES)-{'snd'}
    for when, devices in samples.items():
        check(set(devices) == roles, 'device list')
        for role, v in devices.items():
            check(len(v)==12 and all(type(n) is int and n>=0 for n in v), 'unsigned queue data')
            size = 256 if role=='nic' else 64
            check(v[0] == int(when!='initial') and v[1] in (0,1), 'driver state')
            check(v[2] == size and v[7] == size and v[3]==v[4]<=v[5] and v[6]==0 and
                  v[8]==v[9]<=v[10] and v[11]==0, 'ring size or completion')
            if when=='initial' or role=='nic':
                check(not any(v[1:2]+v[3:7]+v[8:]), 'initial or network activity')
            if role in ('kbd','ptr'):
                check(not any(v[8:]) and v[1]==0, 'unacknowledged input')


def processes(row):
    check({'darwin21','hfs','swap','init','restore_running'} <= set(row['events']) <=
          {'darwin21','hfs','swap','init','restore_running','tmpfs_request','usb_stage'},
          'recovery processes')
    check(row['user']-row['back'] in (0,1) and row['back']>=row['svc']>0 and row['launchd']>0, 'userspace activity')


def validate(raw):
    rows = [json.loads(line) for line in raw.splitlines()]
    check(tuple(r['mode'] for r in rows)==MODES, 'test order')
    for r in rows:
        check(r['rc']==124 and r['root']=='md0' and r['pages']==131072 and
              r['rd']==r['bytes']==r['wr']==0 and r['clock']>0, 'boot conditions')
        check(len(r['io'])==4 and all(type(n) is int and n>=0 for n in r['io']), 'IO counts')
    probe, events, burst, audio, combo, late, spaced = rows
    valid_samples(probe, ('initial','mid'))
    check(probe['user']==probe['back']==probe['svc']==probe['launchd']==probe['pairs']==0 and
          probe['events']==['darwin21','hfs'] and probe['kernel']>100000 and probe['io'][2:]==[1,0],
          'four-device stall')
    check(probe['samples']['mid']['snd'][1:7]==[1,64,1,1,1,0], 'sound interrupt state')
    valid_samples(events, ('initial','user','after','late'))
    valid_samples(burst, ('initial','user','after','burst','late'))
    check(all(burst['irqs'].get(str(i),0)>0 for i in (37,38)), 'input interrupts')
    for r, pairs in ((events,1),(burst,6)):
        processes(r)
        check(r['pairs']==pairs and r['io'][0]==0 and r['io'][3]==6*pairs, 'QMP or input count')
        for key in ('kbd','ptr'):
            snaps = r['samples']
            check(snaps['user'][key][3:6]==[0,0,0] and snaps['after'][key][3:6]==[3,3,8], 'first report')
            check(snaps['late'][key]==snaps['burst' if pairs>1 else 'after'][key], 'unstable queue')
        check(r['io'][2]==6*pairs, 'completed input buffers')
    for key in ('kbd','ptr'):
        tail = burst['samples']['burst'][key]
        check(tail[3]==tail[4]==18 and tail[5]>=18 and tail[5]>8, 'no descriptor replenishment')
    valid_samples(audio, ('initial','user','after','late'))
    processes(audio)
    check(audio['pairs']==0 and audio['io'][0]>0 and audio['io'][2:]==[1,0], 'audio control')
    for when in ('user','after','late'):
        check(audio['samples'][when]['snd'][1:7]==[0,64,1,1,1,0], 'audio interrupt or completion')
        for role in ('kbd','ptr'):
            check(audio['samples'][when][role][3:6]==[0,0,0], 'unexpected input')
    valid_samples(combo, ('initial','user','after','burst','late'))
    processes(combo)
    check(combo['pairs']==6 and combo['io'][0]>0 and combo['io'][2:]==[33,36], 'combined transfers')
    check(all(int(combo['irqs'].get(str(i),0))>0 for i in (36,37,38)), 'combined interrupts')
    for when in ('user','after','burst','late'):
        devices = combo['samples'][when]
        check(devices['snd'][1:7]==[0,64,1,1,1,0], 'combined sound control')
        for role in ('kbd','ptr'):
            expected = {'user':0,'after':3,'burst':18,'late':18}[when]
            if role == 'kbd' and expected == 18:
                expected = 6
            check(devices[role][4]==expected, 'combined input')
    check(combo['samples']['burst']==combo['samples']['late'], 'combined stability')
    for r, kbd, ptr, full, pops in ((late,18,6,4,33),(spaced,6,18,4,35)):
        valid_samples(r, ('initial','user','service','after','burst','late'))
        processes(r)
        check(r['pairs']==6 and r['io'][0]>0 and r['io'][3]==36, 'late input acknowledgements')
        check(1<=r['wait_s']<=78 and r['queue_full']==full, 'service timing or queue stalls')
        check(r['io'][2]==pops, 'late queue operations')
        commands = 3 if r['mode']=='spaced' else 1
        for when in ('user','service','after','burst','late'):
            devices = r['samples'][when]
            check(devices['snd'][1:7]==[0,64,commands,commands,commands,0], 'late sound control')
            expected = {'user':(0,0), 'service':(0,0), 'after':(3,3),
                        'burst':(kbd,ptr), 'late':(kbd,ptr)}[when]
            check(tuple(devices[role][4] for role in ('kbd','ptr'))==expected, 'post-service input')
        check(r['samples']['late']==r['samples']['burst'], 'post-service stability')
    return tuple(burst['samples']['late'][k][4] for k in ('kbd','ptr'))


def inventory(path):
    """Check only the driver matching metadata of the pinned recovery kernel."""
    from hashlib import sha256
    import struct
    import plistlib
    from monterey import KERNEL
    data = path.read_bytes()
    check(sha256(data).hexdigest()==KERNEL, '21G115 kernel required')
    pos = 32
    segments = {}
    for _ in range(struct.unpack_from('<I',data,16)[0]):
        cmd, size = struct.unpack_from('<II',data,pos)
        if cmd == 0x19:
            name = data[pos+8:pos+24].rstrip(b'\0')
            segments[name] = struct.unpack_from('<QQ',data,pos+40)
        pos += size
    offset, length = segments[b'__PRELINK_INFO']
    xml = data[offset:offset+length]
    items = plistlib.loads(xml[:xml.index(b'</plist>')+8])['_PrelinkInfoDictionary']
    check_display_matches(items)
    group, = (k['IOKitPersonalities'] for k in items if k.get('CFBundleIdentifier') ==
              'com.apple.driver.AppleVirtIO')
    for name, role in [('Input','kbd'), ('Network','nic'), ('Sound','snd')]:
        spec = group['AppleVirtIO'+name]
        check(spec['IOProviderClass']=='AppleVirtIOTransport' and
              int(spec['IOVirtIOPrimaryMatch'], 16)==(ROLES[role][0]<<16)|0x1af4,'virtio match')
    for target in ('Keyboard','Mouse'):
        spec = group['AppleVirtIOInput'+target]
        check(spec['IOPropertyMatch']['AppleVirtIOInputType']==target,'input driver match')


def check_display_matches(items):
    """Distinguish ARM kernel personalities from on-disk driver bundles."""
    entries = [k.get('IOKitPersonalities',{}) for k in items]
    for key,match in [('AppleParavirtGPUARM','paravirtualizedgraphics,gpu'),
                      ('ParavirtMapperDevice','paravirtualizedgraphics,iosurface')]:
        spec, = (entry[key] for entry in entries if key in entry)
        check(spec.get('IOProviderClass')=='AppleARMIODevice' and
              spec.get('IONameMatch')==match,'ARM paravirtual graphics match')
    check(all('AppleBochVGAFB' not in entry for entry in entries),'unexpected Bochs framebuffer')


def collect(base):
    records = [read_trial(base/m,m) for m in MODES]
    data = ''.join(json.dumps(r,separators=(',',':'))+'\n' for r in records)
    validate(data)
    return data


def verify(inputs=None):
    from check_panel import manifest
    files = manifest('m12-io.sha')
    check(set(files)=={'build-m12-io.sh','run-m12-io.sh','m12-io-qemu'}, 'IO manifest')
    for key in ('build-m12-io.sh','run-m12-io.sh'):
        check(digest(ROOT/key)==files[key], key)
    check('filecheck ./m12-io-qemu '+files['m12-io-qemu'] in
          (ROOT/'run-m12-io.sh').read_text(encoding='ascii'), 'emulator binding')
    if inputs:
        inventory(inputs/'KernelCache.raw')
    result = validate((ROOT/'m12-io.log').read_text(encoding='ascii'))
    print('21G115 VirtIO input queue completions, keyboard and pointer', result)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--collect',type=Path)
    parser.add_argument('--inputs',type=Path)
    args = parser.parse_args()
    if args.collect:
        print(collect(args.collect),end='')
    else:
        verify(args.inputs)
