"""Add only QEMU virt's PL031 to the PCI+RAM disk test configuration."""
import argparse
from hashlib import sha256
from pathlib import Path
import struct

import handoff as h
import recovery
import storage

RTC = h.BUS + '/pl031-rtc'
ADDRESS = 0x09010000
LENGTH = 0x1000
ADT_BYTES = 167172
EVENTS = b'pl031_read\npl031_write\npl031_irq_state\npl031_alarm_raised\n'


def prepare(raw, empty=False):
    if empty:
        old = storage.make(raw)
        original_args = storage.input_args(len(old))
    else:
        old, original_args = recovery.prepare(raw)
    dt = h.DeviceTree(old)
    source = h.DeviceTree(raw)
    h.check(not source.children[RTC] and RTC not in dt.nodes and
            source.get(RTC,'compatible') == b'ARM,pl031\0','expected PL031 leaf')
    h.check(set(source.nodes[RTC])=={'reg','name','compatible','AAPL,phandle'}, 'unexpected PL031 properties')
    child,host,span = struct.unpack('<3Q',dt.get(h.BUS,'ranges'))
    h.check(child==0 and host==0x08000000 and host<=ADDRESS and
            ADDRESS+LENGTH<=host+span,'bus translation')
    dt.children[h.BUS].append(RTC)
    dt.children[RTC]=[]
    dt.nodes[RTC]=source.nodes[RTC].copy()
    dt.set(RTC,'reg',struct.pack('<QQ',ADDRESS-host,LENGTH))
    tree,index=dt.serialize_indexed()
    check=h.DeviceTree(tree)
    h.check(len(tree)==ADT_BYTES and check.serialize()==tree and
            index[h.ROOT+'/chosen/random-seed']==(5272,256),'unexpected RTC ADT layout')
    check.children[h.BUS].remove(RTC)
    h.check(check.serialize()==old,'unrelated ADT change')
    args=bytearray(original_args)
    struct.pack_into('<I',args,0x68,len(tree))
    if empty:
        return {'io.adt':tree, 'io.args':bytes(args)}
    return {'rtc.adt':tree, 'rtc.args':bytes(args), 'events':EVENTS}


def device(raw):
    items=prepare(raw)
    source=h.DeviceTree(raw)
    dt=h.DeviceTree(items['rtc.adt'])
    node=h.BUS+'/aes'
    h.check(node not in dt.nodes and not source.children[node] and
            source.get(node,'compatible')==b'aes,s8000\0' and
            source.get(node,'interrupt-parent')==dt.get(h.BUS+'/gic','AAPL,phandle'),
            'unexpected system-bus device')
    h.check(set(source.nodes[node])=={'interrupt-parent','compatible','reg','interrupts',
            'AAPL,phandle','clock-gates','device_type','name','aes-version'} and
            not any(v.placeholder for v in source.nodes[node].values()),'device properties')
    dt.children[h.BUS].append(node)
    dt.children[node]=[]
    dt.nodes[node]=source.nodes[node].copy()
    # ARM virt, GIC SPI 11 (ID 43), after all 32 virtio-mmio transports.
    dt.set(node,'reg',struct.pack('<4Q',0x2100000,0x4000,0x2110000,0x4000))
    dt.set(node,'interrupts',struct.pack('<2I',43,1))
    tree,index=dt.serialize_indexed()
    h.check(len(tree)==167580 and index[h.ROOT+'/chosen/random-seed']==(5272,256),
            'unexpected model ADT layout')
    dt2=h.DeviceTree(tree)
    dt2.children[h.BUS].remove(node)
    h.check(dt2.serialize()==items['rtc.adt'],'unrelated device change')
    args=bytearray(items['rtc.args'])
    struct.pack_into('<I',args,0x68,len(tree))
    items.update({'model.adt':tree,'model.args':bytes(args)})
    return items


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('inputs',type=Path)
    p.add_argument('out',type=Path)
    a=p.parse_args()
    raw=(a.inputs/'DeviceTree.raw').read_bytes()
    items=device(raw)
    items.update(prepare(raw, empty=True))
    a.out.mkdir(mode=0o700,parents=True,exist_ok=False)
    for name,data in items.items():
        (a.out/name).write_bytes(data)
        print(sha256(data).hexdigest(),' rtc/'+name)
