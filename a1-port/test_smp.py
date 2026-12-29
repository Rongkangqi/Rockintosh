import unittest

import check_smp as s


class ProcessorTests(unittest.TestCase):
    def setUp(self):
        self.log = (s.BASE/'smp.log').read_text(encoding='ascii')

    def test_controls_and_storage(self):
        a,b,c,d,e = s.validate(self.log)
        for totals, cpu, gic in (a,b):
            self.assertEqual(sum(core['irq'] for core in cpu), 6)
            self.assertEqual(sum(core['pending'] for core in gic), 6)
        self.assertEqual(c[0]['reads'], 65)
        self.assertEqual([x[0]['reads'] for x in (d,e)], [0,0])
        self.assertTrue(all(x[1][1]['hvc'] for x in (d,e)))

    def test_dropped_or_misdirected_irq(self):
        for field in ('irq','generated','pending','ack','eoi'):
            with self.subTest(field=field), self.assertRaises(ValueError):
                s.validate(self.log.replace(field+'=3',field+'=2',1))

    def test_secondary_must_really_run(self):
        for old,new in [('cpu=1 irq=0 hvc=1','cpu=1 irq=0 hvc=0'),
                        ('cpu=1 generated=0','cpu=0 generated=0'), ('svc=0','svc=1'),
                        ('smc=2','smc=0'), ('el0=0','el0=1'), ('reads=65','reads=0'),
                        ('errors=0','errors=1'), ('writes=0','writes=1'),
                        ('PCI configuration end',''), ('timeout=124','timeout=0')]:
            with self.subTest(old=old), self.assertRaises(ValueError):
                x = self.log.replace(old,new,1)
                self.assertNotEqual(x,self.log)
                s.validate(x)

    def test_reject_spliced_records(self):
        primary, dual = self.log.split('cpus=2 tcg=single\n')
        for bad in [self.log + 'extra\n', primary, primary + dual,
                    primary.replace('cpus=1 tcg=single','cpus=2 tcg=multi')+
                    'cpus=2 tcg=single\n'+dual, self.log.replace('sec=5 ', 'sec=1 ', 1)]:
            with self.assertRaises(ValueError):
                s.validate(bad)

    def test_reject_unsupported_topology(self):
        for n in (0,1,3,5,16):
            with self.assertRaises(ValueError):
                s.smp_tree.extend(bytes(167212), b'', n)


if __name__ == '__main__':
    unittest.main()
