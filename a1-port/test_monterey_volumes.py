from pathlib import Path
import json
from unittest import TestCase, main
from monterey_volumes import validate as validate_layout, volume_info


class MediaTests(TestCase):
    def test_layout(self):
        rows = json.loads(Path(__file__).with_name('monterey-volumes.log').read_text())
        validate_layout(rows)
        for key,value in [('volumes',2),('role',64),('group',True),('snapshots',1)]:
            with self.assertRaises(ValueError):
                validate_layout([dict(rows[0],**{key:value}),rows[1]])

    def test_apfs_flags(self):
        import struct
        data = bytearray(4096)
        with self.assertRaises(ValueError):
            volume_info(data)
        struct.pack_into('<II4s',data,24,13,0,b'APSB')
        struct.pack_into('<Q',data,216,3)
        struct.pack_into('<H',data,964,64)
        data[1023] = 1
        self.assertEqual(volume_info(data),dict(role=64,group=True,snapshots=3))
        data[1023] = 0
        data[1024] = 1
        self.assertFalse(volume_info(data)['group'])


if __name__=='__main__':
    main()
