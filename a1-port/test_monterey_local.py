"""Recovery cycle audit on public data only."""
from pathlib import Path
from unittest import TestCase, main

from check_monterey_local import usb_state, validate


class RecoveryBoot(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = Path(__file__).with_name('monterey-local.log').read_text(encoding='ascii')

    def reject(self, old, new):
        self.assertIn(old, self.raw)
        with self.assertRaises(ValueError):
            validate(self.raw.replace(old,new,1))

    def test_cycle(self):
        rows = validate(self.raw)
        self.assertEqual(len(rows),2)
        self.assertTrue(all(user>0 and frames>0 for user,frames,_ in rows))

    def test_safety(self):
        self.reject('A1-CYCLE-DISARMED 1','A1-CYCLE-DISARMED 2')
        self.reject('distinct=1','distinct=0')
        self.reject('base_init=1','base_init=0')
        self.reject('stage=removed','stage=retained')
        self.reject('integrity=verified','integrity=failed')
        self.reject('step=','step=-')
        with self.assertRaises(ValueError):
            validate(self.raw.rsplit('\n---\n',1)[0])

    def test_process(self):
        self.reject('"restore_running"','"panic"')
        self.reject('"rc":124','"rc":0')
        self.reject('"wr":0','"wr":1')
        self.reject('"root":"md0"','"root":"disk0"')
        self.reject('"svc":','"svc":-')

    def test_panel(self):
        self.reject('displayed=DSI-1','displayed=HDMI-A-1')
        self.reject('discarded=0','discarded=1')
        self.reject('"acknowledged":0','"acknowledged":1')
        self.reject('launch=panel-usb','launch=panel-local')
        self.reject('mode=restore','mode=selftest')

    def test_hid_claim(self):
        self.reject('[[2,[1]],[3,[1]]]','[[2,[1,3]],[3,[1]]]')
        self.reject('keyboard 0 tablet 0','keyboard 1 tablet 1')

    def test_reused_slot(self):
        prefix = ('usb_xhci_slot_address slotid 4, port 3\n'
                  'usb_xhci_ep_enable slotid 4, epid 1\n'
                  'usb_xhci_ep_enable slotid 4, epid 3\n')
        self.assertEqual(usb_state(prefix), [[3,[1,3]]])
        self.assertEqual(usb_state(prefix+'usb_xhci_ep_disable slotid 4, epid 3\n'), [[3,[1]]])
        self.assertEqual(usb_state(prefix+'usb_xhci_slot_disable slotid 4\n'), [])
        self.assertEqual(usb_state(prefix+'usb_xhci_slot_address slotid 4, port 2\n'), [[2,[]]])
        with self.assertRaises(ValueError):
            usb_state('usb_xhci_ep_enable slotid 8, epid 3\n')


if __name__=='__main__':
    main()
