"""Offline regression checks for the disk builder and the USB evidence parser."""
from pathlib import Path
import unittest

import check_storage as c
import storage


class StorageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        s = Path(__file__).with_name('hfs.log').read_text(encoding='utf8')
        cls.serial, cls.trace = s.split('[QEMU trace]\n')

    def test_damage(self):
        image = storage.probe()
        c.gpt(image)
        for offset in (510, 512+16, 1024+32, 65503*512+32, 65535*512+16):
            with self.subTest(offset=offset):
                image[offset] ^= 1
                with self.assertRaises(ValueError):
                    c.gpt(image)
                image[offset] ^= 1

    def test_empty_hfs_required(self):
        for raw in (b'', bytes(storage.LENGTH * storage.SECTOR)):
            with self.assertRaises(ValueError):
                storage.probe(raw)

    def test_mount_is_required(self):
        self.assertEqual(len(c.inspect(self.serial, self.trace, True)), 20)
        for marker in ('BSD root: disk0s1', 'hfs: mounted A1EMPTY', 'Darwin Kernel Version'):
            with self.subTest(marker=marker), self.assertRaises(ValueError):
                c.inspect(self.serial.replace(marker, ''), self.trace, True)

    def test_command_pairing(self):
        for before, after in (
                ('command 40 lba 1\n', 'command 40 lba 3\n'),
                ('tag=0x13 len=16384', 'tag=0x12 len=16384'),
                ('tag=0x13 len=16384', 'tag=0x13 len=512'),
                ('status 0, tag 0x13', 'status 2, tag 0x13'),
                ('sector 2050, count 1', 'sector 2052, count 1'),
                ('scsi_disk_dma_command_READ', 'scsi_disk_dma_command_WRITE')):
            self.assertIn(before, self.trace)
            with self.subTest(before=before), self.assertRaises(ValueError):
                c.inspect(self.serial, self.trace.replace(before, after, 1), True)


if __name__ == '__main__':
    unittest.main()
