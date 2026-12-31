"""Enforce mtree path accounting and read-only sources for map generation."""
import json
from unittest import TestCase,main

import check_tree as c


class Tree(TestCase):
    def setUp(self):
        self.data = c.validate(json.loads(c.LOG.read_bytes()))

    def test_repeat(self):
        text = b'. type=dir inode=2 siblingid=0\na inode=7 siblingid=9\nb inode=7 siblingid=8'
        self.assertEqual(c.totals(text),dict(names=3,unique=2,hardlinks=1,linked_names=2,
                                            repeated=1,dirs=1,symlinks=0))
        for bad in [text.replace(b'inode=2',b'inode=4'),text.replace(b'=9',b'=8'),
                    text.replace(b'=9',b'=2'),text.replace(b'=9',b'=0'),text[:-1]]:
            with self.assertRaises(ValueError):
                c.totals(bad)

    def test_count(self):
        for k in self.data['inventory']:
            v = dict(self.data['inventory'])
            v[k] += 1
            with self.assertRaises(ValueError):
                c.check_inventory(v)

    def test_no_disk(self):
        self.data['tools']['rd'] += 1
        with self.assertRaises(ValueError):
            c.validate(self.data)

    def test_xml(self):
        self.data['tools']['xml'] = False
        with self.assertRaises(ValueError):
            c.validate(self.data)

    def test_tmp(self):
        self.data['tools']['tmp'] = False
        with self.assertRaises(ValueError):
            c.validate(self.data)

    def test_usage(self):
        self.data['tools']['steps'][1] = 'A1USAGE-127-303'
        with self.assertRaises(ValueError):
            c.validate(self.data)

    def test_commands(self):
        helper = c.LOG.with_name('release-test.sh').read_text(encoding='ascii')
        self.assertEqual(helper.count('/usr/sbin/mtree'),1)
        self.assertIn('(set -C;/usr/sbin/mtree -m /mnt7/map.plist -f /mnt8/mtree.txt '
                      '-p /mnt9 >/mnt7/log 2>&1)',helper)
        steps = ['mount_apfs -o rdonly /dev/disk${s}s2 /mnt9','release_tree || :']
        self.assertLess(*map(helper.index,steps))
        begin = helper.index('release_tree() {')
        end = helper.index('release_system() {')
        body = helper[begin:end]
        order = [body.index(x) for x in ['/sbin/mount_tmpfs','/usr/sbin/mtree','/usr/bin/plutil -lint',
                                         '/sbin/umount /mnt9','./apfs_sealvolume','./apfs_checkseal']]
        self.assertEqual(order,sorted(order))
        for key in ['A1BUILD 2134','A1LINT 2328','A1UM 970','A1SEAL 2425']:
            self.assertIn(key+' ||',body)


if __name__=='__main__':
    main()
