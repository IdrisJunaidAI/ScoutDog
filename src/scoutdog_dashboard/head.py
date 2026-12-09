"""Explicit head commands without vendor constructors that reconfigure shared PWM.

Requires the legs' existing 50 Hz / 4095-count servo timer initialization. This
helper never resets the HAT or configures timers. Commanded angles are not physical
position feedback. The caller must require Center as the first explicit command
because the initial physical pose cannot be recovered from vendor cached values.
"""
import ast
import math
from pathlib import Path
import re


PINS = (4, 6, 5)  # yaw, roll, pitch
NEUTRAL = (0, 0, 45)
LIMITS = ((-30, 30), (-20, 20), (30, 65))
DELTAS = {'head_up': (2, 5), 'head_down': (2, -5),
          'head_left': (0, 5), 'head_right': (0, -5),
          'head_tilt_left': (1, 5), 'head_tilt_right': (1, -5)}
ACTIONS = frozenset(DELTAS) | {'head_center'}


def load_offsets(db):
    match = re.search(r'^\s*head_servo_offset_list\s*=\s*(\[[^\n]*\])\s*$',
                      Path(db).read_text(), re.MULTILINE)
    if not match:
        raise ValueError('Saved head calibration is missing.')
    try:
        offsets = ast.literal_eval(match.group(1))
    except (ValueError, SyntaxError) as exc:
        raise ValueError('Saved head calibration is invalid.') from exc
    if (not isinstance(offsets, list) or len(offsets) != 3 or
            any(type(x) not in (int, float) or not math.isfinite(x) or abs(x) > 20 for x in offsets)):
        raise ValueError('Saved head calibration must contain three finite offsets within 20 degrees.')
    return list(offsets)


def head_target(current, action):
    """Pure bounded target calculation, also usable by hardware-free preview mode."""
    if action == 'head_center':
        return list(NEUTRAL)
    if action not in DELTAS:
        raise ValueError('Unknown head action.')
    if (not isinstance(current, (list, tuple)) or len(current) != 3 or
            any(type(x) not in (int, float) or not math.isfinite(x) or not low <= x <= high
                for x, (low, high) in zip(current, LIMITS))):
        raise ValueError('Center the head before incremental commands.')
    target = list(current)
    axis, delta = DELTAS[action]
    low, high = LIMITS[axis]
    target[axis] = max(low, min(high, target[axis] + delta))
    return target


class HeadMotor:
    """Robot-compatible motor surface; constructor performs no PWM writes."""
    def __init__(self, db, bus=None, *, address):
        # Reuse the address detected by the already initialized leg servos.
        # Robot HAT revisions may use either address; never guess or rescan here.
        if type(address) is not int or address not in (0x14, 0x15):
            raise ValueError('Use the initialized Robot HAT servo address (0x14 or 0x15).')
        self.offset = load_offsets(db)
        self.servo_positions = list(NEUTRAL)  # Assumption until explicit Center.
        self.commanded = False
        self.address = address
        self._owns_bus = bus is None
        if bus is None:
            from smbus2 import SMBus
            bus = SMBus(1)
        self.bus = bus

    def target(self, action):
        return head_target(self.servo_positions, action)

    def servo_write_all(self, angles):
        if (not isinstance(angles, (list, tuple)) or len(angles) != 3 or
                any(type(x) not in (int, float) or not math.isfinite(x) or not low <= x <= high
                    for x, (low, high) in zip(angles, LIMITS))):
            raise ValueError('Head command is outside its bounded angle range.')
        if not self.commanded and list(angles) != list(NEUTRAL):
            raise ValueError('Center the head explicitly before incremental commands.')
        for pin, angle, offset in zip(PINS, angles, self.offset):
            # Same conversion and SMBus byte order as installed robot_hat Servo/PWM/I2C.
            pulse_us = 500 + ((angle + offset + 90) / 180) * 2000
            count = int(pulse_us / 20000 * 4095)
            word = ((count & 0xff) << 8) | (count >> 8)
            self.bus.write_word_data(self.address, 0x20 + pin, word)
        self.servo_positions = list(angles)
        self.commanded = True

    def close(self):
        if self._owns_bus:
            self.bus.close()
