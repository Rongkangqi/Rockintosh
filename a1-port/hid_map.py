"""Make local-only entry labels for the isolated HID experiment."""
from hashlib import sha256
from pathlib import Path
import argparse
import struct

from handoff import check
from startup_map import commands, DIGEST

APIS = {
    'IOHIDDevice': {
        'handleReportWithTimeEyP18IOMemoryDescriptor15IOHIDReportTypej':'report'},
    'IOHIDEventDriver': {
        'handleInterruptReportEyP18IOMemoryDescriptor15IOHIDReportTypej':'interrupt',
        'handleDigitizerReportEyj':'digitizer_handler',
        'handleRelativeReportEyj':'relative_handler',
        'handleScrollReportEyj':'scroll_handler',
        'dispatchEventEP10IOHIDEventj':'dispatch_driver'},
    'IOHIDEventService': {
        'dispatchEventEP10IOHIDEventj':'dispatch_service',
        'dispatchKeyboardEventEyjjjhhhj':'send_key_full',
        'dispatchKeyboardEventEyjjjj':'send_key',
        'dispatchAbsolutePointerEventEyiiP9IOGBoundsjbiiij':'send_absolute',
        'dispatchRelativePointerEventEyiijj':'send_relative',
        'dispatchDigitizerEventEyjjbjiiiiiij':'send_digitizer',
        'dispatchScrollWheelEventEyiiij':'send_wheel'},
    'IOHIDEvent': {
        'keyboardEventEyjjbhbhj':'new_key_full',
        'keyboardEventEyjjbj':'new_key',
        'digitizerEventEyjjbjiiiiiij':'new_digitizer',
        'absolutePointerEventEyiiijjj':'new_absolute',
        'relativePointerEventEyiiijjj':'new_relative',
        'relativePointerEventWithFixedEyiiijjj':'new_relative_fixed'},
    'IOHIDSystem': {'dispatchEventEP10IOHIDEventj':'dispatch_system'}
}


def generate(data):
    check(len(data)==81674240 and sha256(data).hexdigest()==DIGEST,'unexpected kernel')
    cmds = list(commands(data,0))
    files = [struct.unpack_from('<Q',v,16)[0] for c,v in cmds
             if c==0x80000035 and v[32:].split(b'\0')[0]==b'com.apple.iokit.IOHIDFamily']
    check(len(files)==1,'IOHIDFamily fileset')
    entries = list(commands(data,files[0]))
    tables = [struct.unpack_from('<4I',v,8) for c,v in entries if c==2]
    code = [struct.unpack_from('<QQ',v,24) for c,v in entries
            if c==0x19 and v[8:24].rstrip(b'\0')==b'__TEXT_EXEC']
    check(len(code)==len(tables)==1,'executable and symbols')
    start, size = code[0]
    sy,n,st,length = tables[0]
    check(sy+n*16<=len(data) and st+length<=len(data),'tables')
    names = {}
    for cls,entries in APIS.items():
        for method,label in entries.items():
            # Parameter encoding begins with E followed by the timestamp or event pointer.
            length_name = method.index('EP10') if 'EP10' in method else method.index('Ey')
            names[f'__ZN{len(cls)}{cls}{length_name}{method}'.encode()] = label
    found = {}
    for idx,kind,section,_,pc in struct.iter_unpack('<IBBHQ',data[sy:sy+n*16]):
        if kind!=15 or section!=4:
            continue
        check(idx<length,'symbol index')
        name = data[st+idx:data.index(0,st+idx,st+length)]
        if name in names:
            check(start<=pc<start+size and not pc%4 and pc not in found,'unexpected API')
            found[pc] = names[name]
    check(len(found)==len(names) and set(names.values())==set(found.values()),
          'missing HID APIs '+','.join(sorted(set(names.values())-set(found.values()))))
    return ''.join(f'    {{0x{pc:x}ULL,"{name}"}},\n' for pc,name in sorted(found.items())).encode()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kernel',type=Path)
    p.add_argument('output',type=Path)
    a=p.parse_args()
    labels=generate(a.kernel.read_bytes())
    with a.output.open('xb') as f:
        f.write(labels)
    print('Local HID labels',len(labels.splitlines()))
