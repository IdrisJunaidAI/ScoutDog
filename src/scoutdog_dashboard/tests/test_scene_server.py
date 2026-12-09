"""Camera advice must be fresh and must never compete with motor control."""
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from control import ControlError
from server import Dashboard


class SceneServerTests(unittest.TestCase):
    def setUp(self):
        self.app = Dashboard.__new__(Dashboard)
        self.app.controller = SimpleNamespace(lock=threading.RLock(), epoch=4, armed=False, action=None)
        self.app.driver = SimpleNamespace(ready=True, initializing=False, busy=False, done=lambda: True)
        self.app.patrol = SimpleNamespace(active=False, worker_busy=False)
        self.app.follower = SimpleNamespace(active=False)
        self.app.vision_epoch = 4
        self.state = dict(busy=False, phase='ready', scene={'description': 'A chair.'},
                          scene_generation=1, generation=1, age_seconds=30, captured_at=20)
        self.app.vision = Mock()
        self.app.vision.status.side_effect = lambda: dict(self.state)

    def test_cannot_use_failed_or_replaced_result(self):
        for changes in [dict(phase='error'), dict(generation=2), dict(busy=True),
                        dict(age_seconds=None), dict(age_seconds=301), dict(age_seconds=-1)]:
            old = dict(self.state)
            self.state.update(changes)
            with self.subTest(changes=changes), self.assertRaises(ControlError):
                self.app.scene_for_watch()
            self.state = old

    def test_controls_changed_invalidates_old_scene(self):
        self.app.controller.epoch += 1
        with self.assertRaises(ControlError):
            self.app.scene_for_watch()

    def test_stationary_fresh_result_preserves_capture_timestamp(self):
        self.assertEqual(self.app.scene_for_watch(), {'scene': self.state['scene'], 'captured_at': 20})

    def test_analysis_refused_while_moving_or_ai_busy(self):
        for obj, attr, value in [(self.app.controller, 'armed', True),
                                 (self.app.controller, 'action', 'forward'),
                                 (self.app.driver, 'initializing', True),
                                 (self.app.driver, 'busy', True),
                                 (self.app.driver, 'done', lambda: False),
                                 (self.app.patrol, 'active', True),
                                 (self.app.patrol, 'worker_busy', True)]:
            original = getattr(obj, attr)
            setattr(obj, attr, value)
            with self.subTest(attr=attr), self.assertRaises(ControlError):
                self.app.analyze_scene()
            setattr(obj, attr, original)
        self.app.vision.request.assert_not_called()

    def test_analysis_records_current_control_generation(self):
        self.app.controller.epoch = 9
        self.app.analyze_scene()
        self.assertEqual(self.app.vision_epoch, 9)
        self.app.vision.request.assert_called_once()

    def test_uninitialized_motor_adapter_can_analyze_without_initialization(self):
        # Real PiDogAdapter.done() is false before initialization, even while idle.
        self.app.driver.ready = False
        self.app.driver.done = lambda: False
        self.app.analyze_scene()
        self.app.vision.request.assert_called_once()


if __name__ == '__main__':
    unittest.main()
