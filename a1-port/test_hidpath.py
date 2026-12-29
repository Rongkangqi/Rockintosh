import copy
import json
import unittest

import check_hidpath as c
import hid_map


class InputTest(unittest.TestCase):
    def setUp(self):
        self.data=json.loads((c.BASE/'input.log').read_text())

    def test_records(self):
        for name in c.NAMES:
            c.guard_check(self.data['guard'][name])
            c.validate(self.data[name],name)

    def test_guard(self):
        for key,val in [('ENXIO','reply'),('tainted=0','tainted=1'),
                        ('i2c=0','i2c=1'),('fts=absent','fts=active'),('dsi=enabled','dsi=off')]:
            r=copy.deepcopy(self.data['guard']['window'])
            r['lines']=[s.replace(key,val) for s in r['lines']]
            with self.assertRaises(ValueError):
                c.guard_check(r)

    def test_wrong_route(self):
        for name in c.NAMES:
            for field,value in [('ep',1),('size',8),('slot',0),('status','CC_STALL'),
                                ('residual',4),('input',[]),('name','press')]:
                row=copy.deepcopy(self.data[name])
                row['events'][3][field]=value
                with self.assertRaises(ValueError):
                    c.validate(row,name)

    def test_missing_guest_delivery(self):
        for name in c.NAMES:
            for i in range(5):
                row=copy.deepcopy(self.data[name])
                row['events'][i]['calls'].pop()
                with self.assertRaises(ValueError):
                    c.validate(row,name)

    def test_window(self):
        for original,wrong in [('active=0','active=1'),('seat_touch=0','seat_touch=1'),
                               ('acknowledged=2','acknowledged=3'),('DSI-1','HDMI-A-1')]:
            row=copy.deepcopy(self.data['window'])
            row['panel']=[s.replace(original,wrong) for s in row['panel']]
            with self.assertRaises(ValueError):
                c.validate(row,'window')

    def test_wrong_kernel(self):
        with self.assertRaises(ValueError):
            hid_map.generate(bytes(4096))


if __name__=='__main__':
    unittest.main()
