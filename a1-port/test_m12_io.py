from pathlib import Path
import json
from unittest import TestCase, main
from check_m12_io import validate, packets


class VirtIOChecks(TestCase):
    def setUp(self):
        self.raw = Path(__file__).with_name('m12-io.log').read_text(encoding='ascii')
        self.rows = [json.loads(x) for x in self.raw.splitlines()]

    def invalid(self):
        with self.assertRaises(ValueError):
            validate('\n'.join(map(json.dumps, self.rows)))

    def test_confirmed(self):
        self.assertEqual(validate(self.raw),(18,18))

    def test_ack_without_buffers(self):
        for which in ('burst','late'):
            self.rows[2]['samples'][which]['kbd'][3:6] = [3,3,8]
        self.invalid()

    def test_disabled(self):
        self.rows[1]['samples']['user']['ptr'][0] = 0
        self.invalid()

    def test_network_activity(self):
        self.rows[2]['samples']['late']['nic'][3:6] = [1,1,8]
        self.invalid()

    def test_probe(self):
        self.rows[0]['samples']['mid']['snd'][1] = 0
        self.invalid()

    def test_missing_restored(self):
        self.rows[2]['events'].remove('restore_running')
        self.invalid()

    def test_combined_audio(self):
        self.rows[4]['samples']['user']['snd'][1] = 1
        self.invalid()

    def test_combined_pointer(self):
        self.rows[4]['samples']['burst']['ptr'][3:5] = [3,3]
        self.invalid()

    def test_combined_keyboard_loss_cannot_be_hidden(self):
        for key in ('burst','late'):
            self.rows[4]['samples'][key]['kbd'][3:6] = [18,18,20]
        self.invalid()

    def test_late_before_service(self):
        self.rows[5]['samples']['service']['ptr'][3:6] = [3,3,8]
        self.invalid()

    def test_late_full_count(self):
        self.rows[5]['queue_full'] += 1
        self.invalid()

    def test_qmp_errors(self):
        for raw in ['{"error":{},"id":"caps"}',
                    '{"id":"caps","return":{}}\n{"id":"caps","return":{}}']:
            with self.assertRaises(ValueError):
                packets(raw)


if __name__=='__main__':
    main()
