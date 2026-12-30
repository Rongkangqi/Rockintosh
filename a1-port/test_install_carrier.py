"""Exercise metadata, boundary handling and the NBD read-only contract with synthetic data."""
from hashlib import sha256
from io import BytesIO
import struct
import tempfile
import json

from check_install import LOG, validate
from unittest import TestCase, main

import install_carrier as h
import readonly_nbd as n
from test_monterey import Stream, option, request


class Member:
    def __init__(self):
        self.seeks = []

    def seek(self,off):
        if not h.START<=off<h.START+h.LENGTH:
            raise AssertionError('unrelated IPSW offset')
        self.off = off
        self.seeks.append(off-h.START)

    def read(self,count):
        if self.off+count>h.START+h.LENGTH:
            raise AssertionError('outside DMG')
        return b'x'*count


class CarrierTests(TestCase):
    def setUp(self):
        self.src = Member()
        self.disk = h.Carrier(self.src)

    def read(self,at,count):
        self.disk.seek(at)
        result = self.disk.read(count)
        self.assertEqual(len(result),count)
        return result

    def test_known_layout(self):
        a,b = h.layout()
        self.assertEqual(sha256(a+b).hexdigest(),
                         '598abb364f457813356a8bf195652580cfcee9dc21234724b876c52138527498')
        self.assertEqual(self.read(1024,512),self.read(h.BYTES-1024,512))
        self.assertEqual(self.read(1024,4),b'H+\0\4')
        self.assertEqual(self.read(h.BYTES-512,512),bytes(512))
        self.assertEqual(self.src.seeks,[])

    def test_bitmap(self):
        bits = self.read(h.BLOCK,h.BLOCKS//8)
        header = self.read(1024,512)
        block,total,free,end = struct.unpack_from('>IIII',header,40)
        self.assertEqual((block,total),(4096,3145728))
        self.assertEqual(end,(h.DATA+h.LENGTH+4095)//4096)
        self.assertEqual(sum(bin(b).count('1') for b in bits),total-free)
        self.assertEqual(bits[-1],1)
        self.assertEqual(total-free,end+1)

    def test_catalog_extent(self):
        leaf = self.read(113*h.BLOCK,h.BLOCK)
        self.assertEqual(struct.unpack_from('>bBH',leaf,8),(-1,1,4))
        start, = struct.unpack_from('>H',leaf,h.BLOCK-6)
        length, = struct.unpack_from('>H',leaf,start)
        self.assertEqual(leaf[start+8:start+2+length].decode('utf-16-be'),'System.dmg')
        data_fork = start+length+2+88
        size,_,blocks,addr,count = struct.unpack_from('>QIIII',leaf,data_fork)
        self.assertEqual((size,blocks,addr,count),(h.LENGTH,(h.LENGTH+4095)//4096,128,blocks))

    def test_intersections(self):
        self.assertEqual(self.read(h.DATA-512,1536),bytes(512)+b'x'*1024)
        self.assertEqual(self.disk.read(3),b'xxx')
        self.assertEqual(self.read(h.DATA+h.LENGTH-17,512),b'x'*17+bytes(495))
        self.assertEqual(self.read(h.DATA+h.LENGTH,4096),bytes(4096))
        self.assertEqual(self.src.seeks,[0,1024,h.LENGTH-17])

    def test_trailer(self):
        result = self.read(h.BYTES-1536,1024)
        self.assertEqual(result,bytes(512)+self.disk.tail[:512])
        self.assertFalse(self.src.seeks)

    def test_invalid_ranges(self):
        for pair in ((-1,1),(h.BYTES+1,0),(0,-1),(h.BYTES,1),(h.DATA,(1<<20)+1)):
            with self.assertRaises(ValueError):
                self.read(*pair)
        with self.assertRaises(ValueError):
            h.Carrier(BytesIO()).read(h.DATA+1)

    def test_wrong_release(self):
        with tempfile.TemporaryFile() as f:
            f.write(b'wrong release')
            f.seek(0)
            with self.assertRaises(ValueError):
                h.prepare(f)

    def test_wire(self):
        stats = dict(reads=0,bytes=0,rejected=0,disc=0)
        hello = struct.pack('>I',3)+option(1,b'test')
        conn = Stream(hello+request(0,h.DATA,512)+request(2,0,0))
        n.serve(conn,b'test',self.disk,h.BYTES,stats)
        self.assertTrue(conn.dst.getvalue().endswith(b'x'*512))
        self.assertEqual(stats,dict(reads=1,bytes=512,rejected=0,disc=1))
        with self.assertRaises(ValueError):
            n.serve(Stream(hello+request(1,h.DATA,512)),b'test',self.disk,h.BYTES,stats)
        self.assertEqual(stats['rejected'],1)
        self.assertEqual(self.src.seeks,[0])


class OfflineInspection(TestCase):
    def test_adb_line_endings(self):
        from inspect_target import decode
        import base64
        data = bytes(range(256))*16
        b64 = base64.encodebytes(data)
        self.assertEqual(decode(b64.replace(b'\n',b'\r\n')),data)
        self.assertEqual(decode(b64),data)
        with self.assertRaises(ValueError):
            decode(b'!'+b64)

    def test_progress(self):
        from check_install import shadow_progress
        raw = LOG.with_name('shadow-progress.log').read_text(encoding='ascii')
        points = shadow_progress(raw)
        self.assertEqual(len(points),4)
        reverse = '\n'.join(reversed(raw.splitlines()))
        for bad in (reverse,raw.splitlines()[0]+'\n',raw+'extra\n',
                    raw.replace('overlay_disk_KiB=','overlay_disk_KiB=99999999')):
            with self.assertRaises(ValueError):
                shadow_progress(bad)

    def test_stage(self):
        from inspect_target import guard
        valid = '/tmp/board-a1/m12'
        trial = './test.xYz123'
        shell = guard(valid,trial)
        self.assertIn('target.raw',shell)
        self.assertIn('test ! -e active',shell)
        self.assertIn('cat "$trial/identity"',shell)
        for stage in ('/dev/block/m12','/tmp/../m12',valid+'\n',valid+';sh',valid+'/..'):
            with self.assertRaises(ValueError):
                guard(stage,trial)
        for invalid in ('../test.xYz123',trial+'/..',trial+';',trial+'\n'):
            with self.assertRaises(ValueError):
                guard(valid,invalid)

    def test_metadata_read(self):
        from inspect_target import APFSBlocks, CAPACITY, BLOCK
        calls = []
        def fetch(start,length):
            calls.append((start,length))
            return bytes(BLOCK*length)
        reader = APFSBlocks(fetch)
        reader.seek(BLOCK)
        self.assertEqual(reader.read(BLOCK*2),bytes(BLOCK*2))
        self.assertEqual(reader.read(BLOCK),bytes(BLOCK))
        self.assertEqual(calls,[(1,2),(3,1)])
        for pos in (-BLOCK,BLOCK+1,CAPACITY,True):
            with self.assertRaises(ValueError):
                reader.seek(pos)
        for size in (0,1,4097,(1<<20)+BLOCK,-BLOCK):
            with self.assertRaises(ValueError):
                reader.read(size)
        reader.seek(CAPACITY-BLOCK)
        with self.assertRaises(ValueError):
            reader.read(2*BLOCK)
        self.assertEqual(len(calls),2)

    def test_short_and_excess_reads(self):
        from inspect_target import APFSBlocks, BLOCK
        reader = APFSBlocks(lambda n,c: b'')
        with self.assertRaisesRegex(ValueError,'short read'):
            reader.read(BLOCK)
        for calls,total in [(512,0),(1,32<<20)]:
            reader.calls,reader.total = calls,total
            with self.assertRaisesRegex(ValueError,'metadata budget'):
                reader.read(BLOCK)


class InstallationEvidence(TestCase):
    def setUp(self):
        self.rows = validate(LOG.read_text(encoding='ascii'))

    def reject(self):
        with self.assertRaises(ValueError):
            validate('\n'.join(map(json.dumps,self.rows)))

    def test_truncated_file(self):
        self.rows[0]['size'] -= 1
        self.reject()

    def test_nested_mount(self):
        self.rows[0]['inner'] = False
        self.reject()

    def test_metadata_warnings(self):
        self.rows[0]['disk_arbitration_failed'] = False
        self.reject()

    def test_dmgeject(self):
        self.rows[0]['eject'] = False
        self.reject()

    def test_manifest_not_present(self):
        self.rows[0]['digests'] = 0
        self.reject()

    def test_writes_on_read_trial(self):
        self.rows[0]['wr'] = 1
        self.reject()

    def test_read_totals(self):
        self.rows[0]['nbd'][1] += 512
        self.reject()

    def test_media_alias(self):
        self.rows[1]['target'] = self.rows[1]['source']
        self.reject()

    def test_unchecked_target(self):
        self.rows[1]['sequence'].remove('A1NX-0-817')
        self.reject()

    def test_target_geometry(self):
        self.rows[1]['geometry'] = [4096,262144]
        self.reject()

    def test_failed_attach_is_not_success(self):
        self.rows[1]['asr'] = 0
        self.rows[1]['sequence'][5] = 'A1ASR-0-989'
        self.reject()

    def test_missing_sip(self):
        self.rows[0]['sip'] = False
        self.reject()

    def test_missing_source_attempt(self):
        self.rows[1]['source_attempted'] = False
        self.reject()

    def test_unmounted_source(self):
        self.rows[1]['sequence'].remove('A1UH-0-2419')
        self.reject()

    def test_incomplete_fsck(self):
        self.rows[1]['fsck'].pop()
        self.reject()

    def test_volume_validated(self):
        self.rows[2]['source_validated'] = False
        self.reject()

    def test_missing_secondary(self):
        self.rows[2]['created'] = False
        self.reject()

    def test_replication_result(self):
        self.rows[2]['readonly_error'] = False
        self.reject()

    def test_unexpected_volume(self):
        self.rows[2]['volumes'].append(2)
        self.reject()

    def test_nested_source(self):
        self.rows[2]['inner'] = False
        self.reject()

    def test_changed_inventory(self):
        self.rows[2]['allocated'] = 4<<30
        self.reject()


    def test_shadow_device_alias(self):
        self.rows[3]['buffer'] = self.rows[3]['source']
        self.reject()

    def test_shadow_wrong_filesystem(self):
        self.rows[3]['new_hfs'] = False
        self.reject()

    def test_shadow_wrong_mount(self):
        self.rows[3]['mounted'] = False
        self.reject()

    def test_shadow_precondition(self):
        self.rows[3]['sequence'].remove('A1VIEW-0-799')
        self.reject()

    def test_shadow_missing_file(self):
        self.rows[3]['shadow'][1] = 0
        self.reject()

    def test_shadow_unmount(self):
        self.rows[3]['sequence'].remove('A1UB-0-1081')
        self.reject()

    def test_offline_volume(self):
        self.rows[3]['inventory']['volumes'][0]['role'] = 8
        self.reject()

    def test_changed_target(self):
        self.rows[3]['inventory']['unchanged'] = False
        self.reject()

    def test_foreign_field(self):
        self.rows[3]['inventory']['uuid'] = 'unexpected'
        self.reject()

    def test_extra_volume(self):
        self.rows[3]['inventory']['volumes'].append({})
        self.reject()

    def test_false_disconnect(self):
        self.rows[3]['nbd'][3] = 1
        self.reject()

    def test_unexplained_supervisor_status(self):
        self.rows[3].pop('child_wait')
        self.reject()

    def test_nonzero_child(self):
        self.rows[3]['child_wait'] = 1
        self.reject()

    def test_failed_asr(self):
        self.rows[3]['asr'] = 1
        self.rows[3]['sequence'][11] = 'A1ASR-1-989'
        self.reject()

    def test_unchecked_snapshot(self):
        self.rows[3]['snapshot_checked'] = False
        self.reject()

    def test_invalid_fsck_devices(self):
        self.rows[3]['verified_devices'][1] = '3s1'
        self.reject()

    def test_unexpected_group(self):
        self.rows[3]['inventory']['volumes'][1]['group'] = True
        self.reject()

    def test_fake_seal(self):
        self.rows[3]['inventory']['volumes'][1]['sealed'] = True
        self.reject()

    def test_missing_files(self):
        self.rows[3]['inventory']['volumes'][1]['objects'][0] -= 1
        self.reject()

    def test_unknown_metadata(self):
        self.rows[3]['inventory']['volumes'][1]['extra'] = 'unknown'
        self.reject()

    def test_readback_writes(self):
        self.rows[4]['wr'] = 1
        self.reject()

    def test_readback_uses_original(self):
        self.rows[4]['nbd'] = [1,512,0,1]
        self.reject()

    def test_readback_changed(self):
        self.rows[4]['same_disk'] = False
        self.reject()

    def test_readback_desktop(self):
        self.rows[4]['sizes'][-1] -= 1
        self.reject()

    def test_readback_mount(self):
        self.rows[4]['sequence'].remove('A1M-0-221')
        self.reject()


class BootEvidence(TestCase):
    def setUp(self):
        import check_install_boot as b
        self.row = json.loads(b.LOG.read_text(encoding='ascii'))
        self.validate = b.validate
        self.validate(self.row)

    def test_read_only_probe(self):
        self.row['wr'] = 1
        with self.assertRaises(ValueError):
            self.validate(self.row)

    def test_wrong_root(self):
        for root in ('md0','disk1s1','-'):
            self.row['root'] = root
            with self.assertRaises(ValueError):
                self.validate(self.row)

    def test_unobserved_events(self):
        self.row['events'].pop()
        with self.assertRaises(ValueError):
            self.validate(self.row)

    def test_launch_claim(self):
        self.row['launchd'] += 1
        with self.assertRaises(ValueError):
            self.validate(self.row)

    def test_changed_before_shutdown(self):
        self.row['same_disk'] = False
        with self.assertRaises(ValueError):
            self.validate(self.row)

    def test_unknown_arguments(self):
        from install_args import select
        for wrong in (bytes(4096),b'',bytes(108)+b'-v serial=3 rd=disk1s1\0'+bytes(3965)):
            with self.assertRaises(ValueError):
                select(wrong)


if __name__=='__main__':
    main()
