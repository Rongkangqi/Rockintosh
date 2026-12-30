from unittest import TestCase, main
import json

from check_m12_io import check_display_matches
from check_m12_mount import LOG, transport, validate


class MountedMedia(TestCase):
    def setUp(self):
        self.rows = validate(LOG.read_text(encoding='ascii'))

    def reject(self):
        with self.assertRaises(ValueError):
            validate('\n'.join(map(json.dumps,self.rows)))

    def test_arm_graphics(self):
        table = {name:dict(IOProviderClass='AppleARMIODevice',IONameMatch='paravirtualizedgraphics,'+suffix)
                 for name,suffix in [('AppleParavirtGPUARM','gpu'),('ParavirtMapperDevice','iosurface')]}
        items = [dict(IOKitPersonalities=table)]
        check_display_matches(items)
        table['AppleBochVGAFB'] = {}
        with self.assertRaises(ValueError):
            check_display_matches(items)
        del table['AppleBochVGAFB']
        table['AppleParavirtGPUARM']['IOProviderClass'] = 'IOPCIDevice'
        with self.assertRaises(ValueError):
            check_display_matches(items)

    def test_wrong_root(self):
        self.rows[0]['root'] = 'disk1s1'
        self.reject()

    def test_no_sip(self):
        self.rows[1]['sip'] = False
        self.reject()

    def test_incomplete_boot(self):
        self.rows[0]['events'].append('panic')
        self.reject()

    def test_protect_media(self):
        self.rows[1]['wr'] = 1
        self.reject()

    def test_disconnect(self):
        self.rows[2]['nbd'][3] = 0
        self.reject()

    def test_unmount(self):
        self.rows[0]['unmounted'] = False
        self.reject()

    def test_fifo(self):
        self.rows[1]['fifo'][1] -= 1
        self.reject()

    def test_echo(self):
        self.rows[1]['sequence'][-1] = 'echo A1END-$((7*127))'
        self.reject()

    def test_lengths(self):
        self.rows[0]['sizes'][-1] -= 1
        self.reject()

    def test_checksum(self):
        self.rows[1]['tools'][0][0] ^= 1
        self.reject()

    def test_execution_not_confirmed(self):
        self.rows[1]['sequence'][3] = 'A1X-0-713'
        self.reject()

    def test_policy(self):
        self.rows[1]['policy'][1] = False
        self.reject()

    def test_sealed(self):
        self.rows[0]['sealed'] = True
        self.reject()

    def test_media_order(self):
        self.rows[2] = self.rows[0]
        self.reject()

    def test_generic_failure(self):
        self.rows[1]['killed'] = 0
        self.reject()

    def test_role_not_just_a_name(self):
        self.rows[3]['roles'][0] = 0
        self.reject()

    def test_capacity(self):
        self.rows[5]['slots'] = 3
        self.reject()

    def test_no_limit_message(self):
        self.rows[5]['limit_hit'] = False
        self.reject()

    def test_guard(self):
        self.rows[3]['sequence'].pop(0)
        self.reject()

    def test_fsck(self):
        self.rows[3]['fsck'].pop()
        self.reject()

    def test_wrong_store(self):
        self.rows[4]['wrong_store'] = 1
        self.reject()

    def test_control_volume(self):
        self.rows[4]['roles'].append(4)
        self.reject()

    def test_server(self):
        line = 'reads=346 bytes=1408000 rejected=0 disc=1\n'
        self.assertEqual(transport(line),[346,1408000,0,1])
        for bad in ('',line*2,'noise '+line,line.replace('0 disc','-1 disc')):
            with self.assertRaises(ValueError):
                transport(bad)


if __name__=='__main__':
    main()
