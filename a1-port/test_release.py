"""Negative controls for signed input identity, selectors and the scope of Apple APFS results."""
import json
from unittest import TestCase, main
from types import SimpleNamespace
from hashlib import sha256,sha384

import check_release as c
import release_volumes as r


class Inputs(TestCase):
    def test_member(self):
        raw = b'component'
        z = SimpleNamespace(read=lambda _:raw,getinfo=lambda _:SimpleNamespace(file_size=len(raw)))
        item = dict(Info={'Path':'test'},Trusted=True,Digest=sha384(raw).digest())
        manifest = {'file':item}
        digest = sha256(raw).hexdigest()
        self.assertEqual(r.member(z,manifest,'file',9,digest),raw)
        for size,stamp in [(8,digest),(9,'0'*64)]:
            with self.assertRaises(ValueError):
                r.member(z,manifest,'file',size,stamp)
        item['Trusted'] = False
        with self.assertRaises(ValueError):
            r.member(z,manifest,'file',9,digest)
        item['Trusted'] = True
        item['Digest'] = bytes(48)
        with self.assertRaises(ValueError):
            r.member(z,manifest,'file',9,digest)

    def test_carrier_rejects_substitutes(self):
        for data in [[],[('Base.img4',bytes(r.LENGTH))],[('Base.img4',bytes(r.LENGTH)),
                     ('System.img4',bytes(r.LENGTH))],[('other',b'')]*2]:
            with self.assertRaises(ValueError):
                r.carrier(data)

    def test_layout(self):
        self.assertEqual(len(r.record(2,0)),88)
        self.assertEqual(len(r.record(16,33)),248)
        self.assertEqual(r.BLOCK*r.BLOCKS,32<<20)

    def test_binding(self):
        helper = (c.ROOT/'release-test.sh').read_text(encoding='ascii')
        commands = [line.split("'")[1].split(';')[0] for line in helper.splitlines()
                    if line.strip().startswith("release_step './apfs_")]
        self.assertEqual(commands,[
            './apfs_checkdigest -q /mnt9/sbin/launchd',
            './apfs_checkdigest -q /mnt9/usr/libexec/configd',
            './apfs_checkseal -I /mnt8/Base.img4 /dev/rdisk${s}s1',
            './apfs_checkseal /dev/rdisk${s}s1',
            './apfs_sealvolume -y -S -p -T -R /mnt7/map.plist -I /mnt8/System.img4 /dev/rdisk${s}s2',
            './apfs_checkseal -I /mnt8/System.img4 /dev/rdisk${s}s2',
            './apfs_sealvolume -y -S -p -T -R /mnt8/mtree.txt -I /mnt8/System.img4 /dev/rdisk${s}s2',
            './apfs_checkseal -I /mnt8/System.img4 /dev/rdisk${s}s2',
            './apfs_sealvolume -n -p -T -R /mnt8/mtree.txt -I /mnt8/System.img4 /dev/rdisk${s}s2',
            './apfs_sealvolume -n -p -T -I /mnt8/System.img4 /dev/rdisk${s}s2',
            './apfs_checkseal /dev/rdisk${s}s2'])


class Records(TestCase):
    def setUp(self):
        self.record = c.validate(json.loads(c.LOG.read_text(encoding='ascii')))
        self.help,self.base,self.dry = self.record['sessions']

    def reject(self):
        with self.assertRaises(ValueError):
            c.validate(self.record)

    def test_apple_inventory(self):
        self.record['inputs']['base_root_matches'] = False
        self.reject()

    def test_changed_component(self):
        self.record['inputs']['unchanged'] = False
        self.reject()

    def test_wrong_carrier(self):
        self.record['inputs']['carrier_hash'] = '0'*64
        self.reject()

    def test_no_disk(self):
        self.help['rd'] = 1
        self.reject()

    def test_incomplete_terminal(self):
        self.base['fifo'][1] -= 1
        self.reject()

    def test_type_rejection(self):
        self.base['type_error'] = False
        self.reject()

    def test_no_signature_claim(self):
        steps = self.base['steps']
        steps[steps.index('A1SIGNED-65-1067')] = 'A1SIGNED-0-1067'
        self.reject()

    def test_unqualified_seal(self):
        self.base['steps'].remove('A1LOCAL-0-1164')
        self.reject()

    def test_missing_file_digest(self):
        self.base['steps'].remove('A1NET-0-873')
        self.reject()

    def test_nbd(self):
        self.base['nbd'][2] = 1
        self.reject()

    def test_wrong_slot(self):
        self.base['slot'] = 2
        self.reject()

    def test_base_mounted(self):
        self.base['sealed'] = False
        self.reject()

    def test_carrier_changed(self):
        self.dry['carrier_ok'] = False
        self.reject()

    def test_guest_error(self):
        self.dry['events'].append('panic')
        self.reject()

    def test_complete_blocks(self):
        self.dry['progress'][0] = 99
        self.reject()

    def test_mismatch(self):
        self.dry['mismatch'] = False
        self.reject()

    def test_no_persistent_seal(self):
        self.dry['still_unsealed'] = False
        self.reject()

    def test_base_hash(self):
        self.dry['disk_ok'] = False
        self.reject()

    def test_expected_identity(self):
        self.record['comparison']['expected_is_system'] = False
        self.reject()

    def test_inventory_changed(self):
        self.record['comparison']['volume_inventory_equal'] = False
        self.reject()

    def test_layer_write(self):
        self.dry['wr'] = 0
        self.reject()

    def test_diff(self):
        disk = SimpleNamespace(buf=bytes(131072),map={0:65536},base_hash=b'base')
        clone = SimpleNamespace(buf=bytearray(disk.buf),map=disk.map,base_hash=b'base')
        with self.assertRaises(ValueError):
            c.diff_blocks(disk,clone)
        clone.buf[65536+24] = 2
        self.assertEqual(c.diff_blocks(disk,clone),[0,2])
        clone.buf[65536+4096] = 1
        with self.assertRaises(ValueError):
            c.diff_blocks(disk,clone)

    def test_diff_metadata(self):
        disk = SimpleNamespace(buf=bytes(131072),map={0:65536},base_hash=b'base')
        clone = SimpleNamespace(buf=bytearray(disk.buf),map=disk.map,base_hash=b'base')
        clone.buf[48] = 1
        with self.assertRaises(ValueError):
            c.diff_blocks(disk,clone)


if __name__=='__main__':
    main()
