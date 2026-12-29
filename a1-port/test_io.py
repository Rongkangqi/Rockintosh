import copy
import json
import unittest

import check_io as io


class IOTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((io.BASE/'io.log').read_text())

    def test_profiles(self):
        for mode in self.data:
            io.validate(self.data[mode], mode=='rtc')

    def test_mutations(self):
        for name, value in [('status', 0),('disk_writes',1),('clock_reads',0),
                            ('virtio_notifications',1),('virtio_status',[0,4]),
                            ('audio_settings',[0,1]),('ecm_notifications_8B',0),
                            ('ecm_other_completions',1), ('configured_ports',list('1234')),
                            ('capture_bytes_after_header',{'ecm.pcap':64,'pci.pcap':0})]:
            with self.subTest(name=name):
                row = dict(self.data['rtc'])
                row[name] = value
                with self.assertRaises(ValueError):
                    io.validate(row,True)

    def test_unexpected_streams(self):
        for port in ['4','5']:
            row = copy.deepcopy(self.data['plain'])
            row['endpoints_by_port'][port].append(4)
            with self.assertRaises(ValueError):
                io.validate(row,False)


if __name__=='__main__':
    unittest.main()
