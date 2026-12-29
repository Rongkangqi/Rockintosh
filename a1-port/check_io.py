"""Summarize two isolated empty-HFS trials. No payloads or identifiers are exported."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from handoff import check
from check_devices import ordered

BASE = Path(__file__).resolve().parent
HEADER = bytes.fromhex('d4c3b2a10200040000000000000000000000010001000000')
XFER = re.compile(r'usb_xhci_xfer_success \S+: len (\d+)\n'
                  r'usb_xhci_queue_event [^\n]+, ER_TRANSFER, (CC_\w+), p \S+, s (0x\w+), c (0x\w+)')
FILES = ['guest.serial','device.trace','device.log','pci.pcap','ecm.pcap']
SERIAL = ['Darwin Kernel Version 27.2.0:', 'RELEASE_ARM64_VMAPPLE',
          'PCI configuration end, bridges 1, devices 3',
          'matching deferred by AppleUSBAudioStreamNode',
          'matching deferred by AppleUSBAudioControlNub',
          'matching deferred by AppleUSBCDCCompositeDevice',
          'deferred rematching count 5', 'hfs: mounted A1EMPTY',
          'AppleUSBECMControl::allocateResources: returning 1, INT EP 0x81',
          'open by IOHIDEventDriver']


def collect(folder):
    serial, trace, audio = [(folder/n).read_text(errors='replace') for n in FILES[:3]]
    ordered(serial, [SERIAL[i] for i in (0,1,2,6,7)])
    check('panic(' not in serial and 'terminating on signal 15' in audio, 'termination')
    slots = {}
    for slot, port in re.findall(r'^usb_xhci_slot_address slotid (\d+), port (\d+)$',trace,re.M):
        check(slot not in slots and port not in slots.values(), 'unexpected USB reassignment')
        slots[slot] = port
    eps = {p:[] for p in slots.values()}
    for slot, ep in re.findall(r'^usb_xhci_ep_enable slotid (\d+), epid (\d+)$',trace,re.M):
        eps[slots[slot]].append(int(ep))
    count = Counter()
    for size, status, residual, ctrl in XFER.findall(trace):
        ctl = int(ctrl,16)
        slot, ep = str(ctl>>24), (ctl>>16)&31
        if slots.get(slot)=='4' and ep==3:
            count[(size,status,int(residual,16)&0xffffff)] += 1
    capture = {}
    for name in FILES[3:]:
        raw = (folder/name).read_bytes()
        check(raw[:24]==HEADER, 'Ethernet capture format')
        capture[name] = len(raw)-24
    event = re.search(r'(\d+\.\d+) AppleUSBECMControl::allocateResources:',serial)
    check(event,'missing ECM time')
    return {
        'sha256':{n:sha256((folder/n).read_bytes()).hexdigest() for n in FILES},
        'status':int((folder/'status').read_text()),
        'matches':{key:serial.count(key) for key in SERIAL},
        'clock_reads':trace.count('pl031_read addr '),
        'port_by_slot':slots, 'endpoints_by_port':eps,
        'configured_ports':sorted(slots[s] for s in re.findall(
            r'^usb_set_config dev (\d+), config 1, ret 0$',trace,re.M)),
        'disk_writes':trace.count('scsi_disk_dma_command_WRITE'),
        'audio_configured':audio.count('control transaction: request 0x0009 value 0x0001'),
        'audio_settings':sorted(set(map(int,re.findall(r'usb-audio: set interface (\d+)',audio)))),
        'ecm_allocation_s':float(event[1]),
        'ecm_notifications_8B':count[('8','CC_SHORT_PACKET',8)],
        'ecm_other_completions':sum(count.values())-count[('8','CC_SHORT_PACKET',8)],
        'pci_configured':'pci_cfg_write virtio-net-pci-non-transitional 00:02.0 @0x20 <- 0x10000000' in trace,
        'virtio_status':list(map(int,re.findall(r'^virtio_set_status .* val (\d+)$',trace,re.M))),
        'virtio_notifications':len(re.findall(r'^virtio_(?:queue|pci)_notify',trace,re.M)),
        'capture_bytes_after_header':capture
    }


def validate(row, clock):
    check(set(row['sha256'])==set(FILES) and all(re.fullmatch('[0-9a-f]{64}', v)
          for v in row['sha256'].values()),'source hashes')
    check(row['status']==124 and row['disk_writes']==0,'runtime or disk write')
    check(row['matches']=={k:2 if k==SERIAL[-1] else 1 for k in SERIAL},'guest markers')
    check(row['clock_reads']==(3 if clock else 0),'clock profile')
    ports = list('12345')
    slots = row['port_by_slot']
    check(sorted(slots)==sorted(slots.values())==row['configured_ports']==ports,'port mapping')
    check(row['endpoints_by_port']=={'1':[1,3,4],'2':[1,3],'3':[1,3],'4':[1,3],'5':[1]},
          'USB data endpoints changed')
    check(row['audio_configured']==1 and row['audio_settings']==[0], 'audio alternate setting')
    check(0<row['ecm_allocation_s']<185 and row['ecm_notifications_8B']>0 and
          row['ecm_other_completions']==0, 'ECM interrupt transfers')
    check(row['pci_configured'] and row['virtio_status'] and not any(row['virtio_status']) and
          row['virtio_notifications']==0, 'VirtIO queue state')
    check(row['capture_bytes_after_header']=={'ecm.pcap':0,'pci.pcap':0},'unexpected network traffic')


def verify():
    rows = json.loads((BASE/'io.log').read_text())
    for name in ['plain','rtc']:
        row = rows[name]
        validate(row,name=='rtc')
        print(name, row['ecm_notifications_8B'], 'ECM notifications, zero frames. USB audio idle.')
    check(rows['plain']['sha256']['guest.serial']!=rows['rtc']['sha256']['guest.serial'],'duplicate trials')


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reduce', type=Path, nargs=2, metavar=('PLAIN','RTC'))
    p.add_argument('--output', type=Path)
    a = p.parse_args()
    if a.reduce:
        if not a.output:
            p.error('choose a fresh --output file')
        rows = {k:collect(d) for k,d in zip(['plain','rtc'],a.reduce)}
        for name,row in rows.items():
            validate(row,name=='rtc')
        with a.output.open('xb') as fp:
            fp.write((json.dumps(rows,indent=2)+'\n').encode('ascii'))
    else:
        verify()
