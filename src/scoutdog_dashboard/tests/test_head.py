import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from head import HeadMotor, NEUTRAL, head_target, load_offsets


class HeadTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = Path(self.directory.name) / 'calibration.conf'
        self.db.write_text('head_servo_offset_list = [0.0, 0.0, 0.0]\n')
        self.bus = Mock()
        self.head = HeadMotor(self.db, bus=self.bus, address=0x14)

    def test_constructor_and_target_do_not_write_or_claim_physical_feedback(self):
        self.assertEqual(self.head.servo_positions, list(NEUTRAL))
        self.assertFalse(self.head.commanded)
        self.assertEqual(self.head.target('head_up'), [0, 0, 50])
        self.assertEqual(self.bus.mock_calls, [])

    def test_preview_target_calculation_requires_center_without_hardware(self):
        self.assertEqual(head_target(None, 'head_center'), [0,0,45])
        with self.assertRaises(ValueError): head_target(None, 'head_up')
        current=[0,0,45]
        self.assertEqual(head_target(current, 'head_down'), [0,0,40])
        self.assertEqual(current, [0,0,45])

    def test_first_write_requires_explicit_center(self):
        with self.assertRaises(ValueError):
            self.head.servo_write_all([0, 0, 50])
        self.bus.write_word_data.assert_not_called()
        self.head.servo_write_all(self.head.target('head_center'))
        self.assertTrue(self.head.commanded)

    def test_center_uses_verified_vendor_channel_and_word_order_only(self):
        self.head.servo_write_all(list(NEUTRAL))
        self.assertEqual([call.args for call in self.bus.write_word_data.call_args_list],
                         [(0x14, 0x24, 0x3301), (0x14, 0x26, 0x3301), (0x14, 0x25, 0x9901)])
        self.assertEqual(len(self.bus.mock_calls), 3)

    def test_increment_targets_and_limits(self):
        expected = {'head_up': [0,0,50], 'head_down': [0,0,40],
                    'head_left': [5,0,45], 'head_right': [-5,0,45],
                    'head_tilt_left': [0,5,45], 'head_tilt_right': [0,-5,45]}
        for action, target in expected.items():
            self.assertEqual(self.head.target(action), target)
        self.head.servo_positions = [30,20,65]
        for action in ('head_up','head_left','head_tilt_left'):
            self.assertEqual(self.head.target(action), [30,20,65])
        self.head.servo_positions = [-30,-20,30]
        for action in ('head_down','head_right','head_tilt_right'):
            self.assertEqual(self.head.target(action), [-30,-20,30])

    def test_saved_offsets_are_applied_without_modifying_calibration(self):
        content = 'head_servo_offset_list = [10, -5, 2]\n'
        self.db.write_text(content)
        head = HeadMotor(self.db, bus=self.bus, address=0x14)
        head.servo_write_all(list(NEUTRAL))
        for call, angle in zip(self.bus.write_word_data.call_args_list, (10,-5,47)):
            count = int((500 + (angle+90)/180*2000)/20000*4095)
            self.assertEqual(call.args[2], ((count & 255)<<8) | (count>>8))
        self.assertEqual(self.db.read_text(), content)

    def test_bad_calibration_and_targets_rejected_without_writes(self):
        for data in ('', 'head_servo_offset_list = [1, 2]',
                     'head_servo_offset_list = [True, 0, 0]',
                     'head_servo_offset_list = [21, 0, 0]'):
            self.db.write_text(data)
            with self.assertRaises(ValueError): load_offsets(self.db)
        for angles in ([0,0,66], [31,0,45], [0,-21,45], [0,0,float('nan')], [0,0]):
            with self.assertRaises(ValueError): self.head.servo_write_all(angles)
        self.bus.write_word_data.assert_not_called()

    def test_failed_write_does_not_claim_completed_position(self):
        self.bus.write_word_data.side_effect = OSError('mock I2C failure')
        with self.assertRaises(OSError): self.head.servo_write_all(list(NEUTRAL))
        self.assertFalse(self.head.commanded)
        self.assertEqual(self.head.servo_positions, list(NEUTRAL))

    def test_detected_alternate_hat_address_is_used_for_every_channel(self):
        head = HeadMotor(self.db, bus=self.bus, address=0x15)
        self.assertEqual(self.bus.mock_calls, [])
        head.servo_write_all(list(NEUTRAL))
        self.assertEqual([call.args[0] for call in self.bus.write_word_data.call_args_list],
                         [0x15, 0x15, 0x15])

    def test_address_is_required_and_rejects_unverified_devices(self):
        with self.assertRaises(TypeError): HeadMotor(self.db, bus=self.bus)
        for address in (0x32, 0, True, '0x14', 20.0, None):
            with self.assertRaises(ValueError):
                HeadMotor(self.db, bus=self.bus, address=address)
        self.assertEqual(self.bus.mock_calls, [])


if __name__ == '__main__':
    unittest.main()
