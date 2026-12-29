import unittest
import check_local as c


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.sample=(c.BASE/'local.log').read_text(encoding='ascii')

    def test_pair(self):
        c.validate(self.sample)

    def test_reject_changes(self):
        for old,new in [('flags=02600000','flags=02600002'),('flags=02600000','flags=02400000'),
                        ('offline=lo','offline=eth0'),('stdin=null','stdin=tty'),('user=0','user=1'),
                        ('reads=65','reads=64'),('writes=0','writes=1'),('matched=1','matched=0'),
                        ('acknowledged=3','acknowledged=2'),('reports=5','reports=4'),
                        ('plugin=0','plugin=1'),('root=disk1s1','root=md0s1'),
                        ('cleanup=verified',''),('volatile=removed',''),('launch=plain','launch=scripted')]:
            with self.subTest(old=old,new=new):
                self.assertIn(old,self.sample)
                with self.assertRaises(ValueError): c.validate(self.sample.replace(old,new,1))

    def test_reject_overlap_or_private_output(self):
        bad=self.sample.splitlines()
        bad[15]='offline=lo stdin=null no_new_privs=1 offset=0'
        with self.assertRaises(ValueError): c.validate('\n'.join(bad))
        with self.assertRaises(ValueError): c.validate(self.sample+'private path\n')


if __name__=='__main__': unittest.main()
