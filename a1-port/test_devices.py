"""Reject partial traces and mismatched firmware layouts."""
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

import check_devices as d
import recovery


class DeviceTests(unittest.TestCase):
    def test_input(self):
        s = (d.HERE/'hid.log').read_text(encoding='utf8')
        for old, new in [('axis x, value 0x1450', 'axis x, value 0x1350'),
                         ('key qcode shift, down 1', 'key qcode shift, down 0'),
                         ('"id": "shift_up"', '"id": "unrelated"'),
                         ('CC_SHORT_PACKET', 'CC_STALL_ERROR'),
                         ('len 6', 'len 4'),
                         ('open by IOHIDEventDriver:', 'closed by IOHIDEventDriver:'),
                         ('epid 3', 'epid 2'),
                         ('INT EP 0x81', 'no endpoint')]:
            self.assertIn(old,s)
            a,b = s.replace(old,new).split('[QEMU trace]\n')
            b,c = b.split('[QMP]\n')
            with self.subTest(old=old), self.assertRaises(ValueError):
                d.hid(a,b,c)

    def test_md(self):
        s=(d.HERE/'md0.log').read_text(encoding='utf8')
        for mark in ('BSD root: md0','729088','mount-complete volume ramdisk'):
            with self.subTest(mark=mark), self.assertRaises(ValueError):
                d.md0(s.replace(mark,''))
        with TemporaryDirectory() as tmp:
            f=Path(tmp)/'input'
            f.write_bytes(b'not a restore ramdisk')
            with self.assertRaises(ValueError):
                recovery.payload(f)

    def test_wifi(self):
        s=(d.HERE/'radio.log').read_text()
        for mark in ('passive scan completed','cleanup rc=0','driver=mt7921e','5GHz='):
            with self.subTest(mark=mark), self.assertRaises(ValueError):
                d.wifi(s.replace(mark,''))

    def test_excerpts(self):
        with redirect_stdout(StringIO()):
            d.verify()


if __name__ == '__main__':
    unittest.main()
