"""Offline negative cases, no guest files needed."""
import json
import struct
import unittest
from pathlib import Path

import check_volume as cv
import prepare_msi
import prepare_order
import volume


class Layout(unittest.TestCase):
    def test_two_sector_sizes(self):
        for size in (512,4096):
            front,back=volume.frame(size)
            volume.check_layout(front,back,size)
            self.assertEqual(front[size:size+8],b'EFI PART')
            self.assertEqual(back[-size:][:8],b'EFI PART')
            self.assertEqual(struct.unpack_from('<Q',front,2*size+32)[0]*size,1<<20)
            for off in (510,size+16,size*2+100):
                wrong=bytearray(front)
                wrong[off]^=1
                self.assertRaises(ValueError,volume.check_layout,wrong,back,size)
            for off in (-size+16,-size-1):
                wrong=bytearray(back)
                wrong[off]^=1
                self.assertRaises(ValueError,volume.check_layout,front,wrong,size)

    def test_wrong_inputs(self):
        self.assertRaises(ValueError,volume.frame,1024)
        self.assertRaises(ValueError,volume.digest,Path(__file__),512)
        self.assertRaises(ValueError,prepare_msi.adapt,b'unexpected source')
        self.assertRaises(ValueError,prepare_order.adapt,b'unexpected source',b'')
        self.assertRaises(ValueError,cv.check_matching,Path(__file__))

    def test_only_selector(self):
        self.assertEqual(volume.args('disk0s1').replace(b'disk0s1',b'disk1s1'),volume.args('disk1s1'))
        self.assertRaises(ValueError,volume.args,'disk1s1 -s')

    def test_invalid_trace(self):
        reads=''.join(
            f'scsi_disk_dma_command_READ Read (sector {lba}, count {n})\n'
            f'scsi_disk_read_complete Data ready tag=0x10 len={n*512}\n'
            for lba,n in [(0,1),(1,1),(2,32),(2048,8)])
        self.assertEqual(len(cv.usb_reads(reads,512)),4)
        for bad in [reads.replace('len=512','len=256'),reads.replace('2048','2049'),
                    reads.replace('sector 1,','sector 0,'),reads.rsplit('\n',2)[0]]:
            self.assertRaises(ValueError,cv.usb_reads,bad,512)

    def test_counters(self):
        sample='elapsed=90 boot=11 kernel=322 user=0 back=0 svc=0 reads=66 writes=0\n'
        self.assertEqual(cv.read_counts(sample)['reads'],66)
        for text in ['',sample.replace('svc','bad'),sample+sample.replace('66','1')]:
            self.assertRaises(ValueError,cv.read_counts,text)

    def test_exact_local_frames(self):
        log='connected=unix\nsent=60\nsent=94\nsent=142\n'
        data=bytes(24)
        trace=''
        for seq,n in enumerate((60,94,142),1):
            data+=struct.pack('<4I',0,0,n,n)+bytes.fromhex('02357600000102357600000288b5')
            data+=bytes(range(seq*31+14,seq*31+n))
            trace+=('virtqueue_pop vq <ptr> elem <ptr> in_num 2 out_num 0\n'
                    f'virtqueue_fill vq <ptr> elem <ptr> len {n+12} idx 0\n'
                    'virtqueue_flush vq <ptr> count 1\n')
        self.assertEqual(cv.ethernet(data,log,trace),[72,106,154])
        for bad in [data[:-1],data+b'x',data[:-1]+b'\x00']:
            self.assertRaises(ValueError,cv.ethernet,bad,log,trace)
        self.assertRaises(ValueError,cv.ethernet,data,log,trace.replace('len 106','len 94'))


class Evidence(unittest.TestCase):
    def test_regression(self):
        raw=(cv.BASE/'volume.log').read_text()
        cv.validate(json.loads(raw))
        for profile,key,value in [
            ('emmc1','partition.flags','02400000'),('emmc2','partition.flags','02600002'),
            ('emmc2','partition.rd_sectors',0),('usb512','counts.user',1),
            ('usb512','counts.svc',1),('usb4096','usb_bytes',0),
            ('usb4096','root',[1,1,1,0]),('stock','status',[4]),('apple','pci',[]),
            ('apple-frame','frame',['0x500040']),('apple-ref','controller_assert',False),
            ('net-frame','local_bytes',64),('xhci-frame','msix_enabled',False),
            ('xhci-frame','spi80',0),('emmc1','disk','0'*64),('emmc1','counts.writes',1),
            ('stock-order','virtio_reads',0),('apple-order','virtio_errors',1),
            ('net-order','access.mmio_w',0),('net-reverse','hot',[]),
            ('net-peer','rx_lengths',[60,94,142]),('pair1','notifications',3),
            ('pair2','status',[15]),('pair1','local_bytes',0),('apple-order','virtio_bytes',0),
            ('usb-frame','runtime',cv.BLOCK),('apple-msi','rc',124)
        ]:
            with self.subTest(profile=profile,key=key):
                rows=json.loads(raw)
                target=rows[profile]
                *parts,last=key.split('.')
                for part in parts:
                    target=target[part]
                target[last]=value
                self.assertRaises(ValueError,cv.validate,rows)

    def test_independent_runs(self):
        rows=json.loads((cv.BASE/'volume.log').read_text())
        rows['emmc2']=rows['emmc1']
        self.assertRaises(ValueError,cv.validate,rows)


if __name__=='__main__':
    unittest.main()
