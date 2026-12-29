import struct
import tempfile
from pathlib import Path
import unittest

import check_mali as m
import gpu_args as args


class PresentationTests(unittest.TestCase):
    def setUp(self):
        self.log=(m.BASE/'mali.log').read_text(encoding='ascii')

    def test_frame_equivalence(self):
        a,b=m.validate(self.log)
        self.assertEqual(a['submitted']*480*800*4,a['full_bytes'])
        self.assertEqual(b['submitted']*1280*720*4,b['full_bytes'])
        for item in (a,b):
            self.assertLess(item['uploaded'],item['full_bytes'])

    def test_video_fields_only(self):
        original=args.volume.args('disk1s1',167212)
        wide=args.generate()
        self.assertEqual(len(wide),4096)
        self.assertEqual(wide[:0x38],original[:0x38])
        self.assertEqual(wide[0x50:],original[0x50:])
        self.assertEqual(struct.unpack_from('<6Q',wide,0x28),(0x51000000,1,5120,1280,720,32))
        with self.assertRaises(ValueError): args.landscape(wide)
        with self.assertRaises(ValueError): args.landscape(original[:-1])

    def test_reject_missed_or_corrupted_frame(self):
        for key in ('verified_frames','verified_pixels','presented','matched','uploaded',
                    'full','partial','full_equivalent','span_ms'):
            text=m.re.sub(r'\b'+key+r'=\d+',key+'=0',self.log,count=1)
            self.assertNotEqual(self.log,text)
            with self.subTest(key=key),self.assertRaises(ValueError): m.validate(text)

    def test_reject_wrong_path_or_layout(self):
        for old,new in [('Mali-G52','software'),('device=mali0','device=none'),
                        ('rgb=exact','rgb=wrong'),('mismatches=0','mismatches=1'),
                        ('480,270','480,269'),('265,480','266,480'),('1280x720','480x800'),
                        ('acknowledged=2','acknowledged=1'),('user=0','user=1'),
                        ('mounted=ramdisk','mounted=other'),('cleanup=verified','cleanup=unknown')]:
            self.assertIn(old,self.log)
            with self.subTest(old=old),self.assertRaises(ValueError):
                m.validate(self.log.replace(old,new,1))

    def test_private_paths_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            (p/'rc').write_text('0')
            (p/'err').write_bytes(b'')
            raw=self.log.replace('launch=scripted','result=./local.123456\nlaunch=scripted')
            (p/'log').write_text(raw)
            self.assertEqual(m.collect(p),self.log)
            (p/'log').write_text(raw+'extra data\n')
            with self.assertRaises(ValueError): m.collect(p)
            (p/'err').write_text('unexpected')
            with self.assertRaises(ValueError): m.collect(p)


if __name__=='__main__': unittest.main()
