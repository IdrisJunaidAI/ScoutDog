"""Supervised person-category following using current HUSKYLENS observations.

This follows one ID 1 detection, not an identified individual. Image box size is
only a near-target heuristic; no map, identity recognition, or LLM is involved.
All motor operations remain serialized through Controller.
"""
import math
import time
from collections import deque
from control import ControlError


class Follower:
    LEASE_SECONDS = 1.2
    LOST_SECONDS = .7
    ACQUIRE_SECONDS = .5
    MODE_TIMEOUT = 4

    def __init__(self, controller, husky, clock=time.monotonic):
        self.control, self.husky, self.clock = controller, husky, clock
        self.lock = controller.lock
        self.active = False
        self.generation = 0
        self.owner = self.epoch = None
        self.started = self.last_heartbeat = 0
        self.expected_generation = None
        self.mode_confirmed = False
        self.last_seen = self.acquired_since = None
        self.near = False
        self.acquired = False
        self.search_turn_done = False
        self.last_target_x = 160
        self.steps = 0
        self.target = None
        self.phase = 'idle'
        self.reason = 'Center the head, Stand, then start supervised person following.'
        self.error = None
        self.events = deque(maxlen=30)
        self.event_id = 0

    def log(self, message):
        self.event_id += 1
        self.events.appendleft({'id': self.event_id, 'time': time.strftime('%H:%M:%S'), 'message': message})

    def _state(self, phase, reason):
        if self.phase != phase or self.reason != reason:
            self.log(reason)
        self.phase, self.reason = phase, reason

    def status(self):
        with self.lock:
            return {'active': self.active, 'run_id': self.generation, 'phase': self.phase,
                    'reason': self.reason, 'steps': self.steps,
                    'target': dict(self.target) if self.target else None,
                    'error': self.error, 'events': list(self.events), 'gait_speed': 'brisk',
                    'continuous': True,
                    'remaining_seconds': None}

    @staticmethod
    def _centered(sample):
        position = sample.get('head_position')
        return (isinstance(position, (list, tuple)) and len(position) == 3 and
                type(position[0]) in (int, float) and math.isfinite(position[0]) and position[0] == 0)

    def start(self, owner, epoch):
        with self.lock:
            if self.active:
                raise ControlError('Person following is already active.')
            self.control.authorize(owner, epoch)
            driver = self.control.driver
            if not driver.ready or driver.initializing or driver.error:
                raise ControlError(driver.error or 'Initialize the dog before following.')
            if self.control.action or not driver.done() or self.control.hold_forward:
                raise ControlError('Wait until the dog is stationary before following.')
            if self.control.posture != 'stand':
                raise ControlError('Complete Stand before following.')
            if not self._centered(driver.telemetry()):
                raise ControlError('Center the head before following so image direction matches the body.')
            self.control.clear_path(allow_missing_range=True)
            h = self.husky.status()
            if not h.get('connected') or h.get('switching'):
                raise ControlError('A connected, idle HUSKYLENS is required.')
            driver.set_gait_speed('brisk')
            expected = self.husky.set_mode('object_recognition')
            self.generation += 1
            self.owner, self.epoch = owner, epoch
            self.active = True
            self.started = self.last_heartbeat = self.clock()
            self.expected_generation = expected
            self.mode_confirmed = False
            self.last_seen = self.acquired_since = None
            self.near = False
            self.acquired = False
            self.search_turn_done = False
            self.last_target_x = 160
            self.target = None
            self.error = None
            self.steps = 0
            self.events.clear()
            self._state('switching', 'Waiting for Object recognition acknowledgement and a fresh frame.')
            return self.generation

    def heartbeat(self, owner, run_id):
        with self.lock:
            if not self.active or owner != self.owner or run_id != self.generation:
                raise ControlError('This browser does not own the following session.')
            if self.clock()-self.last_heartbeat > self.LEASE_SECONDS:
                self.stop('Following connection expired.')
                raise ControlError(self.reason)
            self.control.heartbeat(self.owner, self.epoch)
            self.last_heartbeat = self.clock()

    def stop(self, reason='Person following stopped by the operator.'):
        with self.lock:
            was_active = self.active
            self.active = False
            self.generation += 1
            self.acquired_since = None
            self.target = None
            self._state('stopped', reason)
            if was_active:
                self.control.stop(reason)

    def _pause(self, phase, reason):
        # Pause cancels walking but retains ownership. Restore Stand once the
        # cancelled worker is idle; never repeatedly cancel that recovery pose.
        self._state(phase, reason)
        if self.control.action in self.control.WALK:
            self.control.pause(self.owner, self.epoch, reason)
            return
        if (self.control.action is None and self.control.driver.done() and
                self.control.posture != 'stand'):
            self.control.command(self.owner, self.epoch, 'stand')

    @staticmethod
    def _number(value):
        return type(value) in (int, float) and math.isfinite(value)

    def _distance(self, sample, now):
        value, stamp = sample.get('distance_cm'), sample.get('distance_at')
        if (self._number(value) and 0 < value <= 500 and self._number(stamp) and
                0 <= now-stamp <= self.control.RANGE_MAX_AGE):
            return value
        return None

    def tick(self):
        with self.lock:
            if not self.active:
                return
            try:
                self._tick()
            except Exception as exc:
                self.error = str(exc)[:180]
                self.stop('Person following stopped: ' + self.error)

    def _tick(self):
        now = self.clock()
        if now-self.last_heartbeat > self.LEASE_SECONDS:
            return self.stop('Browser connection lost. Person following stopped.')
        self.control.authorize(self.owner, self.epoch)
        driver = self.control.driver
        if not driver.ready or driver.initializing or driver.error:
            raise ControlError(driver.error or 'Robot is not ready.')
        sample = driver.telemetry()
        if not self._centered(sample):
            raise ControlError('Head yaw changed or is unknown. Center the head before following.')
        self.control.clear_path(allow_missing_range=True)
        if self.control.action and now-self.control.action_started > self.control.ACTION_TIMEOUT:
            raise ControlError('Following action timed out.')
        h = self.husky.status()
        if h.get('mode_error'):
            raise ControlError(str(h['mode_error']))
        age = h.get('age_seconds')
        current = (h.get('connected') and not h.get('switching') and
                   h.get('mode') == 'object_recognition' and
                   h.get('mode_generation') == self.expected_generation and
                   h.get('sample_generation') == self.expected_generation)
        fresh = current and self._number(age) and 0 <= age <= self.LOST_SECONDS
        if not self.mode_confirmed:
            if not fresh:
                if now-self.started > self.MODE_TIMEOUT:
                    raise ControlError('Object recognition acknowledgement or fresh frame timed out.')
                return
            self.mode_confirmed = True
            self.log('Object recognition confirmed. ID 1 is a person category, not identity.')
        elif not fresh:
            raise ControlError('HUSKYLENS disconnected, stale, or changed mode. Following stopped.')
        elif (h.get('switching') or h.get('mode_generation') != self.expected_generation or
              h.get('mode') != 'object_recognition'):
            raise ControlError('HUSKYLENS mode changed during following.')
        distance = self._distance(sample, now)
        if distance is not None and distance < 65:
            self.near = True
        people = [block for block in h.get('blocks', []) if block.get('id') == 1] if fresh else []
        if people:
            for block in people:
                if not all(self._number(block.get(k)) for k in ('x','y','width','height')) or not (
                        0 <= block['x'] <= 320 and 0 <= block['y'] <= 240 and
                        0 < block['width'] <= 640 and 0 < block['height'] <= 480):
                    raise ControlError('Invalid person detection coordinates.')
            self.last_seen = max(self.last_seen or 0, now-age)
        if len(people) != 1:
            self.target = None
            self.acquired_since = None
            if len(people) > 1:
                return self._pause('paused', 'Multiple person detections. Waiting without choosing an individual.')
            if self.acquired:
                if self.near:
                    return self._pause('near', 'Near-target pause remains latched until one person is clearly farther away.')
                turn = ('turn_left' if self.last_target_x < 115 else
                        'turn_right' if self.last_target_x > 205 else None)
                action = turn if turn and not self.search_turn_done else 'forward'
                self._state('searching', 'Target absent in fresh sensor data. Continuous search: ' + action.replace('_', ' ') + '.')
                if self._move(action) and action != 'forward':
                    self.search_turn_done = True
                return
            return self._pause('waiting', 'Waiting stationary for one fresh person detection.')
        self.target = {key: people[0][key] for key in ('id','x','y','width','height')}
        target = self.target
        self.last_target_x = target['x']
        distance = self._distance(sample, now)
        if ((distance is not None and distance < 65) or target['height'] >= 185 or target['width'] >= 180):
            self.near = True
        elif self.near and (distance is None or distance > 80) and target['height'] < 160 and target['width'] < 150:
            self.near = False
        if self.near:
            self.acquired_since = None
            return self._pause('near', 'Person appears near. Waiting for more separation before moving.')
        if not self.acquired:
            if self.acquired_since is None:
                self.acquired_since = now
            if now-self.acquired_since < self.ACQUIRE_SECONDS:
                return self._pause('acquiring', 'Confirming one person detection before moving.')
            self.acquired = True
        self.search_turn_done = False
        action = 'turn_left' if target['x'] < 115 else 'turn_right' if target['x'] > 205 else 'forward'
        self._state('tracking', 'Following one person detection: ' + action.replace('_', ' ') + '.')
        self._move(action)

    def _move(self, action):
        now = self.clock()
        if self.control.action is not None or not self.control.driver.done():
            return
        if self.control.posture != 'stand':
            self.control.command(self.owner, self.epoch, 'stand')
            return
        self.control.command(self.owner, self.epoch, action, allow_missing_range=True, continuous=True)
        self.steps += 1
        return True
