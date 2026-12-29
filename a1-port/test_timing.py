import unittest

import check_timing as t


class Timing(unittest.TestCase):
    def setUp(self):
        self.text=(t.BASE/'timing.log').read_text()

    def bad(self,old,new):
        self.assertIn(old,self.text)
        with self.assertRaises(ValueError):
            t.validate(self.text.replace(old,new,1))

    def test_procedures(self):
        results=t.validate(self.text)
        self.assertEqual([r[0]['done'] for r in results],[0,0,11,65,65])
        self.assertEqual(len(results[-1][1]),4)

    def test_accounting(self):
        self.bad('time=wall','time=ic2')
        self.bad('reads=11','reads=10')
        self.bad('done=65','done=64')
        self.bad('writes=0','writes=1')
        self.bad('el0=0','el0=1')
        self.bad('index=2','index=1')

    def test_vcpus(self):
        self.bad('cpu=1 irq=1','cpu=1 irq=0')
        self.bad('exception=5 count=3','exception=5 count=1')
        self.bad('unparsed=0','unparsed=1')
        self.bad('A1CORE 1 PE_cpu_machine_init 0','A1CORE 1 PE_cpu_machine_init 1')
        self.bad('disk1s1 mount-complete volume ramdisk','missing')


if __name__=='__main__':
    unittest.main()
