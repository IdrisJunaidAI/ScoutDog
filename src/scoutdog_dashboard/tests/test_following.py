import sys
from pathlib import Path
import unittest
from unittest.mock import Mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from control import Controller, ControlError
from following import Follower
from test_control import Driver


class FollowDriver(Driver):
    def __init__(self):
        super().__init__()
        self.head = [0,0,45]
        self.range_fault = False
        self.set_gait_speed = Mock()
    def telemetry(self):
        return dict(super().telemetry(), head_position=self.head, range_fault=self.range_fault)


class Husky:
    def __init__(self):
        self.state = dict(connected=True, switching=False, mode='object_recognition',
                          mode_generation=1, sample_generation=1, age_seconds=0,
                          mode_error=None, blocks=[])
        self.changes=[]
    def status(self): return dict(self.state)
    def set_mode(self, mode):
        self.changes.append(mode); self.state['switching']=True
        return 2
    def acknowledge(self):
        self.state.update(mode_generation=2,sample_generation=2,switching=False)


class FollowingTests(unittest.TestCase):
    def setUp(self):
        self.now=10
        self.d=FollowDriver(); self.c=Controller(self.d,clock=lambda:self.now)
        self.h=Husky(); self.f=Follower(self.c,self.h,clock=lambda:self.now)
        self.epoch=self.c.arm('browser',{'operator_present':True,'calibrated':True})
        self.c.posture='stand'
    def start(self):
        run=self.f.start('browser',self.epoch); self.h.acknowledge(); return run
    def person(self,x=160,width=70,height=100):
        self.h.state['blocks']=[dict(id=1,x=x,y=120,width=width,height=height)]
    def advance(self,amount):
        self.now+=amount
        self.c.last_heartbeat=self.f.last_heartbeat=self.d.sample_at=self.now
    def acquire(self,x=160):
        self.start(); self.person(x); self.f.tick(); self.advance(.51); self.f.tick()
    def finish(self):
        self.d.finished=True; self.c.tick(); self.f.tick()

    def test_start_requires_owner_ready_idle_stand_and_centered_head(self):
        for mutate in (lambda:setattr(self.c,'posture','sit'),
                       lambda:setattr(self.d,'ready',False),
                       lambda:setattr(self.d,'head',None),
                       lambda:setattr(self.d,'head',[5,0,45]),
                       lambda:setattr(self.c,'owner','other')):
            self.setUp(); mutate()
            with self.assertRaises(ControlError): self.f.start('browser',self.epoch)
            self.assertEqual(self.d.commands,[]); self.assertEqual(self.h.changes,[])

    def test_start_selects_brisk_and_waits_for_ack_and_current_frame(self):
        self.f.start('browser',self.epoch); self.person(); self.f.tick()
        self.assertEqual(self.h.changes,['object_recognition'])
        self.d.set_gait_speed.assert_called_once_with('brisk')
        self.assertEqual(self.d.commands,[])
        self.h.acknowledge(); self.h.state['sample_generation']=1; self.f.tick()
        self.assertFalse(self.f.mode_confirmed)
        self.h.state['sample_generation']=2; self.f.tick()
        self.assertTrue(self.f.mode_confirmed); self.assertEqual(self.d.commands,[])

    def test_direction_thresholds_and_initial_grace(self):
        for x,expected in ((114,'turn_left'),(115,'forward'),(205,'forward'),(206,'turn_right')):
            with self.subTest(x=x):
                self.setUp(); self.start(); self.person(x); self.f.tick()
                self.advance(.49); self.f.tick(); self.assertEqual(self.d.commands,[])
                self.advance(.02); self.f.tick(); self.assertEqual(self.d.commands,[expected])
                self.assertTrue(self.c.range_override)

    def test_active_cycle_is_not_overlapped_or_queued_on_direction_change(self):
        self.acquire(); self.person(50)
        for _ in range(5): self.f.tick()
        self.assertEqual(self.d.commands,['forward'])
        self.finish(); self.assertEqual(self.d.commands,['forward','turn_left'])

    def test_near_cancels_active_walk_then_stands_once_and_resumes_with_hysteresis(self):
        self.acquire(); self.person(height=185); self.f.tick()
        self.assertTrue(self.c.armed); self.assertIsNone(self.c.action)
        self.assertEqual(self.c.posture,'unknown'); self.assertTrue(self.f.near)
        self.f.tick(); self.assertEqual(self.d.commands,['forward','stand'])
        self.f.tick(); self.assertEqual(self.d.commands,['forward','stand'])
        self.finish(); self.person(height=170); self.f.tick(); self.assertTrue(self.f.near)
        self.person(height=150); self.d.distance=75; self.f.tick(); self.assertTrue(self.f.near)
        self.d.distance=81; self.f.tick(); self.advance(.51); self.f.tick()
        self.assertFalse(self.f.near); self.assertEqual(self.d.commands[-1],'forward')

    def test_multiple_people_pause_without_selecting_an_individual(self):
        self.acquire(); self.person(); self.h.state['blocks']*=2; self.f.tick()
        self.assertTrue(self.f.active); self.assertEqual(self.f.phase,'paused')
        self.assertIsNone(self.f.target); self.assertIsNone(self.c.action)
        self.assertTrue(self.c.armed)

    def test_paused_worker_must_finish_cancelling_before_stand_dispatch(self):
        self.acquire()
        self.d.stop=Mock(side_effect=lambda:setattr(self.d,'finished',False))
        self.person(height=190); self.f.tick(); self.f.tick()
        self.assertEqual(self.d.commands,['forward'])
        self.d.finished=True; self.f.tick()
        self.assertEqual(self.d.commands,['forward','stand'])

    def test_search_near_distance_latches_without_target_and_does_not_walk(self):
        self.acquire(); self.h.state['blocks']=[]; self.d.distance=50; self.f.tick()
        self.assertTrue(self.f.near); self.assertEqual(self.f.phase,'near')
        self.assertIsNone(self.c.action)
        self.d.distance=None; self.f.tick(); self.finish()
        self.assertEqual(self.d.commands,['forward','stand'])
        self.assertTrue(self.f.active); self.assertTrue(self.f.near)

    def test_valid_target_loss_turns_once_then_searches_continuously_and_reacquires(self):
        self.acquire(220)
        self.h.state['blocks']=[]
        self.finish()
        for _ in range(3): self.finish()
        self.assertEqual(self.d.commands,['turn_right','turn_right','forward','forward','forward'])
        self.assertEqual(self.f.phase,'searching')
        before_stops=self.d.stops
        self.person(160); self.f.tick()
        self.assertEqual(self.f.phase,'tracking'); self.assertEqual(self.c.action,'forward')
        self.assertEqual(self.d.stops,before_stops)
        self.assertEqual(len(self.d.commands),5)
        self.finish()
        self.assertEqual(self.d.commands[-1],'forward'); self.assertEqual(self.f.phase,'tracking')
        self.assertFalse(self.f.search_turn_done)

    def test_reappearing_target_updates_direction_without_cancelling_or_overlapping(self):
        self.acquire(); self.h.state['blocks']=[]; self.f.tick()
        self.assertEqual(self.f.phase,'searching')
        before_stops=self.d.stops
        self.person(80); self.f.tick()
        self.assertEqual(self.f.phase,'tracking'); self.assertIn('turn left',self.f.reason)
        self.assertEqual(self.c.action,'forward'); self.assertEqual(self.c.posture,'stand')
        self.assertEqual(self.d.stops,before_stops); self.assertEqual(self.d.commands,['forward'])
        self.finish()
        self.assertEqual(self.d.commands,['forward','turn_left'])
        self.assertNotIn('stand',self.d.commands)

    def test_initial_absence_waits_stationary_without_session_timeout(self):
        self.start(); self.f.tick(); self.advance(150); self.f.tick()
        self.assertTrue(self.f.active); self.assertTrue(self.c.armed)
        self.assertEqual(self.d.commands,[])
        self.assertIsNone(self.f.status()['remaining_seconds'])

    def test_stale_disconnected_or_changed_sensor_stops_instead_of_searching(self):
        for field,value in (('age_seconds',.71),('connected',False),('mode_generation',3),
                            ('sample_generation',1),('mode','face_recognition')):
            with self.subTest(field=field):
                self.setUp(); self.acquire(); self.h.state[field]=value; self.f.tick()
                self.assertFalse(self.f.active); self.assertFalse(self.c.armed)
                self.assertEqual(self.d.commands,['forward'])

    def test_unknown_head_yaw_during_following_stops(self):
        self.acquire(); self.d.head=[5,0,45]; self.f.tick()
        self.assertFalse(self.f.active); self.assertFalse(self.c.armed)
        self.assertEqual(self.d.commands,['forward'])

    def test_mode_acknowledgement_timeout_does_not_move(self):
        self.f.start('browser',self.epoch); self.advance(4.01); self.f.tick()
        self.assertFalse(self.f.active); self.assertFalse(self.c.armed)
        self.assertEqual(self.d.commands,[])

    def test_close_stale_range_or_fault_blocks_even_with_missing_echo_profile(self):
        for field,value in (('distance',20),('range_fault',True),('error','mock motor fault')):
            with self.subTest(field=field):
                self.setUp(); self.acquire(); setattr(self.d,field,value)
                self.d.sample_at=-999; self.f.tick()
                self.assertFalse(self.f.active); self.assertFalse(self.c.armed)
                self.assertEqual(self.d.commands,['forward'])

    def test_missing_echo_allows_tracking_but_near_box_still_pauses(self):
        self.d.distance=None; self.d.sample_at=-999; self.acquire()
        self.assertEqual(self.d.commands,['forward'])
        self.person(width=180); self.f.tick()
        self.assertTrue(self.f.near); self.assertIsNone(self.c.action)

    def test_browser_lease_stop_and_heartbeat_ownership(self):
        run=self.start()
        with self.assertRaises(ControlError): self.f.heartbeat('other',run)
        self.now+=1.21; self.f.tick()
        self.assertFalse(self.f.active); self.assertFalse(self.c.armed)
        with self.assertRaises(ControlError): self.f.heartbeat('browser',run)
        self.f.tick(); self.assertEqual(self.d.commands,[])

    def test_continuous_tracking_has_no_session_or_step_cap_but_action_timeout_stops(self):
        self.acquire(); self.d.finished=True; self.c.tick()
        self.advance(150); self.f.steps=100; self.f.tick()
        self.assertTrue(self.f.active); self.assertEqual(self.f.steps,101)
        self.advance(self.c.ACTION_TIMEOUT+.01); self.f.tick()
        self.assertFalse(self.f.active); self.assertFalse(self.c.armed)
        self.assertEqual(self.d.commands,['forward','forward'])

    def test_operator_stop_invalidates_run_and_no_later_tick_moves(self):
        self.acquire(); old=self.f.generation; self.f.stop(); self.f.tick()
        self.assertFalse(self.f.active); self.assertNotEqual(self.f.generation,old)
        self.assertEqual(self.d.commands,['forward']); self.assertIsNone(self.f.status()['target'])


if __name__=='__main__': unittest.main()
