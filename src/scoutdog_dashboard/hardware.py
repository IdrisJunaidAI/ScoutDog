"""Optional adapters. Hardware is imported only in explicit robot mode."""
import io
import math
from pathlib import Path
import threading
import time


# phase DPS cap, minimum frame period, eased-transition peak DPS, minimum transition
# Installed Robot HAT 2.5.8 and PiDog 1.4.0 both specify a 428 DPS leg maximum.
GAIT_SPEEDS = {
    'slow': (180, .06, 90, .3),
    'normal': (360, .03, 180, .2),
    'brisk': (428, .02, 300, .15),
}


def update_range(readings, distance, sampled_at):
    """Never refresh a measurement's timestamp when the sensor misses an echo."""
    valid = math.isfinite(distance) and 0 < distance <= 500
    readings['range_fault'] = None
    readings['distance_latest_valid'] = valid
    if valid:
        readings.update(distance_cm=distance, distance_at=sampled_at, distance_error=None)
    else:
        readings['distance_error'] = "No valid echo. Check the sensor's clear view."


class PreviewDog:
    def __init__(self):
        self.ready = True
        self.initializing = False
        self.error = None
        self.until = 0
        self.gait_speed = 'normal'
        self.gait_open = False
        self.head = None

    def initialize(self):
        pass

    def action(self, name, continuous=False):
        if type(continuous) is not bool or (continuous and name not in {'forward','backward','turn_left','turn_right'}):
            raise ValueError('Continuous gait is allowed only for walking movements.')
        if name in {'forward','backward','turn_left','turn_right'}:
            self.gait_open = continuous
        elif name in {'stand','sit','lie'}:
            self.gait_open = False
        if name.startswith('head_'):
            from head import head_target
            self.head = head_target(self.head, name)
        self.until = time.monotonic() + 1

    def done(self):
        return time.monotonic() >= self.until

    def stop(self):
        self.until = 0
        self.gait_open = False

    def set_gait_speed(self, name):
        if not isinstance(name, str) or name not in GAIT_SPEEDS:
            raise ValueError('Choose slow, normal, or brisk gait speed.')
        if not self.done() or self.initializing:
            raise RuntimeError('Wait until motion finishes before changing gait speed.')
        self.gait_speed = name
        return name

    def telemetry(self):
        # Explicitly labelled preview values, never represented as hardware results.
        return {"distance_cm": 90, "distance_at": time.monotonic(), "battery_v": None,
                "preview": True, "gait_speed": self.gait_speed, "head_position": self.head}

    def close(self):
        pass


class PiDogAdapter:
    def __init__(self):
        self.legs = None
        self.tail = None
        self.actions = None
        self.motion_cancel = threading.Event()
        self.motion_lock = threading.RLock()
        self.motion_thread = None
        self.gait_speed = 'normal'
        self.gait_open = False
        self.head = None
        self.busy = False
        self.ready = False
        self.initializing = False
        self.error = None
        self.cancel_init = threading.Event()
        self.halt = threading.Event()
        self.range_sensor = None
        self.range_ready = threading.Event()
        self.readings = {"distance_cm": None, "distance_at": -999, "battery_v": None,
                         "distance_error": "Starting ultrasonic sensor",
                         "range_fault": "Ultrasonic sensor is starting", "preview": False}
        self.read_lock = threading.Lock()
        self.range_thread = threading.Thread(target=self._sensors, daemon=True)
        self.range_thread.start()
        self.battery_thread = threading.Thread(target=self._battery, daemon=True)
        self.battery_thread.start()

    def initialize(self):
        with self.motion_lock:
            if self.ready or self.initializing:
                return
            self.initializing = True
            self.cancel_init.clear()
            self.error = None
        threading.Thread(target=self._initialize, daemon=True).start()

    def _initialize(self):
        try:
            from robot_hat import Robot
            from pidog.actions_dictionary import ActionDict
            if not self.range_ready.wait(timeout=3) or self.range_sensor is None:
                raise RuntimeError("Ultrasonic initialization failed; check the front sensor connection.")
            self.actions = ActionDict()
            config = str(Path.home() / '.config/pidog/pidog.conf')
            # Initialize only legs and tail. The full Pidog() constructor resets
            # the HAT and commands the loaded head; that is inappropriate here.
            self.legs = Robot(pin_list=[2, 3, 7, 8, 0, 1, 10, 11], name='legs', db=config,
                              init_angles=self.actions['lie'][0][0], init_order=[0, 2, 4, 6, 1, 3, 5, 7])
            if self.cancel_init.is_set():
                raise RuntimeError('Initialization was stopped. No further servo groups initialized.')
            self.tail = Robot(pin_list=[9], name='tail', db=config, init_angles=[0])
            self.ready = True
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
        finally:
            self.initializing = False
            # Initialization never arms motion, even if the requesting browser left.
            if self.cancel_init.is_set():
                self.stop()

    def _sensors(self):
        try:
            from robot_hat import Pin, Ultrasonic
            self.range_sensor = Ultrasonic(Pin('D1'), Pin('D0'), timeout=0.02)
            with self.read_lock:
                self.readings['range_fault'] = None
            self.range_ready.set()
            while not self.halt.is_set():
                started = time.monotonic()
                distance = float(self.range_sensor.read(times=1))
                with self.read_lock:
                    update_range(self.readings, distance, started)
                self.halt.wait(0.1)
        except Exception as exc:
            with self.read_lock:
                # Retain the last valid distance, especially a known close obstacle.
                # A stopped reader is different from an ordinary missed echo.
                self.readings.update(distance_latest_valid=False, range_fault=f'{type(exc).__name__}: {exc}',
                                     distance_error=f"Range sensor: {exc}")
            self.range_ready.set()

    def action(self, name, continuous=False):
        if type(continuous) is not bool or (continuous and name not in {'forward','backward','turn_left','turn_right'}):
            raise ValueError('Continuous gait is allowed only for walking movements.')
        if not self.ready:
            raise RuntimeError("Robot is not initialized")
        if name.startswith('head_'):
            with self.motion_lock:
                if self.busy:
                    raise RuntimeError('An action is already running')
                if self.head is None and name != 'head_center':
                    raise ValueError('Press Center head once to establish its initial position.')
                self.motion_cancel.clear()
                self.busy = True
                self.motion_thread = threading.Thread(target=self._move_head, args=(name,), daemon=True)
                self.motion_thread.start()
            return
        if name not in {'stand', 'sit', 'lie', 'wag_tail', 'forward', 'backward', 'turn_left', 'turn_right'}:
            raise ValueError('Unknown robot action')
        if name == "wag_tail":
            motor, frames, dps = self.tail, [[-12], [12], [0]], 35
        else:
            frames, part = self.actions[name]
            if part != 'legs':
                raise RuntimeError('Unexpected action body part')
            motor = self.legs
            dps = 180 if name in {'forward', 'backward', 'turn_left', 'turn_right'} else 45
        with self.motion_lock:
            if self.busy:
                raise RuntimeError('An action is already running')
            self.motion_cancel.clear()
            self.busy = True
            if name in {'forward', 'backward', 'turn_left', 'turn_right'}:
                resting = self.actions['stand'][0][0]
                # Freeze the chosen speed for this entire cycle.
                self.motion_thread = threading.Thread(target=self._move_gait,
                    args=(motor, frames, resting, self.gait_speed, continuous), daemon=True)
            else:
                if name in {'stand','sit','lie'}:
                    self.gait_open = False
                self.motion_thread = threading.Thread(target=self._move, args=(motor, frames, dps), daemon=True)
            self.motion_thread.start()

    def _move_head(self, name):
        try:
            from head import HeadMotor
            with self.motion_lock:
                if self.motion_cancel.is_set() or self.halt.is_set():
                    return
                if self.head is None:
                    motor = HeadMotor(str(Path.home() / '.config/pidog/pidog.conf'),
                                      address=self.legs.servo_list[0].address)
                    if self.motion_cancel.is_set() or self.halt.is_set():
                        motor.close()
                        return
                    # No physical position feedback is available. Only the explicit
                    # Center head command establishes this initial neutral pose.
                    try:
                        motor.servo_write_all([0, 0, 45])
                    except Exception:
                        motor.close()
                        raise
                    motor.servo_positions = [0, 0, 45]
                    self.head = motor
                    return
                motor = self.head
                target = motor.target(name)
            self._move(motor, [target], 20)
        except Exception as exc:
            self.error = f'Head command failed: {exc}'
        finally:
            with self.motion_lock:
                self.busy = False

    def _segment(self, motor, target, duration, ease=False):
        """A timed segment, including bus-write time in its deadline."""
        start = list(motor.servo_positions)
        steps = max(1, math.ceil(duration / .01))
        interval = duration / steps
        for step in range(1, steps+1):
            began = time.monotonic()
            fraction = step / steps
            blend = fraction*fraction*(3-2*fraction) if ease else fraction
            with self.motion_lock:
                if self.motion_cancel.is_set() or self.halt.is_set():
                    return False
                angles = [a+(b-a)*blend for a,b in zip(start,target)]
                motor.servo_write_all(angles)
                motor.servo_positions = angles
            spent = time.monotonic() - began
            # A delayed bus write must not cause rapid catch-up increments.
            # Normal writes fit inside the interval; overruns get a full gap.
            delay = interval-spent if spent <= interval else interval
            if self.motion_cancel.wait(max(0, delay)):
                return False
        return True

    def set_gait_speed(self, name):
        if not isinstance(name, str) or name not in GAIT_SPEEDS:
            raise ValueError('Choose slow, normal, or brisk gait speed.')
        with self.motion_lock:
            if self.busy or self.initializing:
                raise RuntimeError('Wait until motion finishes before changing gait speed.')
            self.gait_speed = name
        return name

    def _move_gait(self, motor, frames, resting, speed='normal', continuous=False):
        """Keep complete gait cycles contiguous until a final resting cycle."""
        try:
            # The old per-frame speed limit stretched different phases by
            # different amounts. Keep one cadence for the vendor gait frames.
            phase_dps, minimum_period, transition_dps, minimum_transition = GAIT_SPEEDS[speed]
            largest = max(max(abs(b-a) for a,b in zip(p,q)) for p,q in zip(frames,frames[1:]))
            period = math.ceil(max(minimum_period, largest/phase_dps) / .01) * .01
            delta = max(abs(b-a) for a,b in zip(motor.servo_positions,frames[0]))
            with self.motion_lock:
                continuing = self.gait_open
                self.gait_open = False
            # Consecutive cycles join near-identical gait poses directly. Only
            # entry from a resting pose needs the eased Stand-to-gait transition.
            entry = max(.01,delta/phase_dps) if continuing else max(minimum_transition,delta*1.5/transition_dps)
            if not self._segment(motor,frames[0],entry,ease=not continuing):
                return
            for frame in frames[1:]:
                if not self._segment(motor,frame,period):
                    return
            if continuous:
                with self.motion_lock:
                    if not self.motion_cancel.is_set() and not self.halt.is_set():
                        self.gait_open = True
            else:
                delta = max(abs(b-a) for a,b in zip(motor.servo_positions,resting))
                self._segment(motor,resting,max(minimum_transition,delta*1.5/transition_dps),ease=True)
        except Exception as exc:
            self.error = f'Servo command failed: {exc}'
        finally:
            with self.motion_lock:
                self.busy = False

    def _battery(self):
        while not self.halt.is_set():
            try:
                from robot_hat.device import get_battery_voltage
                # ADC register reads share the HAT with servo writes. Read only
                # while idle, under the same lock as action dispatch/writes.
                with self.motion_lock:
                    if self.busy or self.initializing:
                        voltage = None
                    else:
                        voltage = float(get_battery_voltage())
                if voltage is not None:
                    if not math.isfinite(voltage) or not 0 < voltage < 10:
                        raise ValueError('Invalid battery voltage')
                    with self.read_lock:
                        self.readings.update(battery_v=round(voltage, 2), battery_at=time.monotonic(), battery_error=None)
            except Exception as exc:
                with self.read_lock:
                    self.readings.update(battery_v=None, battery_at=-999, battery_error=str(exc))
            self.halt.wait(2)

    def _move(self, motor, frames, dps):
        try:
            for target in frames:
                start = list(motor.servo_positions)
                steps = max(1, math.ceil(max(abs(b-a) for a, b in zip(start, target)) / (dps * 0.02)))
                for step in range(1, steps + 1):
                    with self.motion_lock:
                        if self.motion_cancel.is_set() or self.halt.is_set():
                            return
                        angles = [a + (b-a) * step / steps for a, b in zip(start, target)]
                        motor.servo_write_all(angles)
                        motor.servo_positions = angles
                    if self.motion_cancel.wait(0.02):
                        return
        except Exception as exc:
            self.error = f'Servo command failed: {exc}'
        finally:
            with self.motion_lock:
                self.busy = False

    def done(self):
        with self.motion_lock:
            return self.ready and not self.busy

    def stop(self):
        self.cancel_init.set()
        self.motion_cancel.set()
        # Synchronize with an in-flight write. This cancels future software
        # steps; it does not de-energize a servo or measure physical stopping.
        with self.motion_lock:
            self.gait_open = False

    def telemetry(self):
        with self.read_lock:
            data = dict(self.readings)
        data['gait_speed'] = self.gait_speed
        data['head_position'] = list(self.head.servo_positions) if self.head else None
        return data

    def close(self):
        self.halt.set()
        self.stop()
        self.range_thread.join(timeout=0.5)
        self.battery_thread.join(timeout=0.5)
        if self.motion_thread:
            self.motion_thread.join(timeout=0.5)
        if self.range_sensor:
            self.range_sensor.close()
        if self.head and (not self.motion_thread or not self.motion_thread.is_alive()):
            self.head.close()


class Camera(io.BufferedIOBase):
    def __init__(self, preview=False, index=0):
        self.preview, self.index = preview, index
        self.condition = threading.Condition()
        self.frame = None
        self.frame_id = 0
        self.frame_at = 0
        self.error = None
        self.camera = None
        self.starting = False
        self.model = None
        self.af_available = False
        self.size = (1280, 720)

    def start(self):
        if self.preview or self.starting or self.camera:
            return
        self.starting = True
        threading.Thread(target=self._start, daemon=True).start()

    def _start(self):
        candidate = None
        try:
            from picamera2 import Picamera2
            from picamera2.encoders import JpegEncoder
            from picamera2.outputs import FileOutput
            from libcamera import Transform
            candidate = Picamera2(self.index)
            self.model = candidate.camera_properties.get("Model", "Raspberry Pi camera")
            config = candidate.create_video_configuration(main={"size": self.size, "format": "RGB888"},
                                                          controls={"FrameRate": 15}, buffer_count=4,
                                                          transform=Transform(hflip=1, vflip=1))
            candidate.configure(config)
            self.af_available = "AfMode" in candidate.camera_controls
            if self.af_available:
                from libcamera import controls
                candidate.set_controls({"AfMode": controls.AfModeEnum.Continuous})
            candidate.start_recording(JpegEncoder(q=80), FileOutput(self))
            self.camera = candidate
            self.error = None
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            if candidate:
                candidate.close()
        finally:
            self.starting = False

    def write(self, data):
        with self.condition:
            self.frame = bytes(data)
            self.frame_id += 1
            self.frame_at = time.monotonic()
            self.condition.notify_all()
        return len(data)

    def status(self):
        age = time.monotonic() - self.frame_at if self.frame_at else None
        return {"live": self.frame is not None and age < 2, "starting": self.starting,
                "error": self.error, "model": self.model, "frame_id": self.frame_id,
                "age_seconds": age, "autofocus": self.af_available,
                "resolution": list(self.size), "preview": self.preview}

    def snapshot(self):
        with self.condition:
            if not self.frame or time.monotonic() - self.frame_at > 2:
                raise RuntimeError("No fresh camera frame is available")
            return self.frame

    def shutdown(self):
        if self.camera:
            self.camera.stop_recording()
            self.camera.close()
