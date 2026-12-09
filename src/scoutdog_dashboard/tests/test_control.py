import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from control import Controller, ControlError
from enable_owlsight import prepare
from sensors import packet, read_packet


class Driver:
    ready = True
    initializing = False
    error = None
    def __init__(self):
        self.commands = []
        self.stops = 0
        self.finished = True
        self.distance = 100
        self.sample_at = 10
    def stop(self): self.stops += 1; self.finished = True
    def done(self): return self.finished
    def action(self, name, continuous=False): self.commands.append(name); self.finished = False
    def telemetry(self): return {'distance_cm': self.distance, 'distance_at': self.sample_at}


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.now = 10
        self.driver = Driver()
        self.c = Controller(self.driver, clock=lambda: self.now)
        self.checks = {'operator_present': True, 'calibrated': True}
    def arm(self): return self.c.arm('browser-one', self.checks)
    def test_no_command_before_arm(self):
        with self.assertRaises(ControlError): self.c.command('browser-one',0,'stand')
        self.assertEqual(self.driver.commands,[])
    def test_checkboxes_required(self):
        with self.assertRaises(ControlError): self.c.arm('browser-one',{})
    def test_owner_is_enforced(self):
        epoch=self.arm()
        with self.assertRaises(ControlError): self.c.command('browser-two',epoch,'stand')
    def test_stale_epoch_after_stop(self):
        epoch=self.arm(); self.c.stop(); self.arm()
        with self.assertRaises(ControlError): self.c.command('browser-one',epoch,'stand')
    def test_disconnect_stops_and_disarms(self):
        epoch=self.arm(); self.c.command('browser-one',epoch,'stand'); self.now += 1.3; self.c.tick()
        self.assertFalse(self.c.armed); self.assertGreaterEqual(self.driver.stops,2)
    def test_heartbeat_cannot_revive_expired_lease(self):
        epoch=self.arm(); self.now += 1.3
        with self.assertRaises(ControlError): self.c.heartbeat('browser-one',epoch)
        self.assertFalse(self.c.armed)
    def test_queued_actions_rejected(self):
        epoch=self.arm(); self.c.command('browser-one',epoch,'stand')
        with self.assertRaises(ControlError): self.c.command('browser-one',epoch,'sit')
        self.assertEqual(self.driver.commands,['stand'])
    def test_walking_requires_standing(self):
        epoch=self.arm()
        with self.assertRaises(ControlError): self.c.command('browser-one',epoch,'forward')
    def stand(self):
        epoch=self.arm(); self.c.command('browser-one',epoch,'stand'); self.driver.finished=True; self.c.tick(); return epoch
    def test_obstacle_blocks_walk(self):
        epoch=self.stand(); self.driver.distance=20
        with self.assertRaises(ControlError): self.c.command('browser-one',epoch,'forward')
    def test_stale_range_blocks_walk(self):
        epoch=self.stand(); self.driver.sample_at=8
        with self.assertRaises(ControlError): self.c.command('browser-one',epoch,'forward')
    def test_short_echo_gap_expires_without_new_data(self):
        epoch=self.stand(); self.driver.sample_at=9.8
        self.c.command('browser-one',epoch,'forward')
        self.now=10.41; self.c.heartbeat('browser-one',epoch); self.c.tick()
        self.assertFalse(self.c.armed)
    def test_invalid_range_blocks_walk(self):
        epoch=self.stand()
        for distance in [float('nan'),float('inf'),-1,None,0,501]:
            self.driver.distance=distance
            with self.assertRaises(ControlError): self.c.command('browser-one',epoch,'forward')
    def test_new_obstacle_interrupts_walk(self):
        epoch=self.stand(); self.c.command('browser-one',epoch,'forward'); self.driver.distance=10; self.c.tick()
        self.assertFalse(self.c.armed); self.assertEqual(self.c.posture,'unknown')
    def test_unknown_action_rejected(self):
        epoch=self.arm()
        with self.assertRaises(ControlError): self.c.command('browser-one',epoch,'arbitrary_shell_command')
    def test_action_timeout(self):
        epoch=self.arm(); self.c.command('browser-one',epoch,'sit')
        for _ in range(self.c.ACTION_TIMEOUT + 1):
            self.now += 1; self.c.heartbeat('browser-one',epoch)
        self.c.tick(); self.assertFalse(self.c.armed)
    def test_rearming_during_motion_is_rejected(self):
        epoch=self.stand(); self.c.command('browser-one',epoch,'forward')
        with self.assertRaises(ControlError): self.arm()
        self.assertEqual(self.c.action,'forward')
    def test_continuous_flag_is_boolean_and_walking_only(self):
        epoch=self.stand()
        for value,action in [(1,'forward'),('true','forward'),(None,'forward'),(True,'stand'),(True,'head_center')]:
            with self.subTest(value=value,action=action):
                with self.assertRaises(ControlError): self.c.command('browser-one',epoch,action,continuous=value)
        self.assertEqual(self.driver.commands,['stand'])
        self.c.command('browser-one',epoch,'forward',continuous=True)
        self.assertEqual(self.driver.commands,['stand','forward'])
    def test_pause_requires_current_leased_owner(self):
        epoch=self.stand(); self.c.command('browser-one',epoch,'forward')
        stops=self.driver.stops
        for owner, supplied_epoch in [('browser-two',epoch),('browser-one',epoch-1)]:
            with self.assertRaises(ControlError): self.c.pause(owner,supplied_epoch,'Target lost.')
        self.assertEqual(self.driver.stops,stops)
        self.assertEqual(self.c.action,'forward')
        self.now += self.c.LEASE_SECONDS + .01
        with self.assertRaises(ControlError): self.c.pause('browser-one',epoch,'Target lost.')
        self.assertFalse(self.c.armed)
    def test_stop_or_pause_between_continuous_cycles_requires_pose_recovery(self):
        for operation in ('stop','pause'):
            with self.subTest(operation=operation):
                self.setUp(); epoch=self.stand(); self.driver.gait_open=True
                if operation=='stop': self.c.stop()
                else: self.c.pause('browser-one',epoch,'Paused between strides.')
                self.assertEqual(self.c.posture,'unknown')
    def test_pause_preserves_session_and_clears_hold_without_renewing_lease(self):
        epoch=self.stand(); self.c.start_hold('browser-one',epoch)
        heartbeat=self.c.last_heartbeat; commands=list(self.driver.commands)
        self.now += .2
        self.c.pause('browser-one',epoch,'Person is close enough.')
        self.assertTrue(self.c.armed)
        self.assertEqual((self.c.owner,self.c.epoch,self.c.last_heartbeat),('browser-one',epoch,heartbeat))
        self.assertIsNone(self.c.action)
        self.assertFalse(self.c.range_override)
        self.assertFalse(self.c.hold_forward)
        self.assertEqual(self.c.last_hold_heartbeat,0)
        self.assertEqual(self.c.posture,'unknown')
        self.assertEqual(self.c.events[0]['message'],'Person is close enough.')
        self.assertEqual(self.driver.commands,commands)
        self.now=heartbeat+self.c.LEASE_SECONDS+.01; self.c.tick()
        self.assertFalse(self.c.armed)
    def test_pause_invalidates_only_an_active_leg_pose(self):
        for action in ['stand','sit','lie','forward','backward','turn_left','turn_right','wag_tail','head_left',None]:
            with self.subTest(action=action):
                self.setUp(); epoch=self.stand()
                if action: self.c.command('browser-one',epoch,action)
                self.c.pause('browser-one',epoch,'Pause for observation.')
                expected='unknown' if action in (self.c.WALK|{'stand','sit','lie'}) else 'stand'
                self.assertEqual(self.c.posture,expected)
    def test_pause_waits_for_cancelled_worker_before_pose_recovery(self):
        epoch=self.stand(); self.c.command('browser-one',epoch,'forward')
        def asynchronous_stop(): self.driver.stops += 1
        self.driver.stop=asynchronous_stop
        self.c.pause('browser-one',epoch,'Target lost.')
        self.assertFalse(self.driver.done())
        with self.assertRaises(ControlError): self.c.command('browser-one',epoch,'stand')
        self.assertEqual(self.driver.commands,['stand','forward'])
        self.driver.finished=True
        self.c.command('browser-one',epoch,'stand')
        self.driver.finished=True; self.c.tick()
        self.assertEqual(self.c.posture,'stand')
        self.assertTrue(self.c.armed); self.assertEqual(self.c.epoch,epoch)
    def test_pause_failure_disarms_instead_of_allowing_more_motion(self):
        epoch=self.stand(); self.c.command('browser-one',epoch,'forward')
        def failed_stop(): raise RuntimeError('cancel failed')
        self.driver.stop=failed_stop
        with self.assertRaises(ControlError): self.c.pause('browser-one',epoch,'Target lost.')
        self.assertFalse(self.c.armed)
        self.assertEqual(self.c.posture,'unknown')
    def test_boot_patch_preserves_other_settings(self):
        original='camera_auto_detect=1\n[all]\ndtoverlay=googlevoicehat-soundcard\n'
        changed=prepare(original)
        self.assertIn('camera_auto_detect=0',changed)
        self.assertIn('dtoverlay=googlevoicehat-soundcard',changed)
        self.assertIn('dtoverlay=ov64a40,link-frequency=360000000',changed)
        self.assertEqual(prepare(changed),changed)
    def test_conflicting_overlay_rejected(self):
        with self.assertRaises(RuntimeError): prepare('camera_auto_detect=1\ndtoverlay=imx219\n')
    def test_huskylens_checksum(self):
        self.assertEqual(packet(0x2c),bytes.fromhex('55aa11002c3c'))
        class Bus:
            def __init__(self,data): self.data=iter(data)
            def read_byte(self,address): return next(self.data)
        self.assertEqual(read_packet(Bus(bytes.fromhex('55aa11002e3e')),float('inf')), (0x2e,b''))
        with self.assertRaises(ValueError): read_packet(Bus(bytes.fromhex('55aa11002e00')),float('inf'))


if __name__ == '__main__': unittest.main()
