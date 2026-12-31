"""Regression checks for the two negative 21G115 metadata trials."""
import json
from unittest import TestCase,main

import check_canonical as c


class Trials(TestCase):
    def setUp(self):
        self.rows = c.validate(c.LOG.read_text(encoding='ascii'))
        self.dry,self.apply = self.rows

    def reject(self):
        with self.assertRaises(ValueError):
            c.validate('\n'.join(map(json.dumps,self.rows)))

    def test_order(self):
        self.rows.reverse()
        self.reject()

    def test_no_dry_apply(self):
        self.apply['dry_reject'] = True
        self.reject()

    def test_disk_write(self):
        self.apply['wr'] = 1
        self.reject()

    def test_not_original(self):
        self.dry['source_ok'] = False
        self.reject()

    def test_copy_changed(self):
        self.apply['same_copy'] = False
        self.reject()

    def test_medium(self):
        self.apply['hfs'] = self.apply['apfs']
        self.reject()

    def test_count(self):
        self.dry['table'] -= 1
        self.reject()

    def test_no_exit(self):
        self.dry['steps'].pop()
        self.reject()

    def test_parse(self):
        self.apply['parse_failed'] = False
        self.reject()

    def test_first_line(self):
        self.apply['wrong_format'] = False
        self.reject()

    def test_no_tree(self):
        self.apply['scan_started'] = True
        self.reject()

    def test_no_success(self):
        self.apply['steps'][-3] = 'A1APPLY-0-1746'
        self.reject()

    def test_wrong_disk(self):
        data = ('create_plist_from_file:179: disk1s2 Cannot parse remapping dictionary '
                'from /mnt8/mtree.txt: Unexpected character # at line 1\n'
                'apfs_remap_records_fsroot:917: disk1s2 create_plist_from_file failed\n')
        for target in (1,2):
            row = dict(apfs=target)
            c.apply_observations(row,data)
            self.assertEqual(row['wrong_format'],target==1)
            self.assertEqual(row['parse_failed'],target==1)


if __name__=='__main__':
    main()
