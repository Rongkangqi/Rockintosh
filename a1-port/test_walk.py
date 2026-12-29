import tempfile
import unittest
from pathlib import Path

import check_walk as c


class WalkTests(unittest.TestCase):
    def setUp(self):
        self.raw=(c.BASE/'walk.log').read_text(encoding='ascii')

    def reject(self,old,new):
        self.assertIn(old,self.raw)
        with self.assertRaises(ValueError):
            c.validate(self.raw.replace(old,new,1))

    def test_capture(self):
        self.assertEqual(c.collect('console preamble\n'+self.raw+'=> reset\nnoise'),self.raw)
        self.assertEqual(c.table_crc(),0x56c998a2)
        self.assertEqual(len(c.validate(self.raw)),3)

    def test_integrity(self):
        self.reject('ca9da191','ca9da192')
        self.reject('56c998a2','56c998a3')
        self.reject('0a2c3dd2','0a2c3dd3')
        self.reject('50c18350:','50c18354:')
        self.reject('00002000 00000000 0000003e','00002000 00000000 0000003d')

    def test_separate_hvc_stop(self):
        self.reject('rc = 0x77','rc = 0x0')
        self.reject('0000000065ed4354','0000000065ed4358')
        self.reject('@A1P 0000000065ed5000','@A1P 0000000065ed6000')
        self.reject('2a702018: 000003ff','2a702018: 0000001a')
        self.reject('2a701100: 0000bfff','2a701100: 0400bfff')

    def test_counts(self):
        for word in ['0003e000','0003832d','00038319','00000010','00004dcf','00000f04']:
            self.reject(word,'00000000')
        self.reject('50c183c0: 00000f04 00000000 00000f04',
                    '50c183c0: 00000f04 00000000 00000f03')
        self.reject('50c183e0: 00000000','50c183e0: 00000001')

    def test_duplication(self):
        first=self.raw.split(c.START)[1]
        for n in (1,2,3,4):
            with self.assertRaises(ValueError):
                c.validate((c.START+first)*n)

    def test_foreign_data(self):
        self.reject('=> md.l 50c18300','unknown\n=> md.l 50c18300')
        self.reject('=> md.l 50c18100','=> md.l 50c18104')
        self.reject('KW1A','TEST')
        with self.assertRaises(ValueError):
            c.collect(self.raw.replace('=> md.l 50c18100','unknown\n=> md.l 50c18100'))

    def test_wrong_monitor(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            (p/'walk.bin').write_bytes(bytes(0x3f7e))
            with self.assertRaises(ValueError):
                c.verify(p)


if __name__=='__main__':
    unittest.main()
