import unittest
import check_menu as menu


class TestMenu(unittest.TestCase):
    def setUp(self):
        self.ui=(menu.BASE/'menu.log').read_text()
        self.boot=(menu.BASE/'menu-boot.log').read_text()

    def test_pair(self):
        report=menu.validate(self.ui,self.boot)
        self.assertEqual(len(report),2)
        self.assertGreater(min(r['submitted'] for r in report),0)

    def test_menu_failures(self):
        for before,after in [('action=2','action=0'),('demo','choose'),('action=1','action=0'),
                             ('matched=2','matched=1'),('dropped=0','dropped=1'),
                             ('DSI-1','HDMI-A-1'),('prepare','passed'),('passed','failed')]:
            self.assertIn(before,self.ui)
            with self.subTest(change=before),self.assertRaises(ValueError):
                menu.validate(self.ui.replace(before,after,1),self.boot)

    def test_boot_failures(self):
        for before,after in [('service=5','service=4'),('user=0','user=1'),
                             ('writes=0','writes=1'),('1280x720','480x800'),
                             ('mismatches=0','mismatches=1'),('cleanup=verified','')]:
            self.assertIn(before,self.boot)
            with self.subTest(change=before),self.assertRaises(ValueError):
                menu.validate(self.ui,self.boot.replace(before,after,1))

    def test_unrelated_pair(self):
        with self.assertRaises(ValueError):
            menu.validate(self.ui,(menu.BASE/'panel-local.log').read_text())
