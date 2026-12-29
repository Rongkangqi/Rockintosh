import json
import unittest
from uuid import UUID

import boot_volume as b
import check_select as c


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.rows=json.loads((c.BASE/'select.log').read_text())
        self.menu=(c.BASE/'select-menu.log').read_text()

    def test_gpt(self):
        for sector in (512,4096):
            front,back=b.frame(sector)
            c.validate_gpt(front,back,sector)
            for part,pos in ((0,sector),(0,sector+16),(0,2*sector+128),
                             (1,len(back)-sector-1),(1,len(back)-sector+40)):
                with self.subTest(sector=sector,part=part,pos=pos),self.assertRaises(ValueError):
                    pair=[bytearray(front),bytearray(back)]
                    pair[part][pos]^=1
                    c.validate_gpt(*pair,sector)
        with self.assertRaises(ValueError):
            b.frame(1024)

    def test_selector_rejects_unknown(self):
        for kind,uid in (('match',UUID(int=0)),('absent',b.OTHER),('other',UUID(int=1))):
            with self.subTest(kind=kind),self.assertRaisesRegex(ValueError,'selector'):
                b.select(b'',b'',kind,uid)

    def test_bounds(self):
        for col,value in [(0,3),(1,2),(2,0),(1,c.LIMIT),(1,c.OFFSET+1)]:
            with self.subTest(field=col,value=value),self.assertRaises(ValueError):
                data=json.loads(json.dumps(self.rows))
                data[0]['reads'][-1][col]=value
                c.validate(data)

    def test_wrong_drive_or_missing_event(self):
        for i,a,z in [(0,'disk1s1','disk2s1'),(1,'extra=1','extra=0'),
                      (1,'paired=71','paired=70'),(1,'other=1','other=0'),
                      (1,'readonly=1','readonly=0'),(1,'cleanup=verified','cleanup=failed'),
                      (2,'mounts=0','mounts=1'),(2,'block=0','block=1'),
                      (3,'resource=1','resource=0'),(3,'vfs=0','vfs=1')]:
            with self.subTest(change=a):
                data=json.loads(json.dumps(self.rows))
                self.assertIn(a,data[i]['report'])
                data[i]['report']=data[i]['report'].replace(a,z,1)
                with self.assertRaises(ValueError):
                    c.validate(data)

    def test_control_and_success(self):
        runs=c.validate(self.rows)
        self.assertEqual([len(r) for r in runs],[64,64,36,36])
        self.assertGreater(c.validate_menu(self.menu),0)
        for i in range(4):
            with self.subTest(run=i),self.assertRaises(ValueError):
                c.validate(self.rows[:i]+self.rows[i+1:])

    def test_panel(self):
        for a,z in [('property=UUID','property=name'),('disk2s1','disk1s1'),
                    ('profile=select','profile=large'),('drives=2','drives=1'),
                    ('completed=73','completed=72'),('pages16k=262144','pages16k=65536'),
                    ('user=0','user=1'),('service=5','service=0'),('discarded=0','discarded=1')]:
            with self.subTest(change=a):
                self.assertIn(a,self.menu)
                with self.assertRaises(ValueError):
                    c.validate_menu(self.menu.replace(a,z,1))

    def test_prevent_raw_output(self):
        self.rows[0]['report']+='\nunknown diagnostic'
        with self.assertRaises(ValueError):
            c.validate(self.rows)
        with self.assertRaises(ValueError):
            c.validate_menu(self.menu+'\nprivate')


if __name__=='__main__':
    unittest.main()
