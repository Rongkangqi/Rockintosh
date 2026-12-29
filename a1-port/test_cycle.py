import unittest

import check_cycle as c


class CycleTests(unittest.TestCase):
    def setUp(self):
        self.log=(c.BASE/'cycle.log').read_text(encoding='ascii')

    def reject(self,a,b):
        self.assertIn(a,self.log)
        with self.assertRaises(ValueError):
            c.validate(self.log.replace(a,b,1))

    def test_launch_order(self):
        self.reject('A1-CYCLE-DISARMED 1','A1-CYCLE-DISARMED 2')
        self.reject('A1-CYCLE-PASS 2','A1-CYCLE-FAIL 2')
        self.reject('stage=retained next=2','stage=removed')
        self.reject('slot=2','slot=1')
        self.reject('next=0','next=2')

    def test_clock(self):
        self.reject('step=105','step=1')
        self.reject('step=105','step=10000')
        self.reject('offset=34','offset=10')
        self.reject('menu_at=19','menu_at=1')

    def test_ui(self):
        self.reject('touched=0','touched=1')
        self.reject('shown=12','shown=8')
        self.reject('expired=1','expired=0')
        self.reject('action=2','action=1')
        self.reject('mode=passed','mode=failed')

    def test_control(self):
        self.reject('stage=removed','stage=retained')
        with self.assertRaises(ValueError):
            c.validate(self.log+'A1-CYCLE-DISARMED 1\n')
        with self.assertRaises(ValueError):
            c.validate(self.log.rsplit('---',1)[0])

    def test_xnu(self):
        self.reject('root=disk2s1','root=disk1s1')
        self.reject('service=5','service=0')
        self.reject('mismatches=0','mismatches=1')
        self.reject('user=0','user=1')
        self.reject('writes=0','writes=1')
        self.reject('plugin=1','plugin=0')

    def test_integrity(self):
        self.reject('integrity=verified','integrity=changed')
        self.reject('base_init=1','base_init=0')
        self.reject('boot=changed','boot=same')
        self.reject('board=same','board=other')

    def test_full(self):
        self.assertEqual(c.validate(self.log),[(78,105),(78,108)])


if __name__=='__main__':
    unittest.main()
