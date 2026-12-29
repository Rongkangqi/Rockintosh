"""Place an existing plain APFS container on a read-only GPT disk without editing it."""
from hashlib import sha256
from pathlib import Path
from uuid import UUID
from zlib import crc32
import argparse
import struct

import handoff as h
import recovery
import rtc
import storage

ALIGN = 1 << 20
BYTES = 2 * ALIGN + recovery.SIZE
APFS = UUID('7c3457ef-0000-11aa-aa11-00306543ecac').bytes_le
PART = UUID('46a129b1-3576-4e12-a2ff-976bac9622ac').bytes_le
DISK = UUID('830628ff-cc09-4c6a-85b8-f6be7a717c82').bytes_le
FIELDS = '<8sIIIIQQQQ16sQIII'
EVENTS = b'''pci_cfg_write
pl031_read
scsi_disk_dma_command_READ
scsi_disk_dma_command_WRITE
scsi_disk_read_complete
usb_xhci_slot_address
usb_xhci_ep_enable
virtio_set_status
virtio_queue_notify
virtio_blk_handle_read
virtio_blk_handle_write
virtio_blk_rw_complete
virtio_blk_req_complete
'''


def check_layout(front, back, sector):
    h.check(sector in (512,4096) and len(front)==len(back)==ALIGN,'sector or length')
    last = BYTES//sector-1
    n = 16384//sector
    start = ALIGN//sector
    h.check(front[510:512]==b'\x55\xaa' and front[450]==0xee and
            struct.unpack_from('<II',front,454)==(1,last), 'protective MBR')
    prev = None
    for block,offset,table_off,current,other,lba in [
        (front,sector,2*sector,1,last,2),
        (back,ALIGN-sector,ALIGN-sector-16384,last,1,last-n)]:
        hdr = bytearray(block[offset:offset+92])
        values = struct.unpack(FIELDS,hdr)
        h.check(values[:3]==(b'EFI PART',0x10000,92) and
                values[4:13]==(0,current,other,2+n,last-1-n,DISK,lba,128,128),'GPT positions')
        hdr[16:20]=bytes(4)
        h.check(crc32(hdr)==values[3],'GPT header CRC')
        entries = block[table_off:table_off+16384]
        h.check(crc32(entries)==values[-1] and (prev is None or entries==prev),'partition table CRC')
        h.check(entries[:32]==APFS+PART and struct.unpack_from('<QQQ',entries,32)==
                (start,start+recovery.SIZE//sector-1,0) and not any(entries[128:]),'APFS partition')
        prev=entries


def frame(sector=512):
    h.check(sector in (512,4096),'sector')
    front,back = bytearray(ALIGN),bytearray(ALIGN)
    last = BYTES//sector-1
    struct.pack_into('<B3sB3sII',front,446,0,b'\0\x02\0',0xee,b'\xff'*3,1,last)
    front[510:512]=b'\x55\xaa'
    entries=bytearray(16384)
    struct.pack_into('<16s16sQQQ72s',entries,0,APFS,PART,ALIGN//sector,
                     (ALIGN+recovery.SIZE)//sector-1,0,'A1APFS'.encode('utf-16le'))
    n=len(entries)//sector
    for block,offset,table_off,current,other,lba in [
        (front,sector,2*sector,1,last,2),
        (back,ALIGN-sector,ALIGN-sector-len(entries),last,1,last-n)]:
        header=bytearray(struct.pack(FIELDS,b'EFI PART',0x10000,92,0,0,current,other,
                                     2+n,last-1-n,DISK,lba,128,128,crc32(entries)))
        struct.pack_into('<I',header,16,crc32(header))
        block[offset:offset+len(header)]=header
        block[table_off:table_off+len(entries)]=entries
    check_layout(front,back,sector)
    return bytes(front),bytes(back)


def args(target,size=rtc.ADT_BYTES):
    h.check(target in ('disk0s1','disk1s1'),'unexpected disk selector')
    base = storage.root_args(size)
    h.check(base[0x6c:].startswith(b'-v serial=3 rd=disk0s1\0') and base.count(b'disk0s1')==1,
            'boot arguments')
    return base.replace(b'disk0s1',target.encode())


def msi(raw):
    """Restore the PCI MSI frame index only when QEMU actually provides GICv2m."""
    base=rtc.prepare(raw,empty=True)['io.adt']
    old=h.DeviceTree(raw)
    tree=h.DeviceTree(base)
    gic,pci=h.BUS+'/gic',h.BUS+'/pcie'
    regs=tree.get(gic,'reg')
    frame=old.get(pci,'msi-frame-index')
    h.check(frame==struct.pack('<I',2) and 'msi-frame-index' not in tree.nodes[pci] and
            len(regs)==48 and struct.unpack_from('<QQ',regs,32)==(0x80000,0x20000),
            'previous ITS mapping')
    tree.set(gic,'reg',regs[:32]+struct.pack('<QQ',0x20000,0x1000))
    tree.nodes[pci]['msi-frame-index']=old.nodes[pci]['msi-frame-index']
    data,index=tree.serialize_indexed()
    h.check(len(data)==167212 and index[h.ROOT+'/chosen/random-seed']==(5272,256),'MSI layout')
    undo=h.DeviceTree(data)
    undo.set(gic,'reg',regs)
    del undo.nodes[pci]['msi-frame-index']
    h.check(undo.serialize()==base,'unexpected tree change')
    return {'msi.adt':data,'msi.args':args('disk1s1',len(data))}


def digest(image, sector):
    h.check(image.is_file() and not image.is_symlink() and image.stat().st_size==recovery.SIZE,
            'expected regular recovery image')
    front,back=frame(sector)
    body,disk=sha256(),sha256(front)
    with image.open('rb') as f:
        hdr=f.read(4096)
        h.check(hdr[32:36]==b'NXSB' and struct.unpack_from('<IQ',hdr,36)==
                (4096,recovery.SIZE//4096),'APFS container')
        f.seek(0)
        for buf in iter(lambda:f.read(1<<20),b''):
            body.update(buf)
            disk.update(buf)
    h.check(body.hexdigest()==recovery.IMG_SHA256,'unexpected recovery content')
    disk.update(back)
    return disk.hexdigest()


def prepare():
    items={'events':EVENTS,'disk0s1.args':args('disk0s1'),'disk1s1.args':args('disk1s1')}
    for sector in (512,4096):
        items[f'front-{sector}'],items[f'back-{sector}']=frame(sector)
    return items


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('image',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--tree',type=Path)
    a=p.parse_args()
    items=prepare()
    if a.tree:
        items.update(msi(a.tree.read_bytes()))
    for sector in (512,4096):
        print('disk',sector,digest(a.image,sector))
    a.output.mkdir(mode=0o700,exist_ok=False)
    for name,blob in items.items():
        (a.output/name).write_bytes(blob)
        print(sha256(blob).hexdigest(),' volume/'+name)
