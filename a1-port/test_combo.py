"""Reject mismatched radio ordering, non-overlap, errors and unapproved data."""
from unittest import TestCase,main

import check_combo as c


class Radio(TestCase):
    def setUp(self):
        self.text=(c.BASE/'combo-bt-first.log').read_text(encoding='ascii')

    def test_both(self):
        c.manifest()
        for name in c.ORDERS:
            text=(c.BASE/('combo-'+name+'.log')).read_text(encoding='ascii')
            self.assertEqual(len(c.parse(text,name)),2)

    def test_counts_and_restore(self):
        for old,new in [('hci=6','hci=5'),('round=1','round=2'),('errors:0','errors:1'),
                        ('tainted=0','tainted=1'),('Not connected.','Associated'),
                        ('queries=12','queries=0'),('low=11','low=0'),
                        ('restore','skip'),(c.REPLY[0],'wrong reply')]:
            self.assertIn(old,self.text)
            with self.subTest(marker=old),self.assertRaises(ValueError):
                c.parse(self.text.replace(old,new,1),'bt-first')

    def test_interval(self):
        for old,new in [('begin_us=7337','begin_us=283221'),('end_us=283221','end_us=2121575')]:
            self.assertIn(old,self.text)
            with self.assertRaises(ValueError): c.parse(self.text.replace(old,new),'bt-first')

    def test_order_and_trailing(self):
        with self.assertRaises(ValueError): c.parse(self.text,'wifi-first')
        with self.assertRaises(ValueError): c.parse(self.text+'raw event\n','bt-first')
        with self.assertRaises(ValueError): c.parse(self.text.replace('Not connected.\n','',1),'bt-first')


if __name__=='__main__':
    main()
