import unittest

import check_cores as c


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.log = (c.BASE/'cores.log').read_text(encoding='ascii')

    def test_independent_timer_cross_check(self):
        runs=c.validate(self.log)
        old, single, multi = runs[:3]
        self.assertEqual([s['vcval'] for s in old[3]], [32,0,0,0])
        for r in (single,multi):
            self.assertEqual([s['vcval'] for s in r[3]], [8]*4)
            self.assertEqual([s['pcval'] for s in r[3]], [8]*4)
        for r in (old,single,multi):
            self.assertEqual([g['ppi27'] for g in r[2]], [8]*4)
            self.assertEqual([g['ppi30'] for g in r[2]], [8]*4)
            self.assertEqual(sum(g['fiq'] for g in r[2]),64)

    def test_runtime_and_transfer(self):
        for old,new in [('index=1','index=2'), ('index=2','index=1'),
                        ('fiq=16','fiq=15'), ('irq=3','irq=2'),('ppi27=8','ppi27=9'),
                        ('ppi30=8','ppi30=7'), ('A1CORE 1 vbar 1 ','A1CORE 0 vbar 1 '),
                        ('A1CORE 0 unmask 4 ','A1CORE 0 unmask 1 '),('cpu=1 rd=1','cpu=1 rd=0')]:
            with self.subTest(old), self.assertRaises(ValueError):
                changed = self.log.replace(old,new,1)
                self.assertNotEqual(changed,self.log)
                c.validate(changed)

    def test_secondary_and_storage(self):
        head,tail=self.log.split('cpus=2 tcg=single\n')
        for old,new in [('cpu=1 irq=0','cpu=1 irq=1'),
                        ('A1CORE 1 unmask 0 ','A1CORE 1 unmask 1 '),
                        ('A1CORE 1 vbar ','A1CORE 1 missing '),('svc=0','svc=1'),
                        ('reads=0','reads=1'),('el0=0','el0=1'),('writes=0','writes=1'),
                        ('timeout=124','timeout=0')]:
            with self.subTest(old), self.assertRaises(ValueError):
                changed = tail.replace(old,new,1)
                self.assertNotEqual(changed,tail)
                c.validate(head+'cpus=2 tcg=single\n'+changed)

    def test_reject_extra_data(self):
        for bad in [self.log+'private\n',self.log[:-6],self.log.replace('errors=0','errors=1',1)]:
            with self.assertRaises(ValueError):
                c.validate(bad)


if __name__=='__main__':
    unittest.main()
