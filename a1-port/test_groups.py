"""Negative tests for APFS role assignment versus membership and guest tool results."""
import json
from types import SimpleNamespace
from unittest import TestCase, main

import check_groups as g


def volume(slot,name,role,group=None):
    ob = SimpleNamespace(apfs_fs_index=slot,apfs_num_snapshots=0,
                         apfs_volume_group_id=group if group is not None else bytes(16))
    return SimpleNamespace(name=name,role=role,object=ob)


def sample(left,right,system=1,data=64):
    return g.describe([volume(0,'Preboot',16),volume(1,'A1System',system,left),volume(2,'A1Data',data,right)])


class GroupEvidence(TestCase):
    def test_nonempty_pair(self):
        a = b'A'*16
        items,paired = sample(a,a)
        self.assertTrue(paired)
        self.assertEqual(items,[[0,'Preboot',16,False,0],[1,'A1System',1,True,0],[2,'A1Data',64,True,0]])

    def test_distinct_groups(self):
        self.assertFalse(sample(b'A'*16,b'B'*16)[1])

    def test_empty_group(self):
        self.assertFalse(sample(None,None)[1])

    def test_one_group(self):
        self.assertFalse(sample(b'A'*16,None)[1])

    def test_short_group_id(self):
        with self.assertRaises(ValueError):
            sample(b'A',b'A')

    def test_wrong_role(self):
        self.assertFalse(sample(b'A'*16,b'A'*16,448,640)[1])

    def test_unknown_name(self):
        with self.assertRaises(ValueError):
            g.describe([volume(0,'unexpected',16)])


class Measurements(TestCase):
    def setUp(self):
        self.rows = g.validate(g.LOG.read_text(encoding='ascii'))

    def reject(self):
        with self.assertRaises(ValueError):
            g.validate('\n'.join(map(json.dumps,self.rows)))

    def test_mixed_case(self):
        self.rows[0]['volumes'] = self.rows[1]['volumes']
        self.reject()

    def test_inferred_pair(self):
        self.rows[0]['paired'] = True
        self.reject()

    def test_missing_check(self):
        self.rows[1]['fsck'].pop()
        self.reject()

    def test_check_wrong_nodes(self):
        self.rows[0]['fsck'][1] = '1s1'
        self.reject()

    def test_discarded_input(self):
        self.rows[0]['fifo'][2] = 1
        self.reject()

    def test_incomplete_boot(self):
        self.rows[1]['events'].append('panic')
        self.reject()

    def test_scratch_safety(self):
        self.rows[1]['sequence'].remove('A1GUARD-0-451')
        self.reject()

    def test_raw_release(self):
        self.rows[-1]['same_disk'] = False
        self.reject()

    def test_read_only(self):
        self.rows[-1]['wr'] = 1
        self.reject()

    def test_missing_result(self):
        self.rows[-1]['name_read'] = False
        self.reject()

    def test_missing_policy_error(self):
        self.rows[-1]['untrusted'] = False
        self.reject()

    def test_tool_success(self):
        self.rows[-1]['group_code'] = 0
        self.reject()

    def test_seal_result(self):
        self.rows[-1]['unsealed'] = False
        self.reject()

    def test_check_order(self):
        self.rows[-1]['sequence'][-3:-1] = self.rows[-1]['sequence'][-3:-1][::-1]
        self.reject()


if __name__=='__main__':
    main()
