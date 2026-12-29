from pathlib import Path
import struct
import unittest

import check_quad as q
import quad_args


class QuadPanel(unittest.TestCase):
    def setUp(self):
        self.text=(Path(__file__).resolve().parent/'quad.log').read_text()

    def test_inputs(self):
        for wide in (False,True):
            data=quad_args.args(wide)
            self.assertEqual(struct.unpack_from('<I',data,0x68)[0],169312)
            self.assertEqual(struct.unpack_from('<Q',data,0x18)[0],4<<30)
            self.assertEqual(struct.unpack_from('<Q',data,0x478)[0],4<<30)
            self.assertEqual(struct.unpack_from('<2Q',data,0x40),(1280,720) if wide else (480,800))
        self.assertGreater(q.validate(self.text),0)

    def test_one_cpu(self):
        text=(q.BASE/'large.log').read_text()
        self.assertEqual(len(q.validate_large(text)),2)
        for a,b in [('pages16k=262144','pages16k=65536'),('service=5','service=0'),
                    ('guest=1280x720','guest=480x800'),('discarded=0','discarded=1')]:
            with self.subTest(change=a),self.assertRaises(ValueError):
                q.validate_large(text.replace(a,b,1))

    def test_menu(self):
        text=(q.BASE/'large-menu.log').read_text()
        self.assertEqual(len(q.validate_menu(text)),2)
        for a,b in [('profile=large','profile=quad'),('passed','failed'),('matched=2','matched=0')]:
            with self.subTest(change=a),self.assertRaises(ValueError):
                q.validate_menu(text.replace(a,b,1))

    def test_reject(self):
        for a,b in [('255671 free','255670 free'),('cpu=3','cpu=2'),
                    ('init=0','init=1'),('boot=20','boot=11'),('service=0','service=3'),
                    ('viewer_exit=124','viewer_exit=0'),
                    ('user=0','user=1'),('mismatches=0','mismatches=1'),
                    ('cleanup=verified',''),('writes=0','writes=1')]:
            self.assertIn(a,self.text)
            with self.subTest(change=a),self.assertRaises(ValueError):
                q.validate(self.text.replace(a,b,1))


if __name__=='__main__':
    unittest.main()
