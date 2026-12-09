import sys
from pathlib import Path
import threading
import unittest
import json
from unittest.mock import Mock, patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from control import Controller, ControlError
from patrol import Patrol, LocalPlanner, validate_decision
from sensors import MODES
from test_control import Driver

class Husky:
    def __init__(self):
        self.changes=[]
        self.state={'connected':True,'switching':False,'mode':'face_recognition','blocks':[],'arrows':[],
                    'mode_generation':1,'sample_generation':1,'mode_label':'Face recognition','mode_error':None}
    def status(self): return dict(self.state)
    def set_mode(self, mode):
        self.changes.append(mode); self.state['switching']=True
        return self.state['mode_generation']+1
    def acknowledge(self, mode):
        self.state.update(mode=mode,mode_generation=self.state['mode_generation']+1,switching=False)
        self.state['sample_generation']=self.state['mode_generation']

class Planner:
    model='test-only'

class PatrolTests(unittest.TestCase):
    def setUp(self):
        self.now=10; self.d=Driver(); self.c=Controller(self.d,clock=lambda:self.now)
        self.d.set_gait_speed=Mock()
        self.h=Husky(); self.p=Patrol(self.c,self.h,Planner(),clock=lambda:self.now)
        self.checks={'operator_present':True,'calibrated':True}
    def start(self,walk=False,unplugged=True,task='survey',allow_missing_range=False):
        epoch=None
        if walk:
            epoch=self.c.arm('browser',self.checks); self.c.posture='stand'
        return self.p.start('browser',epoch,task,walking=walk,charger_unplugged=unplugged,
                            allow_missing_range=allow_missing_range)
    def decision(self, action='switch_mode',mode='tag_recognition'):
        return {'action':action,'mode':mode,'reason':'Check tag markers in this view.'}
    def apply(self, run, action='switch_mode',mode='tag_recognition',obs=None):
        with self.c.lock: self.p._apply(run,obs or self.p._observation(),self.decision(action,mode))
    def confirm_mode(self):
        self.p.confirmed_generation=self.h.state['sample_generation']; self.p.checked_modes={'face_recognition','tag_recognition'}
    def scene_bundle(self, age=0):
        return {'scene': {'description': 'A desk with a blue card is visible.', 'objects': ['desk', 'blue card'],
                          'people_visible': False, 'possible_obstacles': ['desk'],
                          'uncertainty': 'One image cannot establish distances or a safe route.'},
                'captured_at': self.now-age}
    def start_scene(self, bundle=None):
        return self.p.start('browser',None,'scene',scene=bundle if bundle is not None else self.scene_bundle())
    def test_charger_confirmation_required_for_walk(self):
        with self.assertRaises(ControlError): self.start(walk=True,unplugged=False)
        self.assertFalse(self.p.active); self.assertEqual(self.d.commands,[])
    def test_stationary_start_does_not_touch_servos(self):
        self.start(); self.assertEqual(self.d.commands,[]); self.assertEqual(self.d.stops,0)
        self.d.set_gait_speed.assert_not_called()
        self.assertIsNone(self.p.status()['gait_speed'])

    def test_walking_start_selects_brisk_after_readiness_checks(self):
        self.start(walk=True)
        self.d.set_gait_speed.assert_called_once_with('brisk')
        self.assertEqual(self.p.status()['gait_speed'],'brisk')

    def test_failed_walking_start_does_not_change_speed(self):
        with self.assertRaises(ControlError): self.start(walk=True,unplugged=False)
        self.d.set_gait_speed.assert_not_called()
    def test_first_decision_must_confirm_mode_for_this_session(self):
        self.start(); self.assertEqual(self.p._observation()['allowed_actions'],['switch_mode'])
    def test_ai_switch_requires_ack_and_fresh_frame(self):
        run=self.start(); self.apply(run)
        self.assertEqual(self.h.changes,['tag_recognition']); self.assertIsNone(self.p.confirmed_generation)
        self.p.tick(); self.assertIsNone(self.p.confirmed_generation)
        self.h.acknowledge('tag_recognition'); self.p.tick()
        self.assertEqual(self.p.confirmed_generation,2); self.assertEqual(self.d.commands,[])
    def test_no_forward_from_stationary_session(self):
        run=self.start(); self.confirm_mode(); obs=self.p._observation(); obs['allowed_actions'].append('forward')
        self.apply(run,'forward','face_recognition',obs)
        self.assertFalse(self.p.active); self.assertEqual(self.d.commands,[])
    def test_late_reply_after_stop_cannot_switch_or_move(self):
        run=self.start(); obs=self.p._observation(); self.p.stop(); self.apply(run,obs=obs)
        self.assertEqual(self.h.changes,[]); self.assertEqual(self.d.commands,[])
    def test_old_reply_cannot_control_new_session(self):
        old=self.start(); obs=self.p._observation(); self.p.stop(); self.start(); self.apply(old,obs=obs)
        self.assertEqual(self.h.changes,[]); self.assertTrue(self.p.active)
    def test_expired_lease_rejects_model_reply(self):
        run=self.start(); obs=self.p._observation(); self.now+=1.3; self.apply(run,obs=obs)
        self.assertFalse(self.p.active); self.assertEqual(self.h.changes,[])
    def test_wrong_owner_cannot_heartbeat(self):
        run=self.start()
        with self.assertRaises(ControlError): self.p.heartbeat('other',run)
    def test_lost_browser_stops_patrol(self):
        self.start(); self.now+=1.3; self.p.tick(); self.assertFalse(self.p.active)
    def test_new_obstacle_blocks_pending_ai_step(self):
        run=self.start(walk=True); self.confirm_mode(); obs=self.p._observation()
        self.assertIn('forward',obs['allowed_actions']); self.d.distance=40
        self.apply(run,'forward','face_recognition',obs)
        self.assertFalse(self.p.active); self.assertEqual(self.d.commands,[])
    def test_new_detection_blocks_pending_ai_step(self):
        run=self.start(walk=True); self.confirm_mode(); obs=self.p._observation()
        self.h.state['blocks']=[{'id':1}]; self.apply(run,'forward','face_recognition',obs)
        self.assertEqual(self.d.commands,[]); self.assertFalse(self.p.active)
    def test_one_forward_uses_existing_supervisor(self):
        run=self.start(walk=True); self.confirm_mode(); self.apply(run,'forward','face_recognition')
        self.assertEqual(self.d.commands,['forward']); self.assertEqual(self.p.steps,1)
        self.p.stop(); self.assertFalse(self.c.armed)
    def test_mode_must_be_switched_before_use(self):
        run=self.start(); self.confirm_mode(); self.apply(run,'report','tag_recognition')
        self.assertFalse(self.p.active); self.assertEqual(self.d.commands,[])
    def test_bad_ai_output_rejected(self):
        for d in [{}, {'action':'shell','mode':'face_recognition','reason':'x'},
                  {'action':[],'mode':'tag_recognition','reason':'x'},
                  {'action':'forward','mode':'tag_recognition','reason':'x','code':'bad'}]:
            with self.assertRaises(ValueError): validate_decision(d)
    def test_mode_switch_timeout_stops(self):
        run=self.start(); self.apply(run)
        self.now+=4.1; self.p.last_heartbeat=self.now; self.p.tick(); self.assertFalse(self.p.active)
    def test_no_motion_while_model_is_delayed_and_stop_invalidates_result(self):
        entered, release=threading.Event(),threading.Event()
        class Delayed:
            model='test-only'
            def decide(inner,obs): entered.set(); release.wait(2); return self.decision()
        self.p.planner=Delayed(); self.start(); self.p.tick(); self.assertTrue(entered.wait(1))
        self.p.stop(); release.set()
        for t in threading.enumerate():
            if t is not threading.current_thread() and t.name.endswith('(_decide)'): t.join(2)
        self.assertEqual(self.h.changes,[]); self.assertEqual(self.d.commands,[])
    def test_steps_limit_disarms(self):
        self.start(walk=True); self.p.steps=self.p.MAX_STEPS; self.p.tick()
        self.assertFalse(self.p.active); self.assertFalse(self.c.armed)
    def test_decision_limit_disarms(self):
        self.start(walk=True); self.p.decisions=self.p.MAX_DECISIONS; self.p.tick()
        self.assertEqual(self.p.MAX_DECISIONS,48)
        self.assertFalse(self.p.active); self.assertFalse(self.c.armed)
    def test_sensor_loss_stops_stationary_watch(self):
        self.start(); self.h.state['connected']=False; self.p.tick(); self.assertFalse(self.p.active)
    def test_completed_modes_cannot_loop(self):
        self.start(); self.confirm_mode(); obs=self.p._observation()
        self.assertNotIn('switch_mode',obs['allowed_actions'])
        self.assertIn('finish',obs['allowed_actions'])
    def test_report_then_only_finish_when_stationary(self):
        run=self.start(); self.confirm_mode(); self.apply(run,'report','face_recognition')
        self.assertEqual(self.p._observation()['allowed_actions'],['finish'])
    def test_detection_in_previous_mode_blocks_forward(self):
        self.start(walk=True); self.confirm_mode(); self.p.detected_at_position=True
        self.assertNotIn('forward',self.p._observation()['allowed_actions'])
    def test_model_cannot_switch_outside_mission(self):
        run=self.start(); self.apply(run,mode='color_recognition')
        self.assertFalse(self.p.active); self.assertEqual(self.h.changes,[])
    def test_walking_resets_mode_checks_for_new_view(self):
        run=self.start(walk=True); self.confirm_mode(); self.apply(run,'forward','face_recognition')
        self.assertTrue(self.p.checked_modes)
        for _ in range(3):
            self.d.finished=True; self.c.tick(); self.p.tick()
        self.assertEqual(self.p.checked_modes,set()); self.assertIsNone(self.p.confirmed_generation)

    def begin_batch(self, security=False):
        run=self.start(walk=True,task='security' if security else 'survey')
        self.confirm_mode()
        if security: self.p.checked_modes={'object_recognition','face_recognition'}
        self.apply(run,'forward','face_recognition')
        return run

    def finish_cycle(self):
        self.d.finished=True; self.c.tick(); self.p.tick()

    def test_one_ai_forward_choice_runs_three_nonoverlapping_cycles(self):
        self.begin_batch()
        self.assertEqual(self.p.status()['cycles_per_move'],3)
        self.assertEqual(self.p.status()['batch_remaining'],2)
        for expected in (2,3):
            for _ in range(3): self.p.tick()
            self.assertEqual(len(self.d.commands),expected-1)
            self.finish_cycle()
            self.assertEqual(len(self.d.commands),expected)
        self.finish_cycle()
        self.assertEqual(self.d.commands,['forward']*3)
        self.assertEqual(self.p.steps,3); self.assertEqual(self.p.decisions,1)
        self.assertEqual(self.h.changes,[]); self.assertEqual(self.p.batch_remaining,0)
        self.assertEqual(self.p.phase,'observing')

    def test_batch_stops_for_new_close_or_insufficient_clearance(self):
        for distance in (20,40):
            with self.subTest(distance=distance):
                self.setUp(); self.begin_batch(); self.d.distance=distance
                self.finish_cycle()
                self.assertEqual(self.d.commands,['forward']); self.assertFalse(self.p.active)
                self.assertEqual(self.p.batch_remaining,0); self.assertFalse(self.c.armed)

    def test_batch_person_detection_stops_during_movement(self):
        self.begin_batch(security=True); self.h.state['blocks']=[{'id':9}]
        self.p.tick()
        self.assertFalse(self.p.active); self.assertFalse(self.c.armed)
        self.assertEqual(self.d.commands,['forward']); self.assertEqual(self.p.batch_remaining,0)
        self.assertIn('Person detection',self.p.reason)

    def test_batch_stop_and_changed_ownership_cannot_resume(self):
        for trigger in ('stop','owner','fault'):
            with self.subTest(trigger=trigger):
                self.setUp(); self.begin_batch()
                if trigger=='stop': self.p.stop()
                elif trigger=='owner': self.c.owner='other-browser'
                else: self.d.error='mock motor fault'
                self.finish_cycle()
                self.assertFalse(self.p.active); self.assertEqual(self.p.batch_remaining,0)
                self.assertEqual(self.d.commands,['forward'])

    def test_batch_requires_current_sensor_generation_between_cycles(self):
        for field, value in [('sample_generation',0),('switching',True),('connected',False)]:
            with self.subTest(field=field):
                self.setUp(); self.begin_batch(); self.h.state[field]=value
                self.finish_cycle()
                self.assertFalse(self.p.active); self.assertEqual(self.d.commands,['forward'])
                self.assertEqual(self.p.batch_remaining,0)

    def test_batch_rechecks_full_action_time_before_each_cycle(self):
        self.begin_batch()
        self.now=self.p.started+self.p.DURATION-self.c.ACTION_TIMEOUT
        self.p.last_heartbeat=self.c.last_heartbeat=self.d.sample_at=self.now
        self.c.action_started=self.now
        self.finish_cycle()
        self.assertFalse(self.p.active); self.assertEqual(self.d.commands,['forward'])
        self.assertEqual(self.p.steps,1); self.assertEqual(self.p.batch_remaining,0)
        self.assertIn('no time for another cycle',self.p.reason)

    def test_no_new_planner_request_when_no_complete_cycle_fits(self):
        self.start(walk=True)
        self.now=self.p.started+self.p.DURATION-self.c.ACTION_TIMEOUT
        self.p.last_heartbeat=self.c.last_heartbeat=self.d.sample_at=self.now
        self.p.planner.decide=Mock()
        self.p.tick()
        self.p.planner.decide.assert_not_called()
        self.assertFalse(self.p.active)
        self.assertIn('no time for another cycle',self.p.reason)

    def test_batch_never_exceeds_remaining_step_budget(self):
        run=self.start(walk=True); self.confirm_mode(); self.p.steps=self.p.MAX_STEPS-2
        self.apply(run,'forward','face_recognition')
        self.finish_cycle(); self.finish_cycle()
        self.assertEqual(self.d.commands,['forward']*2)
        self.assertEqual(self.p.steps,self.p.MAX_STEPS); self.assertFalse(self.p.active)
        self.assertEqual(self.p.batch_remaining,0)

    def test_no_new_step_near_patrol_deadline(self):
        run=self.start(walk=True); self.confirm_mode(); obs=self.p._observation()
        self.now += self.p.DURATION-.1
        self.p.last_heartbeat=self.c.last_heartbeat=self.d.sample_at=self.now
        self.assertNotIn('forward',self.p._observation()['allowed_actions'])
        self.apply(run,'forward','face_recognition',obs)
        self.assertEqual(self.d.commands,[]); self.assertFalse(self.p.active)
        self.assertIn('no time for another cycle',self.p.reason)

    def test_scene_requires_valid_scene_and_capture_time(self):
        invalid = [None, {}, {'scene': {}, 'captured_at': self.now},
                   {'scene': self.scene_bundle()['scene']}]
        invalid += [dict(self.scene_bundle(),captured_at=value)
                    for value in (None, True, '10', float('nan'), float('inf'), -float('inf'), self.now+.01)]
        invalid.append(self.scene_bundle(age=300.01))
        for bundle in invalid:
            with self.subTest(bundle=bundle):
                with self.assertRaises(ControlError): self.p.start('browser',None,'scene',scene=bundle)
                self.assertFalse(self.p.active)
        self.assertEqual(self.d.commands,[]); self.assertEqual(self.d.stops,0)

    def test_scene_rejects_walking_without_touching_motors(self):
        with self.assertRaises(ControlError):
            self.p.start('browser',None,'scene',walking=True,charger_unplugged=True,scene=self.scene_bundle())
        self.assertFalse(self.p.active); self.assertEqual(self.d.commands,[]); self.assertEqual(self.d.stops,0)

    def test_scene_first_choice_offers_all_seven_sensor_modes(self):
        bundle=self.scene_bundle(age=300); self.start_scene(bundle)
        obs=self.p._observation()
        self.assertEqual(obs['task'],'scene'); self.assertFalse(obs['walking'])
        self.assertEqual(obs['allowed_actions'],['switch_mode'])
        self.assertEqual(set(obs['allowed_modes']),set(MODES)); self.assertEqual(len(obs['allowed_modes']),7)
        self.assertEqual(obs['next_goal'],'inspect_remaining_modes')
        self.assertEqual(obs['camera_scene'],bundle['scene']); self.assertEqual(obs['image_age_seconds'],300)
        self.assertEqual(self.d.commands,[]); self.assertEqual(self.d.stops,0)

    def test_scene_keeps_its_own_validated_snapshot(self):
        bundle=self.scene_bundle(); self.start_scene(bundle)
        bundle['scene']['description']='Changed after start'; bundle['scene']['objects'].append('extra object')
        bundle['captured_at']=float('nan')
        scene=self.p._observation()['camera_scene']
        self.assertEqual(scene['description'],'A desk with a blue card is visible.')
        self.assertEqual(scene['objects'],['desk','blue card'])

    def test_scene_checks_one_confirmed_mode_then_reports_and_finishes(self):
        run=self.start_scene(); self.apply(run,'switch_mode','color_recognition')
        self.assertEqual(self.h.changes,['color_recognition']); self.assertEqual(self.p.checked_modes,set())
        self.p.tick(); self.assertEqual(self.p.checked_modes,set())
        self.h.acknowledge('color_recognition'); self.p.tick()
        obs=self.p._observation()
        self.assertEqual(obs['completed_modes'],['color_recognition'])
        self.assertEqual(obs['allowed_modes'],['color_recognition'])
        self.assertEqual(obs['allowed_actions'],['report','finish'])
        self.assertEqual(obs['next_goal'],'finish_observation')
        self.apply(run,'report','color_recognition')
        self.assertEqual(self.p._observation()['allowed_actions'],['finish'])
        self.apply(run,'finish','color_recognition')
        self.assertFalse(self.p.active); self.assertEqual(self.d.commands,[]); self.assertEqual(self.d.stops,0)

    def test_scene_cannot_repeat_mode_selection_after_one_check(self):
        run=self.start_scene(); original=self.p._observation()
        self.apply(run,'switch_mode','color_recognition',original)
        self.h.acknowledge('color_recognition'); self.p.tick()
        self.apply(run,'switch_mode','tag_recognition',original)
        self.assertFalse(self.p.active); self.assertEqual(self.h.changes,['color_recognition'])

    def test_scene_completed_check_requires_current_valid_mode(self):
        self.start_scene(); self.p.checked_modes={'face_recognition'}; self.p.confirmed_generation=1
        self.h.state['sample_generation']=2
        with self.assertRaises(ControlError): self.p._observation()
        self.h.state.update(sample_generation=1,mode='invalid_mode')
        with self.assertRaises(ControlError): self.p._observation()

    def test_scene_expiry_stops_while_ai_is_pending(self):
        self.start_scene(self.scene_bundle(age=299.9)); self.p.worker_busy=True
        self.now+=.2; self.p.last_heartbeat=self.now; self.p.tick()
        self.assertFalse(self.p.active); self.assertIn('expired',self.p.reason)
        self.assertEqual(self.h.changes,[]); self.assertEqual(self.d.commands,[])

    def test_scene_expiry_stops_while_sensor_confirmation_is_pending(self):
        run=self.start_scene(self.scene_bundle(age=299.9)); self.apply(run)
        self.now+=.2; self.p.last_heartbeat=self.now; self.h.acknowledge('tag_recognition'); self.p.tick()
        self.assertFalse(self.p.active); self.assertEqual(self.p.checked_modes,set())
        self.assertEqual(self.d.commands,[])

    def test_scene_late_reply_cannot_apply_after_image_expiry(self):
        run=self.start_scene(self.scene_bundle(age=299.9)); obs=self.p._observation()
        self.now+=.2; self.p.last_heartbeat=self.now
        self.apply(run,'switch_mode','tag_recognition',obs)
        self.assertFalse(self.p.active); self.assertIn('expired',self.p.reason)
        self.assertEqual(self.h.changes,[]); self.assertEqual(self.d.commands,[])

    def test_camera_scene_is_not_added_to_other_missions(self):
        self.p.start('browser',None,'survey',scene=self.scene_bundle())
        obs=self.p._observation()
        self.assertNotIn('camera_scene',obs); self.assertNotIn('image_age_seconds',obs)

    def test_missing_range_requires_explicit_boolean_walking_and_charger_confirmation(self):
        for flag in (1, 'true', None):
            with self.subTest(flag=flag), self.assertRaises(ControlError):
                self.p.start('browser',None,'security',allow_missing_range=flag)
        with self.assertRaises(ControlError):
            self.p.start('browser',None,'security',allow_missing_range=True)
        with self.assertRaises(ControlError):
            self.start(walk=True,unplugged=False,allow_missing_range=True)
        self.assertFalse(self.p.active)

    def test_missing_and_stale_range_are_strict_by_default_but_allow_confirmed_profile(self):
        for value, sampled_at in [(None,-999),(100,8)]:
            with self.subTest(value=value):
                self.setUp(); self.d.distance=value; self.d.sample_at=sampled_at
                with self.assertRaises(ControlError): self.start(walk=True)
                run=self.start(walk=True,allow_missing_range=True)
                self.assertIs(self.p.status()['allow_missing_range'],True)
                self.confirm_mode(); self.assertIn('forward',self.p._observation()['allowed_actions'])
                self.apply(run,'forward','face_recognition')
                self.assertEqual(self.d.commands,['forward'])
                self.p.stop()

    def test_missing_range_profile_never_ignores_close_distance_or_terminal_fault(self):
        for value, sampled_at in [(20,10),(20,8)]:
            with self.subTest(value=value,sampled_at=sampled_at):
                self.d.distance=value; self.d.sample_at=sampled_at
                with self.assertRaises(ControlError): self.start(walk=True,allow_missing_range=True)
        self.d.telemetry=Mock(return_value={'distance_cm':None,'distance_at':-999,
                                           'range_fault':True})
        with self.assertRaises(ControlError): self.start(walk=True,allow_missing_range=True)
        self.assertEqual(self.d.commands,[])

    def test_stale_forty_cm_is_missing_for_opt_in_but_fresh_forty_is_insufficient(self):
        for sampled_at, permits_forward in [(8,True),(10,False)]:
            with self.subTest(sampled_at=sampled_at):
                self.setUp(); self.d.distance=40; self.d.sample_at=sampled_at
                self.start(walk=True,allow_missing_range=True); self.confirm_mode()
                self.assertEqual('forward' in self.p._observation()['allowed_actions'],permits_forward)
        self.setUp(); self.d.distance=20; self.d.sample_at=8
        with self.assertRaises(ControlError): self.start(walk=True,allow_missing_range=True)

    def test_missing_range_profile_resets_on_a_new_normal_session(self):
        self.start(walk=True,allow_missing_range=True); self.p.stop()
        self.start()
        self.assertIs(self.p.status()['allow_missing_range'],False)

    def test_security_requires_object_then_face_confirmation_before_forward(self):
        run=self.start(walk=True,task='security')
        self.assertEqual(self.p._observation()['allowed_modes'],['object_recognition'])
        self.apply(run,'switch_mode','object_recognition')
        self.h.acknowledge('object_recognition'); self.p.tick()
        obs=self.p._observation()
        self.assertEqual(obs['allowed_modes'],['face_recognition'])
        self.assertNotIn('forward',obs['allowed_actions'])
        self.apply(run,'switch_mode','face_recognition')
        self.h.acknowledge('face_recognition'); self.p.tick()
        self.assertEqual(self.p.checked_modes,{'object_recognition','face_recognition'})
        self.assertIn('forward',self.p._observation()['allowed_actions'])
        self.apply(run,'forward','face_recognition')
        self.assertEqual(self.d.commands,['forward'])
        self.assertEqual(self.p._person_detected(self.h.status()),False)

    def test_security_person_detection_stops_before_ai_returns_or_motion_finishes(self):
        for mode, block in [('object_recognition',{'id':1}),('face_recognition',{'id':7})]:
            for phase in ('thinking','moving','switching'):
                with self.subTest(mode=mode,phase=phase):
                    self.setUp(); self.start(walk=True,task='security')
                    self.p.phase=phase; self.p.worker_busy=True
                    if phase=='moving': self.c.action='forward'; self.d.finished=False
                    if phase=='switching': self.p.pending_generation=2
                    self.h.state.update(mode=mode,blocks=[block])
                    before=self.d.stops; self.p.tick()
                    self.assertFalse(self.p.active); self.assertFalse(self.c.armed)
                    self.assertGreater(self.d.stops,before)
                    self.assertIn('Person detection',self.p.reason)
                    self.assertEqual(self.h.changes,[])

    def test_security_late_ai_reply_cannot_dispatch_after_person_appears(self):
        run=self.start(walk=True,task='security'); original=self.p._observation()
        self.h.state.update(mode='object_recognition',blocks=[{'id':1}])
        self.apply(run,'switch_mode','object_recognition',original)
        self.assertFalse(self.p.active); self.assertEqual(self.h.changes,[])
        self.assertEqual(self.d.commands,[]); self.assertFalse(self.c.armed)

    def test_security_monitor_requires_current_sensor_sample_and_not_unknown_object(self):
        self.start(task='security'); self.p.worker_busy=True
        self.h.state.update(mode='object_recognition',blocks=[{'id':2}])
        self.p.tick(); self.assertTrue(self.p.active)
        self.h.state.update(blocks=[{'id':1}],sample_generation=0)
        self.p.tick(); self.assertTrue(self.p.active)
        self.h.state.update(sample_generation=1)
        self.p.tick(); self.assertFalse(self.p.active)

    def test_missing_range_profile_keeps_lease_duration_and_close_stop_checks(self):
        for trigger in ('lease','duration','close'):
            with self.subTest(trigger=trigger):
                self.setUp(); self.d.distance=None; self.d.sample_at=-999
                self.start(walk=True,allow_missing_range=True); self.p.worker_busy=True
                if trigger=='lease': self.now+=1.3
                elif trigger=='duration':
                    self.now+=self.p.DURATION+.1
                    self.p.last_heartbeat=self.c.last_heartbeat=self.now
                else: self.d.distance=10
                self.p.tick(); self.assertFalse(self.p.active); self.assertFalse(self.c.armed)

    def test_planner_sends_compact_real_observations_with_constrained_choices(self):
        self.start_scene(); observation=self.p._observation()
        observation['recent_actions']=[{'reason':'old context'}]*12
        result=self.decision('switch_mode','object_recognition')
        response=Mock()
        response.read.return_value=json.dumps({'done':True,'done_reason':'stop',
                                              'message':{'content':json.dumps(result)}}).encode()
        context=Mock(); context.__enter__=Mock(return_value=response); context.__exit__=Mock(return_value=False)
        with patch('patrol.urllib.request.urlopen',return_value=context) as request:
            self.assertEqual(LocalPlanner().decide(observation),result)
        body=json.loads(request.call_args.args[0].data)
        prompt=json.loads(body['messages'][1]['content'])
        self.assertEqual(prompt['allowed_actions'],observation['allowed_actions'])
        self.assertEqual(prompt['allowed_modes'],observation['allowed_modes'])
        self.assertEqual(prompt['next_goal'],observation['next_goal'])
        self.assertNotIn('recent_actions',prompt); self.assertNotIn('mission',prompt)
        self.assertLessEqual(len(prompt['camera_scene']['description']),160)
        self.assertEqual(body['format']['properties']['action']['enum'],observation['allowed_actions'])
        self.assertEqual(body['options']['num_predict'],64)
        self.assertEqual(request.call_args.kwargs['timeout'],55)

if __name__=='__main__': unittest.main()
