"""Negative tests for the A1 wake, return and service matching records."""
import json
import unittest

import check_wait as w


class Wait(unittest.TestCase):
    def setUp(self):
        self.rows=json.loads((w.BASE/'wait.log').read_text(encoding='ascii'))

    def change(self,mode,kind,index,value):
        e=next(e for e in self.rows[mode]['events'] if e[0]==kind)
        old=e[index]
        self.assertNotEqual(old,value)
        e[index]=value
        with self.assertRaises(ValueError):
            w.validate(self.rows)
        e[index]=old

    def test_roundtrip(self):
        self.assertEqual(json.loads(w.encode(self.rows)),self.rows)

    def test_lookup(self):
        self.change('md','lookup',3,1)
        self.change('md','lookup',4,1)
        self.change('md','result',3,'ok')
        self.change('control','lookup',4,0)

    def test_pairing(self):
        for name in ('control','md','ports'):
            self.change(name,'dispatch',3,2)
            self.change(name,'prior',4,1)
            self.change(name,'resume',1,999999)
            self.change(name,'match',3,0)

    def test_return(self):
        ev=self.rows['ports']['events']
        ev.append(['service_return',ev[-1][1]+1])
        with self.assertRaises(ValueError): w.validate(self.rows)

    def test_status(self):
        for k in ('lost','alternate','other'):
            self.rows['md']['stats'][k]=1
            with self.assertRaises(ValueError): w.validate(self.rows)
            self.rows['md']['stats'][k]=0
        self.rows['md']['trace']['thread']['wait']['matched']=1
        with self.assertRaises(ValueError): w.validate(self.rows)

    def test_early_wake(self):
        for k in ('ports','md'):
            # Neither new trace should silently pass as the old baseline.
            with self.assertRaises(ValueError):
                w.origin.verify_boot(self.rows[k]['trace'],'md')
            self.change(k,'build',4,0)
            self.change(k,'match',4,0)

    def test_invalid_log(self):
        for line in ('result 0 1 arbitrary','data 0 0','peer -1 54 100','prior 1 2'):
            with self.assertRaises(ValueError):
                w.parse('A1WAIT start 0\nA1WAIT '+line+'\nA1WAIT end '+'0 '*11,False)


if __name__=='__main__':
    unittest.main()
