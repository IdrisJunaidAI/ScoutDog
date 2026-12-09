"""Follow HTTP integration using real supervisors and mocked peripherals."""
import unittest
from unittest.mock import Mock
from following import Follower
from server import Dashboard
import test_direct_controls as direct


class FollowServerTests(unittest.TestCase):
    CLIENT = direct.DirectControlTests.CLIENT
    OWNER = direct.DirectControlTests.OWNER
    post = direct.DirectControlTests.post
    arm = direct.DirectControlTests.arm

    def setUp(self):
        direct.DirectControlTests.setUp(self)
        self.now = 10.0
        self.control.clock = lambda: self.now
        original_telemetry = self.driver.telemetry
        self.driver.telemetry = lambda: dict(original_telemetry(), head_position=[0,0,45])
        self.driver.set_gait_speed = Mock()
        self.husky = Mock()
        self.husky.status.return_value = {'connected': True, 'switching': False}
        self.husky.set_mode.return_value = 8
        self.follower = Follower(self.control, self.husky, clock=lambda: self.now)
        self.app.follower = self.follower
        self.app.husky = self.husky
        self.app.analyze_scene = lambda: Dashboard.analyze_scene(self.app)

    def start(self):
        self.arm()
        status, data = self.post('/api/follow/start')
        self.assertEqual(status,200,data)
        return data['follow_id']

    def test_follow_start_requires_current_owner_and_epoch(self):
        self.assertEqual(self.post('/api/follow/start')[0],409)
        epoch=self.arm()
        self.assertEqual(self.post('/api/follow/start',client='another_browser_client')[0],409)
        self.assertEqual(self.post('/api/follow/start',epoch=epoch-1)[0],409)
        self.assertEqual(self.post('/api/follow/start',control_epoch=epoch-1)[0],409)
        self.assertFalse(self.follower.active)
        self.husky.set_mode.assert_not_called()

    def test_follow_blocks_manual_patrol_mode_speed_and_scene_requests(self):
        self.start()
        cases=[('/api/action',{'action':'forward'}),('/api/action',{'action':'head_center'}),
               ('/api/drive/start',{}),('/api/arm',{}),('/api/initialize',{}),
               ('/api/patrol/start',{'task':'faces','walking':False}),
               ('/api/huskylens/mode',{'mode':'face_recognition'}),
               ('/api/gait',{'speed':'slow'}),('/api/vision/analyze',{})]
        for path,data in cases:
            with self.subTest(path=path,data=data):
                self.assertEqual(self.post(path,**data)[0],409)
        self.assertEqual(self.driver.commands,[])
        self.husky.set_mode.assert_called_once_with('object_recognition')
        self.patrol.start.assert_not_called()

    def test_patrol_worker_and_scene_analysis_block_follow_start(self):
        self.arm()
        for conflict in ['active','worker_busy','scene']:
            with self.subTest(conflict=conflict):
                self.patrol.active=conflict=='active'
                self.patrol.worker_busy=conflict=='worker_busy'
                self.vision.status.return_value={'busy':conflict=='scene'}
                self.assertEqual(self.post('/api/follow/start')[0],409)
                self.assertFalse(self.follower.active)
        self.husky.set_mode.assert_not_called()

    def test_stop_cancels_follow_and_invalidates_queued_start_and_heartbeat(self):
        run=self.start(); epoch=self.control.epoch
        self.assertEqual(self.post('/api/stop',client='another_browser_client')[0],200)
        self.assertFalse(self.follower.active)
        self.assertFalse(self.control.armed)
        self.assertEqual(self.post('/api/follow/start',epoch=epoch,control_epoch=epoch)[0],409)
        self.assertEqual(self.post('/api/heartbeat',epoch=epoch,follow_id=run)[0],409)
        self.assertEqual(self.driver.commands,[])

    def test_follow_heartbeat_checks_owner_run_and_browser_epoch(self):
        run=self.start(); epoch=self.control.epoch
        self.now+=.2
        self.assertEqual(self.post('/api/heartbeat',follow_id=run,client='another_browser_client')[0],409)
        self.assertEqual(self.follower.last_heartbeat,10.0)
        self.assertEqual(self.post('/api/heartbeat',follow_id=run+1)[0],409)
        self.assertEqual(self.follower.last_heartbeat,10.0)
        self.assertEqual(self.post('/api/heartbeat',follow_id=run,epoch=epoch-1)[0],409)
        self.assertEqual(self.post('/api/heartbeat',follow_id=run)[0],200)
        self.assertEqual(self.follower.last_heartbeat,self.now)
        self.assertEqual(self.control.last_heartbeat,self.now)

    def test_expired_browser_lease_cannot_restart_follow(self):
        self.arm(); self.now+=1.21
        self.assertEqual(self.post('/api/follow/start')[0],409)
        self.assertFalse(self.control.armed)
        self.assertFalse(self.follower.active)


if __name__ == '__main__': unittest.main()
