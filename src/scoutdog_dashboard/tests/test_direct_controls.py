"""Exercise HTTP command routing without sockets, threads, or hardware adapters."""
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from control import Controller
from server import Handler
from test_manual_drive import Driver


class DirectControlTests(unittest.TestCase):
    CLIENT = 'direct_control_client'
    OWNER = 'session:' + CLIENT

    def setUp(self):
        self.driver = Driver()
        self.driver.initialize = Mock()
        self.control = Controller(self.driver, clock=lambda: 10.0)
        self.patrol = Mock(active=False, worker_busy=False)
        self.patrol.start.return_value = 7
        self.vision = Mock()
        self.vision.status.return_value = {'busy': False}
        self.app = SimpleNamespace(controller=self.control, driver=self.driver,
                                   patrol=self.patrol, follower=Mock(active=False), vision=self.vision, mode='robot')

    def post(self, path, **data):
        payload = dict(client=self.CLIENT, epoch=self.control.epoch,
                       control_epoch=self.control.epoch)
        payload.update(data)
        raw = json.dumps(payload).encode()
        handler = Handler.__new__(Handler)
        handler.server = SimpleNamespace(app=self.app)
        handler.path = path
        handler.headers = {'Host': 'localhost:8787', 'Origin': 'http://localhost:8787',
                           'X-Scout-CSRF': 'csrf', 'Content-Length': str(len(raw))}
        handler.rfile = io.BytesIO(raw)
        handler.get_session = Mock(return_value=('session', 'csrf'))
        handler.send_data = Mock()
        handler.do_POST()
        args = handler.send_data.call_args.args
        return args[1] if len(args) > 1 else 200, args[0]

    def arm(self):
        status, data = self.post('/api/arm', epoch=None)
        self.assertEqual(status, 200, data)
        self.control.posture = 'stand'
        return data['epoch']

    def test_direct_initialize_and_arm_need_no_checklist_payload(self):
        self.assertEqual(self.post('/api/initialize')[0], 200)
        self.driver.initialize.assert_called_once()
        epoch = self.arm()
        self.assertTrue(self.control.armed)
        self.assertEqual(epoch, self.control.epoch)
        self.assertEqual(self.driver.commands, [])

    def test_stop_invalidates_late_initialization_and_arming(self):
        previous = self.control.epoch
        self.assertEqual(self.post('/api/stop')[0], 200)
        for path in ['/api/initialize', '/api/arm']:
            with self.subTest(path=path):
                status, _ = self.post(path, epoch=None, control_epoch=previous)
                self.assertEqual(status, 409)
        self.driver.initialize.assert_not_called()
        self.assertFalse(self.control.armed)

    def test_stop_during_preparation_prevents_a_late_second_initialization(self):
        previous = self.control.epoch
        self.assertEqual(self.post('/api/initialize')[0], 200)
        self.driver.initializing = True
        self.assertEqual(self.post('/api/stop')[0], 200)
        self.assertEqual(self.post('/api/initialize', control_epoch=previous)[0], 409)
        self.driver.initialize.assert_called_once()
        self.assertGreater(self.driver.stops, 0)

    def test_manual_routes_allow_missing_echo_for_all_walking_actions(self):
        self.arm()
        for action in ['forward', 'backward', 'turn_left', 'turn_right']:
            with self.subTest(action=action):
                self.assertEqual(self.post('/api/action', action=action)[0], 200)
                self.assertTrue(self.control.range_override)
                self.driver.finished = True
                self.control.tick()
        self.assertEqual(self.driver.commands, ['forward', 'backward', 'turn_left', 'turn_right'])

    def test_posture_and_tail_commands_do_not_receive_invalid_override(self):
        self.arm()
        for action in ['stand', 'sit', 'lie', 'wag_tail']:
            self.assertEqual(self.post('/api/action', action=action)[0], 200)
            self.assertFalse(self.control.range_override)
            self.driver.finished = True
            self.control.tick()

    def test_manual_routes_still_block_close_readings_and_terminal_faults(self):
        self.arm()
        self.driver.sample.update(distance_cm=20, distance_at=-100)
        self.assertEqual(self.post('/api/action', action='turn_left')[0], 409)
        self.driver.sample.update(distance_cm=None, range_fault='reader stopped')
        self.assertEqual(self.post('/api/action', action='backward')[0], 409)
        self.assertEqual(self.driver.commands, [])

    def test_hold_release_disarms_and_old_renewals_cannot_restart_it(self):
        previous = self.arm()
        self.assertEqual(self.post('/api/drive/start')[0], 200)
        self.assertTrue(self.control.hold_forward)
        self.assertEqual(self.post('/api/drive/renew')[0], 200)
        self.assertEqual(self.post('/api/drive/stop')[0], 200)
        self.assertFalse(self.control.armed)
        self.assertFalse(self.control.hold_forward)
        self.assertEqual(self.post('/api/drive/renew', epoch=previous)[0], 409)
        self.assertEqual(self.post('/api/drive/start', epoch=previous)[0], 409)
        self.assertEqual(self.driver.commands, ['forward'])

    def test_active_patrol_excludes_manual_action_and_hold_start(self):
        self.arm()
        self.patrol.active = True
        self.assertEqual(self.post('/api/action', action='forward')[0], 409)
        self.assertEqual(self.post('/api/drive/start')[0], 409)
        self.assertEqual(self.driver.commands, [])

    def test_stop_invalidates_late_patrol_start(self):
        previous = self.control.epoch
        self.post('/api/stop')
        status, _ = self.post('/api/patrol/start', control_epoch=previous,
                              task='faces', walking=False)
        self.assertEqual(status, 409)
        self.patrol.start.assert_not_called()


if __name__ == '__main__': unittest.main()
