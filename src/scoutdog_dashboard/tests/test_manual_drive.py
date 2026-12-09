import sys
from pathlib import Path
import threading
import types
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from control import Controller, ControlError
from hardware import PiDogAdapter, update_range


class Driver:
    ready = True
    initializing = False
    error = None

    def __init__(self):
        self.commands = []
        self.continuous = []
        self.finished = True
        self.stops = 0
        self.sample = {'distance_cm': None, 'distance_at': -999, 'range_fault': None}

    def action(self, name, continuous=False):
        self.commands.append(name)
        self.continuous.append(continuous)
        self.finished = False

    def done(self): return self.finished
    def telemetry(self): return dict(self.sample)
    def stop(self):
        self.stops += 1
        self.finished = True


class ManualDriveTests(unittest.TestCase):
    def setUp(self):
        self.now = 10.0
        self.d = Driver()
        self.c = Controller(self.d, clock=lambda: self.now)
        self.checks = {'operator_present': True, 'calibrated': True}
        self.epoch = self.c.arm('operator', self.checks)
        self.c.posture = 'stand'

    def renew(self, seconds=.2):
        self.now += seconds
        self.c.heartbeat('operator', self.epoch)
        self.c.renew_hold('operator', self.epoch)

    def test_override_is_explicit_boolean_and_walking_only(self):
        with self.assertRaises(ControlError): self.c.command('operator', self.epoch, 'forward')
        for value, action in [(1, 'forward'), ('true', 'forward'), (None, 'forward'),
                              (True, 'stand'), (True, 'wag_tail')]:
            with self.subTest(value=value, action=action):
                with self.assertRaises(ControlError):
                    self.c.command('operator', self.epoch, action, allow_missing_range=value)
        self.assertEqual(self.d.commands, [])
        self.c.command('operator', self.epoch, 'forward', allow_missing_range=True)
        self.assertTrue(self.c.status()['range_override'])
        self.d.finished = True
        self.c.tick()
        self.assertTrue(self.c.armed)
        self.assertFalse(self.c.range_override)
        self.assertEqual(self.d.commands, ['forward'])

    def test_missing_echo_override_allows_reverse_and_turns_but_not_close_or_fault(self):
        for action in ['backward', 'turn_left', 'turn_right']:
            with self.subTest(action=action):
                self.setUp()
                with self.assertRaises(ControlError): self.c.command('operator', self.epoch, action)
                self.d.sample.update(distance_cm=20, distance_at=-100)
                with self.assertRaises(ControlError):
                    self.c.command('operator', self.epoch, action, allow_missing_range=True)
                self.d.sample.update(distance_cm=None, range_fault='reader stopped')
                with self.assertRaises(ControlError):
                    self.c.command('operator', self.epoch, action, allow_missing_range=True)
                self.d.sample['range_fault'] = None
                self.c.command('operator', self.epoch, action, allow_missing_range=True)
                self.assertEqual(self.d.commands, [action])
                self.assertTrue(self.c.range_override)
                self.c.tick()
                self.assertTrue(self.c.armed)

    def test_start_hold_requires_owner_epoch_standing_and_idle_driver(self):
        for owner, epoch in [('other', self.epoch), ('operator', self.epoch-1)]:
            with self.assertRaises(ControlError): self.c.start_hold(owner, epoch)
        self.c.posture = 'unknown'
        with self.assertRaises(ControlError): self.c.start_hold('operator', self.epoch)
        self.c.posture = 'stand'; self.d.finished = False
        with self.assertRaises(ControlError): self.c.start_hold('operator', self.epoch)
        self.d.finished = True; self.d.ready = False
        with self.assertRaises(ControlError): self.c.start_hold('operator', self.epoch)
        self.d.ready = True; self.d.error = 'servo fault'
        with self.assertRaises(ControlError): self.c.start_hold('operator', self.epoch)
        self.assertEqual(self.d.commands, [])

    def test_hold_repeats_many_cycles_only_while_both_leases_are_fresh(self):
        self.c.start_hold('operator', self.epoch)
        for _ in range(15):
            self.renew()
            self.d.finished = True
            self.c.tick()
        self.assertEqual(self.d.commands, ['forward'] * 16)
        self.assertEqual(self.d.continuous, [True] * 16)
        self.assertTrue(self.c.hold_forward)
        self.assertTrue(self.c.range_override)
        self.assertEqual(self.c.action_started, self.now)
        self.c.end_hold('operator', self.epoch)
        self.c.tick()
        self.assertFalse(self.c.armed)
        self.assertFalse(self.c.hold_forward)
        self.assertFalse(self.c.range_override)
        self.assertEqual(len(self.d.commands), 16)

    def test_expired_hold_disarms_even_with_fresh_browser_heartbeat(self):
        self.c.start_hold('operator', self.epoch)
        self.now += .61
        self.c.heartbeat('operator', self.epoch)
        self.d.finished = True
        self.c.tick()
        self.assertFalse(self.c.armed)
        self.assertFalse(self.c.hold_forward)
        self.assertEqual(self.d.commands, ['forward'])
        with self.assertRaises(ControlError): self.c.renew_hold('operator', self.epoch)

    def test_late_renewal_cannot_revive_hold_before_supervisor_tick(self):
        self.c.start_hold('operator', self.epoch)
        self.now += .61
        with self.assertRaises(ControlError): self.c.renew_hold('operator', self.epoch)
        self.assertFalse(self.c.armed)
        self.assertFalse(self.c.hold_forward)

    def test_hold_renewal_does_not_replace_browser_heartbeat(self):
        self.c.start_hold('operator', self.epoch)
        for _ in range(5):
            self.now += .2
            self.c.renew_hold('operator', self.epoch)
        self.now += .21
        with self.assertRaises(ControlError): self.c.renew_hold('operator', self.epoch)
        self.assertFalse(self.c.armed)
        self.assertFalse(self.c.hold_forward)

    def test_close_reading_blocks_even_when_stale_and_interrupts_active_hold(self):
        self.d.sample.update(distance_cm=20, distance_at=-100)
        with self.assertRaises(ControlError): self.c.start_hold('operator', self.epoch)
        self.assertEqual(self.d.commands, [])
        self.d.sample.update(distance_cm=100, distance_at=-100)
        self.c.start_hold('operator', self.epoch)
        self.d.sample.update(distance_cm=20, distance_at=self.now)
        self.c.tick()
        self.assertFalse(self.c.armed)
        self.assertFalse(self.c.hold_forward)
        self.assertEqual(self.c.posture, 'unknown')

    def test_range_fault_blocks_start_and_interrupts_hold(self):
        self.d.sample['range_fault'] = 'Ultrasonic sensor is starting'
        with self.assertRaises(ControlError): self.c.start_hold('operator', self.epoch)
        self.d.sample['range_fault'] = None
        self.c.start_hold('operator', self.epoch)
        self.d.sample['range_fault'] = 'OSError: reader stopped'
        self.c.tick()
        self.assertFalse(self.c.armed)
        self.assertFalse(self.c.hold_forward)
        self.assertIn('reader stopped', self.c.reason)

    def test_stop_release_driver_fault_and_rearm_clear_hold_state(self):
        for cause in ['stop', 'release', 'driver_fault']:
            with self.subTest(cause=cause):
                self.setUp()
                self.c.start_hold('operator', self.epoch)
                with self.assertRaises(ControlError): self.c.command('operator', self.epoch, 'sit')
                with self.assertRaises(ControlError): self.c.start_hold('operator', self.epoch)
                with self.assertRaises(ControlError): self.c.end_hold('other', self.epoch)
                if cause == 'stop': self.c.stop()
                elif cause == 'release': self.c.end_hold('operator', self.epoch)
                else:
                    self.d.error = 'servo write failure'
                    self.c.tick()
                self.assertFalse(self.c.armed)
                self.assertFalse(self.c.hold_forward)
                self.assertFalse(self.c.range_override)
                self.d.error = None
                self.c.arm('operator', self.checks)
                self.assertFalse(self.c.hold_forward)
                self.assertFalse(self.c.range_override)

    def test_per_cycle_timeout_still_stops_with_continuous_renewals(self):
        self.c.start_hold('operator', self.epoch)
        for _ in range(51):
            self.renew()
            self.c.tick()
        self.assertFalse(self.c.armed)
        self.assertFalse(self.c.hold_forward)
        self.assertIn('timed out', self.c.reason)
        self.assertEqual(self.d.commands, ['forward'])

    def test_sensor_reader_failure_preserves_last_close_distance(self):
        # Construct no hardware adapter or real robot_hat devices.
        adapter = PiDogAdapter.__new__(PiDogAdapter)
        adapter.read_lock = threading.Lock()
        adapter.range_ready = threading.Event()
        adapter.halt = threading.Event()
        adapter.readings = {'distance_cm': 20, 'distance_at': 5, 'range_fault': None}
        module = types.ModuleType('robot_hat')
        module.Pin = Mock()
        module.Ultrasonic = Mock(return_value=Mock(read=Mock(side_effect=OSError('lost reader'))))
        with patch.dict(sys.modules, {'robot_hat': module}): adapter._sensors()
        self.assertEqual(adapter.readings['distance_cm'], 20)
        self.assertEqual(adapter.readings['distance_at'], 5)
        self.assertIn('lost reader', adapter.readings['range_fault'])
        self.assertFalse(adapter.readings['distance_latest_valid'])
        self.assertTrue(adapter.range_ready.is_set())
        update_range(adapter.readings, -1, 6)
        self.assertIsNone(adapter.readings['range_fault'])
        self.assertEqual(adapter.readings['distance_cm'], 20)
        self.assertEqual(adapter.readings['distance_at'], 5)


if __name__ == '__main__': unittest.main()
