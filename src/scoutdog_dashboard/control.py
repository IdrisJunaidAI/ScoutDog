"""Small, testable command supervisor. No hardware imports in this module."""
import math
import threading
import time
from collections import deque


class ControlError(Exception):
    pass


class Controller:
    ACTIONS = {"stand", "sit", "lie", "wag_tail", "forward", "backward", "turn_left", "turn_right"}
    HEAD = {"head_up", "head_down", "head_left", "head_right", "head_tilt_left", "head_tilt_right", "head_center"}
    ACTIONS |= HEAD
    WALK = {"forward", "backward", "turn_left", "turn_right"}
    LEASE_SECONDS = 1.2
    HOLD_LEASE_SECONDS = 0.6
    RANGE_MAX_AGE = 0.4
    ACTION_TIMEOUT = 10

    def __init__(self, driver, clock=time.monotonic):
        self.driver, self.clock = driver, clock
        self.lock = threading.RLock()
        self.armed = False
        self.owner = None
        self.last_heartbeat = 0
        self.epoch = 0
        self.action = None
        self.action_started = 0
        self.range_override = False
        self.hold_forward = False
        self.last_hold_heartbeat = 0
        self.posture = "unknown"
        self.reason = "Enable controls when the dog is ready."
        self.events = deque(maxlen=60)
        self.event_id = 0
        self.log("Dashboard started. Motion is disabled.")

    def log(self, message):
        self.event_id += 1
        self.events.appendleft({"id": self.event_id, "time": time.strftime("%H:%M:%S"), "message": message})

    def status(self):
        with self.lock:
            return {"armed": self.armed, "epoch": self.epoch, "action": self.action,
                    "range_override": self.range_override, "hold_forward": self.hold_forward,
                    "posture": self.posture, "reason": self.reason,
                    "initializing": self.driver.initializing, "connected": self.driver.ready,
                    "error": self.driver.error, "events": list(self.events)}

    def arm(self, owner, checks):
        with self.lock:
            if checks.get("operator_present") is not True or checks.get("calibrated") is not True:
                raise ControlError("Confirm that you are beside the calibrated dog on a clear floor.")
            if self.armed and owner != self.owner:
                raise ControlError("Another browser controls the dog. Stop it before taking control.")
            if not self.driver.ready:
                raise ControlError(self.driver.error or "Initialize the robot first.")
            if self.hold_forward or self.action is not None or not self.driver.done():
                raise ControlError('Let the current movement finish or stop it before enabling controls.')
            self.driver.stop()
            self.epoch += 1
            self.owner = owner
            self.last_heartbeat = self.clock()
            self.armed = True
            self.action = None
            self.range_override = False
            self.hold_forward = False
            self.last_hold_heartbeat = 0
            self.reason = "Controls enabled. Stay beside the dog."
            self.log("Controls enabled by the operator.")
            return self.epoch

    def authorize(self, owner, epoch):
        if not self.armed or owner != self.owner or epoch != self.epoch:
            raise ControlError("Controls are disabled or this browser does not own the current session.")
        if self.clock() - self.last_heartbeat > self.LEASE_SECONDS:
            self.stop("Connection heartbeat expired.")
            raise ControlError(self.reason)

    def heartbeat(self, owner, epoch):
        with self.lock:
            self.authorize(owner, epoch)
            self.last_heartbeat = self.clock()

    def pause(self, owner, epoch, reason="Motion paused."):
        """Cancel writes without renewing or replacing the current control lease.

        The driver may still be finishing its cancelled worker. Further commands
        retain the normal done() check before starting any replacement movement.
        """
        with self.lock:
            self.authorize(owner, epoch)
            was_moving = self.action in (self.WALK | {"stand", "sit", "lie"}) or getattr(self.driver, 'gait_open', False)
            self.action = None
            self.range_override = False
            self.hold_forward = False
            self.last_hold_heartbeat = 0
            if was_moving:
                self.posture = "unknown"
            try:
                self.driver.stop()
            except Exception as exc:
                self.stop(f"Pause failed: {exc}. Motion disabled.")
                raise ControlError(self.reason) from exc
            self.reason = reason
            self.log(reason)

    def stop(self, reason="Stopped by the operator."):
        with self.lock:
            self.armed = False
            self.owner = None
            self.epoch += 1
            was_moving = self.action in (self.WALK | {"stand", "sit", "lie"}) or getattr(self.driver, 'gait_open', False)
            self.action = None
            self.range_override = False
            self.hold_forward = False
            self.last_hold_heartbeat = 0
            if was_moving:
                self.posture = "unknown"
            self.reason = reason
            try:
                self.driver.stop()
            except Exception as exc:
                self.reason = f"Stop command failed: {exc}. Use the physical power switch."
            self.log(self.reason)

    def clear_path(self, allow_missing_range=False):
        if type(allow_missing_range) is not bool:
            raise ControlError('The missing-range option must be a boolean.')
        sample = self.driver.telemetry()
        value = sample.get("distance_cm")
        valid = type(value) in (int, float) and math.isfinite(value) and 0 < value <= 500
        # Keep a known close obstacle blocking even when the last echo is stale.
        if valid and value < 35:
            raise ControlError("Front obstacle is closer than 35 cm.")
        if sample.get('range_fault'):
            raise ControlError('Ultrasonic sensor fault: ' + str(sample['range_fault']))
        if allow_missing_range:
            return
        sampled_at = sample.get("distance_at", -999)
        valid_time = type(sampled_at) in (int, float) and math.isfinite(sampled_at)
        age = self.clock() - sampled_at if valid_time else float('inf')
        if not valid or not 0 <= age <= self.RANGE_MAX_AGE:
            raise ControlError("A fresh ultrasonic distance reading is required for walking.")

    def command(self, owner, epoch, action, allow_missing_range=False, continuous=False):
        with self.lock:
            self.authorize(owner, epoch)
            if self.hold_forward:
                raise ControlError('Release Hold to walk or press Stop before another command.')
            self._dispatch(action, allow_missing_range, continuous)

    def _dispatch(self, action, allow_missing_range=False, continuous=False):
        """Dispatch under self.lock after session or active-hold validation."""
        if action not in self.ACTIONS:
            raise ControlError("Unknown action.")
        if type(continuous) is not bool or (continuous and action not in self.WALK):
            raise ControlError('Continuous gait is allowed only for walking movements.')
        if type(allow_missing_range) is not bool or (allow_missing_range and action not in self.WALK):
            raise ControlError('The missing-range option is allowed only for walking movements.')
        if not self.driver.ready or self.driver.initializing:
            raise ControlError('Wait until the robot is initialized.')
        if self.driver.error:
            raise ControlError('Robot fault: ' + self.driver.error)
        if self.action is not None or not self.driver.done():
            raise ControlError("Wait for the current action to finish, or press Stop.")
        if action in self.WALK:
            if self.posture != "stand":
                raise ControlError("Press Stand and let it finish before taking a step.")
            self.clear_path(allow_missing_range)
        self.driver.action(action, continuous=continuous)
        self.action, self.action_started = action, self.clock()
        self.range_override = allow_missing_range
        self.reason = (f"Running {action.replace('_', ' ')} with operator-confirmed clearance; missing echoes are allowed."
                       if allow_missing_range else f"Running {action.replace('_', ' ')} once.")
        self.log(self.reason)

    def start_hold(self, owner, epoch):
        with self.lock:
            self.authorize(owner, epoch)
            if self.hold_forward:
                raise ControlError('Hold to walk is already active.')
            self._dispatch('forward', allow_missing_range=True, continuous=True)
            self.hold_forward = True
            self.last_hold_heartbeat = self.clock()
            self.reason = 'Hold to walk is active. Release or press Stop to stop and disable motion.'
            self.log(self.reason)

    def renew_hold(self, owner, epoch):
        with self.lock:
            self.authorize(owner, epoch)
            if not self.hold_forward:
                raise ControlError('Hold to walk is not active.')
            if self.clock() - self.last_hold_heartbeat > self.HOLD_LEASE_SECONDS:
                self.stop('Hold-to-walk renewal expired. Motion disabled.')
                raise ControlError(self.reason)
            self.last_hold_heartbeat = self.clock()

    def end_hold(self, owner, epoch):
        with self.lock:
            self.authorize(owner, epoch)
            if self.hold_forward:
                self.stop('Hold to walk released. Motion disabled.')

    def tick(self):
        with self.lock:
            if not self.armed:
                return
            if self.clock() - self.last_heartbeat > self.LEASE_SECONDS:
                self.stop("Connection lost or browser left the controls. Motion disabled.")
                return
            if self.hold_forward and self.clock() - self.last_hold_heartbeat > self.HOLD_LEASE_SECONDS:
                self.stop('Hold-to-walk renewal expired. Motion disabled.')
                return
            if self.driver.error:
                self.stop("Robot fault: " + self.driver.error)
                return
            if self.action in self.WALK:
                try:
                    self.clear_path(self.range_override)
                except ControlError as exc:
                    self.stop(str(exc))
                    return
            if self.action and self.clock() - self.action_started > self.ACTION_TIMEOUT:
                self.stop("Action timed out. Check the dog before enabling controls again.")
            elif self.action and self.driver.done():
                completed = self.action
                self.action = None
                self.range_override = False
                if completed in {"stand", "sit", "lie"}:
                    self.posture = completed
                self.reason = "Ready for the next action."
                self.log(completed.replace("_", " ").capitalize() + " completed (servo commands finished).")
                if self.hold_forward:
                    try:
                        self._dispatch('forward', allow_missing_range=True, continuous=True)
                    except Exception as exc:
                        self.stop('Hold to walk stopped: ' + str(exc))
