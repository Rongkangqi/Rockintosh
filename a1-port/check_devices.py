"""Offline validation of A1 RAM disk selection, USB transfers and radio scans."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

import handoff as h
import recovery
import storage

HERE = Path(__file__).resolve().parent


def ordered(text, markers):
    start = 0
    for marker in markers:
        index = text.find(marker, start)
        h.check(index >= start, 'missing or out of order: ' + marker)
        start = index + len(marker)


def md0(serial):
    ordered(serial, ['Darwin Kernel Version 27.2.0:', 'RELEASE_ARM64_VMAPPLE',
                     'Added memory device md0/rmd0', '0000000016400000',
                     'BSD root: md0, major 3, minor 0', 'boot from ramdisk /dev/md0',
                     'md0 device_handle block size 512 block count 729088',
                     'md0s1 Volume ramdisk role 0x0 is not a System or Data volume',
                     'md0s1 mount-complete volume ramdisk, requested by: kernel_task (pid 0)'])
    print('md0 APFS ramdisk mounted by kernel_task. No System or Data volume asserted.')


def hid(serial, trace, qmp):
    ordered(serial, ['Darwin Kernel Version 27.2.0:', 'matching deferred by',
                     'deferred rematching count 3'])
    h.check('hfs: mounted A1EMPTY' in serial, 'empty control disk')
    h.check(serial.count('open by IOHIDEventDriver:') >= 2, 'two open HID interfaces')
    h.check('AppleUSBECMControl::allocateResources: returning 1, INT EP 0x81' in serial,
            'ECM control endpoint')
    commands = [json.loads(s) for s in qmp.splitlines() if s.strip().startswith('{')]
    returns = {m['id']:m['return'] for m in commands if 'id' in m and 'return' in m}
    h.check(not any('error' in m for m in commands), 'QMP command error')
    for k in ('ready','shift_down','shift_up','pos1','pos2','quit'):
        h.check(returns.get(k) == {}, 'missing QMP acknowledgement '+k)
    h.check(any(m['name']=='QEMU HID Tablet' and m['current'] and m['absolute']
                for m in returns.get('check',[])), 'QMP tablet')
    slots = {int(port):int(slot) for slot, port in
             re.findall(r'usb_xhci_slot_address slotid (\d+), port (\d+)', trace)}
    h.check(set(slots)=={1,2,3,4} and len(set(slots.values())) == 4, 'USB assignments')
    for port in (2,3,4):
        h.check(f'usb_xhci_ep_enable slotid {slots[port]}, epid 3' in trace, 'missing EP1 IN')
    expected = [(2, 'down 1'), (2, 'down 0'), (3, (5200,5900)), (3, (19000,21000))]
    chunks = re.split(r'(?=^input_event_(?:key_qcode|abs .*axis x,))', trace, flags=re.M)
    h.check(len(chunks)==5, 'unexpected HID packet count')
    for (port, data), chunk in zip(expected, chunks[1:]):
        if port == 2:
            ordered(chunk, ['key qcode shift, '+data,'input_event_sync'])
            size, code, status = 8, 'CC_SUCCESS', 0x01000000
        else:
            ordered(chunk, [f'axis x, value {data[0]:#x}', f'axis y, value {data[1]:#x}',
                            'input_event_sync'])
            size, code, status = 6, 'CC_SHORT_PACKET', 0x0d000002
        # Event TRB bits 31..24 carry the slot, bits 20..16 the endpoint ID.
        pairs = re.findall(r'usb_xhci_xfer_success .*?: len (\d+)\s*\n'
                           r'usb_xhci_queue_event .*?ER_TRANSFER, (CC_\w+), .*?'
                           r's 0x([a-fA-F0-9]+), c 0x([a-fA-F0-9]+)', chunk)
        h.check(any(int(length)==size and state==code and int(s,16)==status and
                    (int(c,16)>>24)==slots[port] and (int(c,16)>>16)&31==3
                    for length, state, s, c in pairs), 'HID endpoint completion')
    print('Two Shift reports and two absolute HID reports completed. ECM control only.')


def wifi(log):
    ordered(log, ['loaded mt76\n', 'loaded mt76-connac-lib', 'loaded mt7921-common',
                  'loaded mt7921e', 'driver=mt7921e interface=', 'type managed',
                  'Not connected.', 'passive scan completed', 'Not connected.',
                  'cleanup rc=0 tainted=0'])
    m = re.search(r'BSS=(\d+) 2GHz=(\d+) 5GHz=(\d+)', log)
    h.check(bool(m), 'missing scan counts')
    n, lo, hi = map(int, m.groups())
    h.check(n >= lo+hi and min(lo,hi)>0, 'dual-band beacon evidence')
    print(f'A1 Linux MT7921E: {lo} 2.4 GHz and {hi} 5 GHz BSS. No association.')


def verify(inputs=None):
    for name in ('md0-first.log','md0.log'):
        md0((HERE/name).read_text(encoding='utf8'))
    for name in ('hid-first.log','hid.log'):
        s = (HERE/name).read_text(encoding='utf8')
        serial, trace = s.split('[QEMU trace]\n')
        trace, qmp = trace.split('[QMP]\n')
        hid(serial,trace,qmp)
    for name in ('radio-first.log','radio.log'):
        wifi((HERE/name).read_text(encoding='utf8'))
    files = {'storage/events.ctl':storage.INPUT_EVENTS.encode('ascii'),
             'storage/io.args':storage.input_args(166976)}
    if inputs:
        tree, args = recovery.prepare((inputs/'DeviceTree.raw').read_bytes())
        files.update({'recovery/md.adt':tree, 'recovery/md.args':args})
        if (inputs/'RestoreRamDisk').exists():
            files['recovery/restore.img'] = recovery.payload(inputs/'RestoreRamDisk')
    manifest = (HERE/'devices.sha').read_text().splitlines() + (HERE/'recovery.sha').read_text().splitlines()
    for path, blob in files.items():
        h.check(sha256(blob).hexdigest()+'  '+path in manifest, 'unexpected '+path)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode', nargs='?', choices=['md0','hid','wifi'])
    p.add_argument('path', nargs='?', type=Path)
    a = p.parse_args()
    if bool(a.mode) != bool(a.path):
        p.error('supply both mode and log path or neither')
    if not a.mode:
        verify()
    elif a.mode == 'wifi':
        wifi(a.path.read_text(encoding='utf8'))
    else:
        serial = (a.path/'guest.serial').read_text(encoding='utf8', errors='replace')
        if a.mode == 'md0':
            md0(serial)
        else:
            hid(serial, (a.path/'device.trace').read_text(), (a.path/'input.qmp').read_text())
