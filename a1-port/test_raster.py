import tempfile
from pathlib import Path
import unittest

import check_raster as r


class RasterEvidence(unittest.TestCase):
    def setUp(self):
        self.text=(r.BASE/'raster.log').read_text(encoding='ascii')

    def reject(self,*changes):
        for a,b in changes:
            with self.subTest(field=a):
                self.assertIn(a,self.text)
                with self.assertRaises(ValueError):
                    r.validate(self.text.replace(a,b,1))

    def test_measured(self):
        self.assertEqual(r.validate(self.text),[76,77])

    def test_format(self):
        self.reject(('stride=1344','stride=1280'),('peak=2','peak=5'),('peak=0','peak=4'),
                    ('pixels=915840','pixels=0'),('bad=0','bad=1'),('trial=2','trial=1'))

    def test_device(self):
        self.reject(('rga_sync=32','rga_sync=31'),('query=2','query=0'),
                    ('tainted=0','tainted=1'),('device=rga','device=cpu'))

    def test_probe(self):
        self.reject(('power=0','power=1'),('input=absent','input=locked'),
                    ('probe_exit=3','probe_exit=0'),('payload=8','payload=7'),
                    ('source=pattern','source=rk628'),('stream=0','stream=1'))

    def test_presentation(self):
        self.reject(('matched=8','matched=7'),('pending=0','pending=1'),
                    ('presented=76','presented=75'),('edges=34650','edges=0'),
                    ('margins=19588800','margins=0'),('verified=77','verified=76'),
                    ('flat=29184000','flat=0'),('lit=106704','lit=0'))

    def test_boot(self):
        self.reject(('user=0','user=1'),('writes=0','writes=1'),
                    ('service=5','service=4'),('pages16k=262144','pages16k=65536'),
                    ('cleanup=verified','cleanup=failed'))

    def test_private_collection(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            bars,boot=self.text.split('\n---\n')
            (p/'rc').write_text('0')
            (p/'err').write_bytes(b'')
            (p/'standalone').write_text(bars+'\n')
            (p/'log').write_text(boot.replace('launch=scripted','result=./local.aBC123\nlaunch=scripted'))
            self.assertEqual(r.collect(p),self.text)
            (p/'log').write_text(boot+'unexpected private data\n')
            with self.assertRaises(ValueError):
                r.collect(p)


if __name__=='__main__':
    unittest.main()
