import unittest

import check_hotplug as c


class HotplugTests(unittest.TestCase):
    def setUp(self):
        self.cold,self.late,self.normal=[
            (c.BASE/f'plug-{m}.log').read_text(encoding='ascii') for m in c.MODES]

    def reject(self,old,new='',mode='cold'):
        raw=getattr(self,mode)
        self.assertIn(old,raw)
        with self.assertRaises(ValueError):
            c.validate(raw.replace(old,new,1),mode)

    def test_release_and_reconnect(self):
        self.reject('ok=gone-t1\n')
        self.reject('usb_xhci_slot_disable slotid 1','usb_xhci_slot_disable slotid 2')
        self.reject('ok=add-k2\n')
        self.reject('round=2 opens=4','round=2 opens=2')

    def test_address_and_endpoints(self):
        self.reject('port 3','port 2')
        self.reject('epid 3','epid 1')
        self.reject('epid 3','epid 9',mode='late')
        self.reject('mounted=1 starts=0','mounted=1 starts=2',mode='late')

    def test_input_chain(self):
        self.reject('key qcode shift, down 0','key qcode shift, down 1')
        self.reject('input_event_sync\n')
        self.reject('send_absolute','send_key_full')
        self.reject('dispatch_driver','dispatch_service')
        self.reject('dispatch_service','dispatch_driver',mode='late')

    def test_timing(self):
        self.reject('A1HID ','A1HID 999999#')
        first=self.cold.split('A1HID ')[1].split()[0]
        self.reject('A1HID '+first,'A1HID 999999')

    def test_mount_and_kernel(self):
        self.reject('user=0','user=1')
        self.reject('mounts=1','mounts=0')
        self.reject('writes=0','writes=1')
        self.reject('end=1','end=0')
        self.reject('cleanup=removed\n')
        self.reject('inputs=verified','inputs=unknown')
        self.reject('ok=quit','ok=quit\nunexpected')

    def test_normal(self):
        self.reject('hits=0 end=1 counted=0','hits=1 end=1 counted=1',mode='normal')
        self.reject('timeout=1 opens=0','timeout=1 opens=2',mode='normal')
        self.reject('sent=0','sent=5',mode='normal')
        self.reject('epid 1','epid 3',mode='normal')
        with self.assertRaises(ValueError):
            c.validate(self.normal,'late')

    def test_positive(self):
        self.assertEqual([c.validate(data,mode) for data,mode in
                          zip((self.cold,self.late,self.normal),c.MODES)],[10,10,0])


if __name__=='__main__':
    unittest.main()
