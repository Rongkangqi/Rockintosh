import copy
import json
import unittest

import check_wire as w


class DirectTests(unittest.TestCase):
    def setUp(self):
        self.sample=json.loads((w.BASE/'wire.log').read_text())

    def test_wire(self):
        w.validate(self.sample)

    def test_link(self):
        for key,idx in [('host',2),('host',3),('host',4),('ingress',1),('ingress',2),('ingress',5)]:
            record=copy.deepcopy(self.sample)
            record[key][idx]='absent'
            with self.subTest(key=key,idx=idx),self.assertRaises(ValueError): w.validate(record)

    def test_missing_msi(self):
        self.sample['signal_after_first']=False
        with self.assertRaises(ValueError): w.validate(self.sample)

    def test_rx(self):
        for key,value in [('rx_lengths',[72,106]),('captured',4),('sent',4)]:
            r=copy.deepcopy(self.sample)
            r['vm'][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError): w.validate(r)

    def test_reject_control(self):
        self.sample['vm']=json.loads((w.BASE/'network.log').read_text())['runs']['three']
        with self.assertRaises(ValueError): w.validate(self.sample)

    def test_repeat(self):
        row=json.loads((w.BASE/'wire-repeat.log').read_text())
        w.validate_repeat(row)
        for stage in ('before','after','late'):
            for key in ('rx','tx'):
                for field in ('used','shadow'):
                    changed=copy.deepcopy(row)
                    changed['queues'][stage][key][field]+=1
                    with self.subTest(stage=stage,key=key,field=field),self.assertRaises(ValueError):
                        w.validate_repeat(changed)
        row['wire']=self.sample
        with self.assertRaises(ValueError):
            w.validate_repeat(row)


if __name__=='__main__': unittest.main()
