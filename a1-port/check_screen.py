"""Check named Weston presentation and the matching USB tablet transactions."""
import argparse
from hashlib import sha256
from pathlib import Path
import re

import check_devices as devices
import storage
from handoff import check

HERE = Path(__file__).resolve().parent


def panel_record(panel, output, shape, mode):
    check(output in ('DSI-1','HDMI-A-1') and shape in ('portrait','wide'), 'output or shape')
    first = re.fullmatch(r'output=(\S+) size=(\d+)x(\d+) guest=(\d+)x(\d+) '
                         r'area=(\d+),(\d+),(\d+),(\d+) mode=(\w+) seat_touch=([01])',
                         panel.splitlines()[0] if panel else '')
    check(first and first[1] == output and first[10] == mode, 'output or mode mismatch')
    w,h,sw,sh,x,y,dw,dh = map(int, first.groups()[1:9])
    check(100 <= w <= 4096 and 100 <= h <= 4096, 'output dimensions')
    if output == 'DSI-1':
        check((w,h) == (480,800) and first[11] == '1', 'A1 DSI geometry and touch seat')
    check((sw,sh) == ((480,800) if shape == 'portrait' else (1280,720)), 'guest geometry')
    check((dw,dh) == (min(w,sw*h//sh),min(h,sh*w//sw)) and
          (x,y) == ((w-dw)//2,(h-dh)//2), 'unscaled or shifted content')
    check(re.search(r'^displayed='+re.escape(output)+r' refresh_ns=[1-9]\d* flags=\d+ matched=1$',
                    panel,re.M), 'missing presentation confirmation')
    m = re.search(r'^submitted=(\d+) presented=(\d+) matched=(\d+) discarded=(\d+) '
                  r'contacts=(\d+) acknowledged=(\d+)$',panel,re.M)
    check(m, 'missing viewer summary')
    sent,shown,matched,dropped,contacts,acked = map(int,m.groups())
    check(sent == shown+dropped and shown == matched and shown > 1, 'unconfirmed frames')
    if mode == 'probe':
        devices.ordered(panel,['displayed=', 'tablet ready', 'submitted='])
        check((contacts,acked)==(1,3), 'expected one synthetic drag')
    else:
        check(mode == 'view' and 'tablet ready' not in panel and contacts == acked == 0,
              'unexpected input in read-only display test')
    print(f'{output} {sw}x{sh} -> {dw}x{dh}, {matched}/{sent} frames matched.')
    return dw,dh


def tablet(serial, trace, dw, dh):
    devices.ordered(serial, ['Darwin Kernel Version 27.2.0:', 'RELEASE_ARM64_VMAPPLE',
                            'deferred rematching count 2'])
    check('hfs: mounted A1EMPTY' in serial, 'expected empty control volume')
    check(serial.count('open by IOHIDEventDriver:') == 2, 'two HID drivers')
    ports = re.findall(r'usb_xhci_slot_address slotid (\d+), port (\d+)', trace)
    slots = {int(port):int(slot) for slot,port in ports}
    check(len(ports)==3 and set(slots)=={1,2,3} and len(set(slots.values()))==3, 'USB port map')
    slot = slots[3]
    devices.ordered(trace,[f'usb_xhci_slot_address slotid {slot}, port 3',
                           f'usb_xhci_ep_enable slotid {slot}, epid 3','input_event_abs'])
    chunks = re.split(r'(?=^input_event_abs .*axis x,)', trace, flags=re.M)
    check(len(chunks)==4 and 'input_event_' not in chunks[0], 'gesture count')
    for chunk,factor,button in zip(chunks[1:],(1,3,3),(1,None,0)):
        axis = lambda n: ((n*factor//4)*32767 + (n-1)//2)//(n-1)
        lines = [s.strip() for s in chunk.splitlines() if s.startswith('input_event_')]
        expected = [f'input_event_abs con -1, axis x, value {axis(dw):#x}',
                    f'input_event_abs con -1, axis y, value {axis(dh):#x}']
        if button is not None:
            expected.append(f'input_event_btn con -1, button left, down {button}')
        check(lines == expected + ['input_event_sync'], 'absolute coordinates or button state')
        body = chunk.split('input_event_sync',1)[1]
        pairs = re.findall(r'usb_xhci_xfer_success .*?: len 6\s*\n'
                           r'usb_xhci_queue_event .*?ER_TRANSFER, CC_SHORT_PACKET, .*?'
                           r's 0x0d000002, c 0x([a-fA-F0-9]+)',body)
        check(any(int(c,16)>>24 == slot and (int(c,16)>>16)&31 == 3 for c in pairs),
              'no completed EP1 IN report for this tablet event')
    print('Press, drag and release each completed on the tablet endpoint.')


def trial(panel, serial, trace, output, shape, mode):
    dw,dh = panel_record(panel,output,shape,mode)
    if mode=='view':
        check(shape=='portrait' and not trace, 'read-only recovery profile')
        devices.md0(serial)
    else:
        tablet(serial,trace,dw,dh)


def excerpt(data, shape, mode):
    panel, rest = data.split('[guest]\n',1)
    serial, trace = rest.split('[trace]\n',1)
    trial(panel.split('[viewer]\n',1)[1],serial,trace,'DSI-1',shape,mode)


def verify(build=None):
    for name,shape,mode in [('screen.log','portrait','probe'),('wide.log','wide','probe'),
                            ('screen-md0.log','portrait','view')]:
        excerpt((HERE/name).read_text(encoding='utf8'),shape,mode)
    manifest = (HERE/'screen.sha').read_text().splitlines()
    items = {'storage/wide.args':storage.input_args(166976,wide=True)}
    if build and (build/'screen.elf').exists():
        items['screen.elf'] = (build/'screen.elf').read_bytes()
    for filename,blob in items.items():
        check(sha256(blob).hexdigest()+'  '+filename in manifest,'unexpected '+filename)


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('path',type=Path,nargs='?')
    p.add_argument('--output',choices=['DSI-1','HDMI-A-1'],default='DSI-1')
    p.add_argument('--shape',choices=['portrait','wide'],default='portrait')
    p.add_argument('--mode',choices=['probe','view'],default='probe')
    a = p.parse_args()
    if a.path:
        def read(f):
            return (a.path/f).read_text(encoding='utf8',errors='replace')
        t = read('device.trace') if (a.path/'device.trace').exists() else ''
        trial(read('panel.log'),read('guest.serial'),t,a.output,a.shape,a.mode)
    else:
        verify()
