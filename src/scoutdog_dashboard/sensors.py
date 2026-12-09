"""Serialized HUSKYLENS I2C commands and detections; never changes learned data."""
import struct
import json
from pathlib import Path
import threading
import time

MODES = {
    'face_recognition': (0, 'Face recognition'),
    'object_tracking': (1, 'Object tracking'),
    'object_recognition': (2, 'Object recognition'),
    'line_tracking': (3, 'Line tracking'),
    'color_recognition': (4, 'Color recognition'),
    'tag_recognition': (5, 'Tag recognition'),
    'object_classification': (6, 'Object classification'),
}


def load_labels(path):
    """Operator-confirmed names, scoped to an algorithm's learned IDs."""
    try:
        data = json.loads(Path(path).read_text())
        if not isinstance(data, dict):
            return {}
        return {mode: {int(key): value for key, value in values.items()
                       if isinstance(key, str) and key.isdigit() and 0 < int(key) <= 65535
                       and isinstance(value, str) and 0 < len(value.strip()) <= 60}
                for mode, values in data.items() if mode in MODES and isinstance(values, dict)}
    except (OSError, ValueError):
        return {}


def packet(command, payload=b''):
    if len(payload) > 32:
        raise ValueError('Payload too long')
    body = bytes((0x55, 0xaa, 0x11, len(payload), command)) + payload
    return body + bytes((sum(body) & 255,))


def read_packet(bus, deadline):
    def read_byte():
        if time.monotonic() > deadline:
            raise TimeoutError('HUSKYLENS response timed out')
        return bus.read_byte(0x32)
    header = bytearray()
    for _ in range(512):
        header.append(read_byte())
        if header[-3:] == b'\x55\xaa\x11':
            break
        if header[-1] not in (0x55, 0xaa):
            # While an algorithm loads the I2C device may return padding bytes.
            # Respect the deadline instead of exhausting the scan immediately.
            time.sleep(0.005)
    else:
        raise ValueError('HUSKYLENS packet header not found')
    length, command = read_byte(), read_byte()
    if length > 32:
        raise ValueError('Unexpected HUSKYLENS packet length')
    payload = bytes(read_byte() for _ in range(length))
    checksum = read_byte()
    if (0x55 + 0xaa + 0x11 + length + command + sum(payload)) & 255 != checksum:
        raise ValueError('HUSKYLENS checksum mismatch')
    return command, payload


def decode_detections(bus, deadline):
    command, payload = read_packet(bus, deadline)
    if command != 0x29 or len(payload) < 6:
        raise ValueError('Expected HUSKYLENS frame information')
    count, learned, frame = struct.unpack_from('<HHH', payload)
    if count > 20:
        raise ValueError('Too many detections in one response')
    blocks, arrows = [], []
    for _ in range(count):
        kind, data = read_packet(bus, deadline)
        if len(data) != 10:
            raise ValueError('Invalid detection size')
        a, b, c, d, target_id = struct.unpack('<HHHHH', data)
        if kind == 0x2a:
            # A detected person can extend past the image edge. Real firmware
            # returned center=(113,130), size=(121,262) in a 320x240 frame.
            # Keep positive bounded raw sizes; they are not range measurements.
            if not (a <= 320 and b <= 240 and 0 < c <= 640 and 0 < d <= 480):
                raise ValueError(f'Invalid block coordinates: center=({a},{b}), size=({c},{d})')
            blocks.append({'x': a, 'y': b, 'width': c, 'height': d, 'id': target_id})
        elif kind == 0x2b:
            if not (a <= 320 and c <= 320 and b <= 240 and d <= 240):
                raise ValueError('Invalid line coordinates')
            arrows.append({'x_tail': a, 'y_tail': b, 'x_head': c, 'y_head': d, 'id': target_id})
        else:
            raise ValueError('Unexpected HUSKYLENS detection')
    return {'blocks': blocks, 'arrows': arrows, 'frame': frame, 'learned_ids': learned}


class HuskyLens:
    def __init__(self, enabled=True, labels_path=None):
        self.enabled = enabled
        self.labels = load_labels(labels_path or Path(__file__).with_name('husky_labels.json'))
        self.halt = threading.Event()
        self.lock = threading.RLock()
        self.reading = {'connected': False, 'message': 'Connecting over I²C…' if enabled else 'Not connected in interface preview.', 'blocks': [], 'arrows': [], 'frame': None}
        self.sample_at = 0
        self.mode = None
        self.mode_generation = 0
        self.sample_generation = -1
        self.switching = False
        self.pending_mode = None
        self.mode_error = None
        if enabled:
            threading.Thread(target=self.run, daemon=True).start()

    def set_mode(self, name):
        if name not in MODES:
            raise ValueError('Unsupported HUSKYLENS mode')
        with self.lock:
            if not self.enabled:
                raise RuntimeError('Connect the real HUSKYLENS to change its mode.')
            if self.switching:
                raise RuntimeError('A HUSKYLENS mode change is already in progress.')
            if not self.status()['connected']:
                raise RuntimeError('HUSKYLENS must be connected before changing modes.')
            self.pending_mode = name
            self.switching = True
            self.mode_error = None
            self.reading.update(blocks=[], arrows=[])
            return self.mode_generation + 1

    def _switch(self, bus, name):
        bus.write_i2c_block_data(0x32, 12, list(packet(0x2d, struct.pack('<H', MODES[name][0]))))
        deadline = time.monotonic() + 1.5
        self.halt.wait(0.1)
        command, payload = read_packet(bus, deadline)
        if command != 0x2e or payload:
            raise ValueError('HUSKYLENS did not acknowledge the mode change')
        with self.lock:
            self.mode = name
            self.mode_generation += 1
            self.sample_at = 0
            self.sample_generation = -1
            self.reading.update(blocks=[], arrows=[], frame=None)
        self.halt.wait(0.3)

    def run(self):
        try:
            from smbus2 import SMBus
        except ImportError:
            with self.lock:
                self.reading['message'] = 'The smbus2 package is required.'
            return
        while not self.halt.is_set():
            try:
                with SMBus(1) as bus:
                    while not self.halt.is_set():
                        with self.lock:
                            name, self.pending_mode = self.pending_mode, None
                        if name:
                            self._switch(bus, name)
                        started = time.monotonic()
                        bus.write_i2c_block_data(0x32, 12, list(packet(0x20)))
                        self.halt.wait(0.035)
                        result = decode_detections(bus, started + 0.6)
                        with self.lock:
                            self.sample_at = started
                            self.sample_generation = self.mode_generation
                            self.reading = dict(connected=True, message='I²C link active', **result)
                            if name:
                                self.switching = False
                        self.halt.wait(0.2)
            except Exception as exc:
                with self.lock:
                    self.reading = {'connected': False, 'blocks': [], 'arrows': [], 'frame': None,
                                    'message': f'Check I²C mode and wiring: {exc}'}
                    self.mode = None
                    self.sample_generation = -1
                    if self.switching:
                        self.mode_error = f'Mode change failed: {exc}'
                    self.switching = False
                    self.pending_mode = None
                self.halt.wait(2)

    def status(self):
        with self.lock:
            result = dict(self.reading)
            labels = self.labels.get(self.mode, {})
            result['blocks'] = [dict(block, label=labels[block['id']]) if block['id'] in labels
                                else dict(block) for block in result.get('blocks', [])]
            age = time.monotonic() - self.sample_at
            if result['connected'] and age > 1:
                result.update(connected=False, blocks=[], arrows=[], message='HUSKYLENS readings are stale.')
            result.update(mode=self.mode, mode_label=MODES[self.mode][1] if self.mode else 'Not set by dashboard',
                          switching=self.switching, requested_mode=self.pending_mode, mode_error=self.mode_error,
                          mode_generation=self.mode_generation, sample_generation=self.sample_generation,
                          age_seconds=age if self.sample_at else None,
                          modes=[{'value': key, 'label': value[1]} for key, value in MODES.items()])
            return result
