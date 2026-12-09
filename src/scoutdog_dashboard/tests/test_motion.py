import sys
from pathlib import Path
import threading
import unittest
from unittest.mock import Mock, patch
import types
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hardware import PiDogAdapter, PreviewDog, GAIT_SPEEDS, update_range


class FakeMotor:
    def __init__(self, callback=None):
        self.servo_positions = [0, 0]
        self.writes = []
        self.callback = callback
    def servo_write_all(self, angles):
        self.writes.append(angles)
        if self.callback:
            self.callback()


class MotionTests(unittest.TestCase):
    def driver(self):
        # Construct no physical sensor or hardware object in these tests.
        d = PiDogAdapter.__new__(PiDogAdapter)
        d.motion_lock = threading.RLock()
        d.motion_cancel = threading.Event()
        d.cancel_init = threading.Event()
        d.halt = threading.Event()
        d.error = None
        d.busy = True
        d.ready = True
        d.initializing = False
        d.gait_speed = 'normal'
        d.gait_open = False
        d.head = None
        d.legs = types.SimpleNamespace(servo_list=[types.SimpleNamespace(address=0x15)])
        return d

    def test_interpolation_reaches_target_with_bounded_steps(self):
        d = self.driver(); motor = FakeMotor()
        d._move(motor, [[4, -4]], 100)
        self.assertEqual(motor.writes, [[2.0, -2.0], [4.0, -4.0]])
        self.assertTrue(d.done())

    def test_stop_before_action_prevents_all_writes(self):
        d = self.driver(); motor = FakeMotor(); d.stop()
        d._move(motor, [[10, 10]], 100)
        self.assertEqual(motor.writes, [])
        self.assertTrue(d.done())

    def test_stop_during_action_prevents_remaining_frames(self):
        d = self.driver(); motor = FakeMotor(callback=d.stop)
        d._move(motor, [[10, 10], [20, 20]], 100)
        self.assertEqual(len(motor.writes), 1)
        self.assertEqual(motor.servo_positions, [2.0, 2.0])

    def test_driver_write_failure_latches_error(self):
        d = self.driver()
        def fail(): raise OSError('test bus failure')
        motor = FakeMotor(callback=fail)
        d._move(motor, [[10, 10]], 100)
        self.assertIn('test bus failure', d.error)
        self.assertEqual(len(motor.writes), 1)
        self.assertFalse(d.busy)

    def test_missing_echo_does_not_fabricate_freshness(self):
        data = {'distance_cm': None, 'distance_at': -999}
        update_range(data, 80, 10)
        update_range(data, -1, 10.1)
        self.assertEqual(data['distance_at'], 10)
        self.assertEqual(data['distance_cm'], 80)
        self.assertFalse(data['distance_latest_valid'])
        update_range(data, 15, 10.2)
        self.assertEqual(data['distance_cm'], 15)
        self.assertEqual(data['distance_at'], 10.2)

    def test_battery_reader_skips_active_movement(self):
        d=self.driver(); d.read_lock=threading.Lock(); d.readings={}
        device=types.ModuleType('robot_hat.device'); device.get_battery_voltage=Mock(return_value=8.2)
        with patch.dict(sys.modules, {'robot_hat.device':device}), patch.object(d.halt,'wait',side_effect=lambda _: d.halt.set()):
            d._battery()
        device.get_battery_voltage.assert_not_called()

    def test_battery_failure_does_not_latch_motor_fault(self):
        d=self.driver(); d.busy=False; d.initializing=False; d.read_lock=threading.Lock(); d.readings={}
        device=types.ModuleType('robot_hat.device'); device.get_battery_voltage=Mock(side_effect=OSError('ADC unavailable'))
        with patch.dict(sys.modules, {'robot_hat.device':device}), patch.object(d.halt,'wait',side_effect=lambda _: d.halt.set()):
            d._battery()
        self.assertIsNone(d.error)
        self.assertIsNone(d.readings['battery_v'])
        self.assertIn('ADC unavailable',d.readings['battery_error'])

    def test_gait_uses_constant_cadence_and_finishes_in_stand(self):
        d=self.driver(); motor=FakeMotor(); segments=[]
        def segment(motor,target,duration,ease=False):
            segments.append((target,duration,ease)); motor.servo_positions=list(target); return True
        d._segment=segment
        d._move_gait(motor,[[2,2],[3,5],[8,6],[2,2]],[0,0])
        self.assertEqual(len({x[1] for x in segments[1:-1]}),1)
        self.assertTrue(segments[0][2]); self.assertTrue(segments[-1][2])
        self.assertEqual(motor.servo_positions,[0,0]); self.assertFalse(d.busy)

    def test_stopped_gait_does_not_command_resting_pose(self):
        d=self.driver(); motor=FakeMotor(); d._segment=Mock(side_effect=[True,False])
        d._move_gait(motor,[[2,2],[3,5],[8,6]],[0,0])
        self.assertEqual(d._segment.call_count,2); self.assertFalse(d.busy)

    def test_three_contiguous_cycles_only_return_to_stand_at_final_exit(self):
        d=self.driver(); motor=FakeMotor(); segments=[]; now=[0.0]
        frames=[[20,20],[22,24],[21,21]]; rest=[0,0]
        def segment(motor,target,duration,ease=False):
            segments.append((list(target),duration,ease,now[0]))
            now[0]+=duration; motor.servo_positions=list(target); return True
        d._segment=segment
        for continuous in (True,True,False):
            d.busy=True; d._move_gait(motor,frames,rest,'normal',continuous)
            self.assertEqual(d.gait_open,continuous)
        self.assertEqual([s[0] for s in segments],frames*3+[rest])
        self.assertTrue(segments[0][2]); self.assertTrue(segments[-1][2])
        self.assertFalse(segments[3][2]); self.assertFalse(segments[6][2])
        self.assertAlmostEqual(segments[3][1],.01)
        self.assertAlmostEqual(segments[6][1],.01)
        self.assertEqual(motor.servo_positions,rest)
        self.assertTrue(all(b[3]>a[3] for a,b in zip(segments,segments[1:])))

    def test_stop_during_continuous_cycle_clears_open_gait_and_skips_rest(self):
        d=self.driver(); d.gait_open=True
        motor=FakeMotor(callback=d.stop)
        d._move_gait(motor,[[2,2],[5,5],[3,3]],[0,0],'normal',True)
        self.assertEqual(len(motor.writes),1)
        self.assertFalse(d.gait_open)
        self.assertFalse(d.busy)

    def test_completed_continuous_cycle_stop_and_leg_posture_clear_open_gait(self):
        d=self.driver(); d.busy=False; d.gait_open=True
        d.stop(); self.assertFalse(d.gait_open)
        d.gait_open=True; d.legs=FakeMotor(); d.actions={'stand':([[0,0]],'legs')}
        with patch('hardware.threading.Thread'):
            d.action('stand')
        self.assertFalse(d.gait_open)

    def test_timed_segment_stop_cancels_future_writes(self):
        d=self.driver(); motor=FakeMotor(callback=d.stop)
        self.assertFalse(d._segment(motor,[10,10],.1))
        self.assertEqual(len(motor.writes),1)

    def test_delayed_write_does_not_cause_catchup_burst(self):
        d=self.driver(); now=[0.0]; writes=[]; waits=[]
        def write():
            writes.append(now[0]); now[0] += .05 if len(writes)==1 else .001
        def wait(delay):
            waits.append(delay); now[0] += delay; return False
        motor=FakeMotor(callback=write)
        with patch('hardware.time.monotonic',side_effect=lambda:now[0]), patch.object(d.motion_cancel,'wait',side_effect=wait):
            d._segment(motor,[10,10],.1)
        self.assertGreaterEqual(waits[0],.0099)
        self.assertTrue(all(b-a >= .0099 for a,b in zip(writes,writes[1:])))

    def test_gait_presets_keep_constant_phase_and_vendor_speed_ceiling(self):
        # Match the recorded forward-frame count, largest delta and stand offset.
        frames = [[37.54 + (25 if index % 2 else 0)] * 2 for index in range(49)]
        durations = {}
        for speed in GAIT_SPEEDS:
            with self.subTest(speed=speed):
                d=self.driver(); motor=FakeMotor(); segments=[]
                def segment(motor,target,duration,ease=False):
                    segments.append((duration,ease)); motor.servo_positions=list(target); return True
                d._segment=segment
                d._move_gait(motor,frames,[0,0],speed)
                periods=[duration for duration,ease in segments[1:-1]]
                self.assertEqual(len(periods),48)
                self.assertEqual(len(set(periods)),1)
                self.assertLessEqual(25/periods[0],428)
                self.assertTrue(segments[0][1]); self.assertTrue(segments[-1][1])
                self.assertEqual(motor.servo_positions,[0,0])
                durations[speed]=sum(duration for duration,ease in segments)
        self.assertTrue(7.8 < durations['slow'] < 8.2)
        self.assertTrue(3.8 < durations['normal'] < 4.2)
        self.assertTrue(3 < durations['brisk'] < 3.5)
        self.assertLess(durations['brisk'],durations['normal'])

    def test_gait_speed_changes_require_idle_and_action_freezes_selection(self):
        d=self.driver(); d.busy=False
        self.assertEqual(d.set_gait_speed('slow'),'slow')
        for bad in ['fast',None,True]:
            with self.assertRaises(ValueError): d.set_gait_speed(bad)
        d.initializing=True
        with self.assertRaises(RuntimeError): d.set_gait_speed('brisk')
        d.initializing=False; d.set_gait_speed('normal')
        d.legs=FakeMotor()
        d.actions={'forward': ([[0,0],[25,25]],'legs'), 'stand': ([[0,0]],'legs')}
        with patch('hardware.threading.Thread') as thread:
            d.action('forward')
        self.assertEqual(thread.call_args.kwargs['args'][-2:],('normal',False))
        with self.assertRaises(RuntimeError): d.set_gait_speed('brisk')
        self.assertEqual(d.gait_speed,'normal')
        d.read_lock=threading.Lock(); d.readings={}
        self.assertEqual(d.telemetry()['gait_speed'],'normal')

    def test_preview_reports_speed_and_blocks_changes_during_action(self):
        d=PreviewDog()
        self.assertEqual(d.telemetry()['gait_speed'],'normal')
        d.set_gait_speed('slow')
        d.action('forward')
        with self.assertRaises(RuntimeError): d.set_gait_speed('brisk')
        d.stop(); d.set_gait_speed('brisk')
        self.assertEqual(d.telemetry()['gait_speed'],'brisk')

    def test_startup_and_leg_commands_do_not_create_head_motor(self):
        # Suppress background workers so constructing the adapter touches no hardware.
        with patch('hardware.threading.Thread'), patch('head.HeadMotor') as head_factory:
            d=PiDogAdapter()
            self.assertIsNone(d.head)
            d.ready=True; d.legs=FakeMotor()
            d.actions={'stand': ([[0,0]],'legs')}
            d.action('stand')
            self.assertIsNone(d.head)
            head_factory.assert_not_called()

    def test_cancelled_first_head_center_never_writes(self):
        for cancel_during_creation in [False, True]:
            with self.subTest(cancel_during_creation=cancel_during_creation):
                d=self.driver(); motor=Mock(servo_positions=[0,0,45])
                def create(*args, **kwargs):
                    if cancel_during_creation: d.stop()
                    return motor
                if not cancel_during_creation: d.stop()
                with patch('head.HeadMotor',side_effect=create) as factory:
                    d._move_head('head_center')
                motor.servo_write_all.assert_not_called()
                self.assertIsNone(d.head)
                self.assertFalse(d.busy)
                if cancel_during_creation: motor.close.assert_called_once()
                else: factory.assert_not_called()

    def test_explicit_head_center_writes_once_then_adjustment_is_smooth_and_cancellable(self):
        d=self.driver(); motor=FakeMotor()
        motor.servo_positions=[0,0,45]
        motor.target=Mock(return_value=[5,0,45])
        with patch('head.HeadMotor',return_value=motor) as factory:
            d._move_head('head_center')
            self.assertEqual(motor.writes,[[0,0,45]])
            self.assertIs(d.head,motor)
            motor.callback=d.stop
            d.busy=True
            d._move_head('head_left')
        factory.assert_called_once_with(str(Path.home() / '.config/pidog/pidog.conf'), address=0x15)
        motor.target.assert_called_once_with('head_left')
        self.assertEqual(len(motor.writes),2)
        self.assertGreater(motor.writes[-1][0],0)
        self.assertLessEqual(motor.writes[-1][0],.4)
        self.assertEqual(motor.writes[-1][1:],[0,45])
        self.assertFalse(d.busy)
        self.assertIsNone(d.error)



if __name__ == '__main__': unittest.main()
