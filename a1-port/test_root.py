import copy
import json
import unittest

import check_root as c


class BSDRootTests(unittest.TestCase):
    def setUp(self):
        self.data=json.loads((c.BASE/'root.log').read_text())

    def test_report_roundtrip(self):
        self.assertEqual(json.loads(c.report(self.data)),self.data)
        for r in self.data['paired'].values():
            self.assertIsNone(c.coverage(r)[1])
            self.assertEqual(len(c.flow_times(r['flow'],r)),4)

    def test_missing_profile_or_duplicate(self):
        d=copy.deepcopy(self.data)
        d['paired'].pop('volume')
        with self.assertRaises(ValueError): c.validate(d)
        self.data['paired']['hfs']=self.data['base']['hfs']
        with self.assertRaises(ValueError): c.validate(self.data)

    def test_counter_or_control_changed(self):
        for key in ('failed','irq_samples','samples'):
            d=copy.deepcopy(self.data)
            d['base']['md'][key]=1
            with self.subTest(key=key),self.assertRaises(ValueError): c.validate(d)
        for key in ('reads','writes','user','svc','back'):
            d=copy.deepcopy(self.data)
            d['base']['hfs']['counts'][key]+=1
            with self.subTest(key=key),self.assertRaises(ValueError): c.validate(d)

    def test_handoff_does_not_pass_old_baseline(self):
        r=self.data['paired']['volume']
        r['states'][-1][4]=1
        self.assertEqual(c.coverage(r)[1],r['states'][-1][0])
        with self.assertRaises(ValueError): c.validate(self.data)

    def test_sample_integrity(self):
        for key in ('gap','device','kern','source','missing-zero'):
            d=copy.deepcopy(self.data)
            r=d['base']['volume']
            if key=='gap': r['states'].pop(-2)
            elif key=='device': r['states'][-1][3]=0
            elif key=='kern': r['states'][0][-1]=0
            elif key=='source': r['states'][0][1]='unknown'
            elif key=='missing-zero': r['calls'].pop('vnode_open')
            with self.subTest(key=key),self.assertRaises(ValueError): c.validate(d)

    def test_missing_or_unordered_resume(self):
        for key in ('order','missing','invalid','time','mismatch'):
            d=copy.deepcopy(self.data)
            r=d['paired']['md']
            f=r['flow']
            if key=='order': f[1],f[2]=f[2],f[1]
            elif key=='missing': f.pop(4)
            elif key=='invalid': f[-1]=f[-1].replace('invalid=0','invalid=1')
            elif key=='time': f[4]='A1FLOW resume vfs_init_io_attributes 0'
            elif key=='mismatch': r['calls']['vfs_init_io_attributes']=[1,2,2]
            with self.subTest(key=key),self.assertRaises(ValueError): c.validate(d)

    def test_unknown_input(self):
        with self.assertRaises(ValueError): c.rp.generate(b'bad header')
        with self.assertRaises(ValueError): c.parse('A1ROOT begin 6 35 7\n')


if __name__=='__main__': unittest.main()
