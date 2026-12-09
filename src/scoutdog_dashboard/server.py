#!/usr/bin/env python3
"""ScoutDog dashboard, bound to loopback and reached through authenticated SSH."""
import argparse
import json
import mimetypes
import re
import secrets
import signal
import threading
import time
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from control import Controller, ControlError
from hardware import Camera, PiDogAdapter, PreviewDog
from sensors import HuskyLens
from patrol import Patrol
from following import Follower
from vision import SceneVision, CapturedFrame, VisionError

ROOT = Path(__file__).resolve().parent


class Dashboard:
    def __init__(self, mode, camera_index=0):
        self.mode = mode
        self.driver = PreviewDog() if mode == "preview" else PiDogAdapter()
        self.controller = Controller(self.driver)
        self.camera = Camera(preview=mode == "preview", index=camera_index)
        self.husky = HuskyLens(enabled=mode == "robot")
        self.patrol = Patrol(self.controller, self.husky)
        self.follower = Follower(self.controller, self.husky)
        self.vision = SceneVision(self._scene_snapshot, enabled=mode == 'robot')
        self.vision_epoch = None
        self.sessions = {}
        self.session_lock = threading.Lock()
        self.halt = threading.Event()
        self.stream_slots = threading.BoundedSemaphore(3)
        self.camera.start()
        threading.Thread(target=self._watchdog, daemon=True).start()

    def _scene_snapshot(self):
        with self.camera.condition:
            return CapturedFrame(self.camera.snapshot(), self.camera.frame_at, self.camera.frame_id)

    def vision_status(self):
        with self.controller.lock:
            state = self.vision.status()
            state['view_current'] = (self.vision_epoch == self.controller.epoch and
                                     not self.controller.armed and not self.driver.initializing)
            return state

    def analyze_scene(self):
        with self.controller.lock:
            if (self.controller.armed or self.controller.action or self.driver.initializing or
                    getattr(self.driver, 'busy', False) or (self.driver.ready and not self.driver.done())):
                raise ControlError('Disable motion and wait until Scout is stationary before analyzing a view.')
            if self.patrol.active or self.patrol.worker_busy or self.follower.active:
                raise ControlError('Wait for the AI watch to finish before analyzing another view.')
            self.vision_epoch = self.controller.epoch
            return self.vision.request()

    def scene_for_watch(self):
        state = self.vision_status()
        age = state['age_seconds']
        if (state['busy'] or state['phase'] != 'ready' or not state['scene'] or
                state['scene_generation'] != state['generation'] or not state['view_current'] or
                age is None or not 0 <= age <= Patrol.SCENE_MAX_AGE):
            raise ControlError('Analyze a fresh camera view with motion disabled before Camera-informed watch.')
        return {'scene': state['scene'], 'captured_at': state['captured_at']}

    def _watchdog(self):
        while not self.halt.wait(0.05):
            try:
                self.controller.tick()
                self.patrol.tick()
                self.follower.tick()
            except Exception as exc:
                self.follower.stop(f"Tracking controller error: {exc}")
                self.patrol.stop(f"Patrol controller error: {exc}")
                self.controller.stop(f"Controller error: {exc}")

    def new_session(self):
        with self.session_lock:
            now = time.monotonic()
            self.sessions = {key: value for key, value in self.sessions.items() if value[1] > now}
            if len(self.sessions) > 100:
                raise RuntimeError("Too many browser sessions")
            token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            self.sessions[token] = (csrf, now + 12 * 3600)
            return token, csrf

    def session(self, token):
        with self.session_lock:
            value = self.sessions.get(token)
            return value[0] if value and value[1] > time.monotonic() else None

    def status(self):
        data = self.driver.telemetry()
        sampled = data.pop("distance_at", -999)
        data["distance_fresh"] = 0 <= time.monotonic() - sampled < Controller.RANGE_MAX_AGE
        if not data["distance_fresh"]:
            data["distance_cm"] = None
        battery_at = data.pop('battery_at', -999)
        data['battery_fresh'] = 0 <= time.monotonic() - battery_at < 10
        if not data['battery_fresh']:
            data['battery_v'] = None
        cpu_path = Path('/sys/class/thermal/thermal_zone0/temp')
        try:
            cpu_temp = round(float(cpu_path.read_text()) / 1000, 1) if self.mode == "robot" else None
        except (OSError, ValueError):
            cpu_temp = None
        return {"mode": self.mode, "control": self.controller.status(), "camera": self.camera.status(),
                "sensors": data, "cpu_temp_c": cpu_temp,
                "huskylens": self.husky.status(),
                "vision": self.vision_status(),
                "patrol": self.patrol.status(), "following": self.follower.status(),
                "thermal": {"connected": False, "message": "Temperature sensor is not configured."}}


class Handler(BaseHTTPRequestHandler):
    server_version = "ScoutDog/0.1"
    protocol_version = "HTTP/1.1"

    @property
    def app(self):
        return self.server.app

    def log_message(self, fmt, *args):
        # Keep the service journal useful without logging every heartbeat/frame.
        if args and str(args[0]).startswith('POST') and '/heartbeat ' not in str(args[0]) and '/drive/renew ' not in str(args[0]):
            super().log_message(fmt, *args)

    def valid_host(self):
        try:
            host = urlsplit('http://' + self.headers.get('Host', '')).hostname
            return host in {'localhost', '127.0.0.1', '::1'}
        except ValueError:
            return False

    def get_session(self):
        cookie = cookies.SimpleCookie()
        try:
            cookie.load(self.headers.get('Cookie', ''))
            token = cookie['scoutdog_session'].value if 'scoutdog_session' in cookie else ''
        except cookies.CookieError:
            token = ''
        return token, self.app.session(token)

    def send_data(self, data, status=200, content_type='application/json', extra=None):
        if isinstance(data, (dict, list)):
            data = json.dumps(data, allow_nan=False).encode()
        elif isinstance(data, str):
            data = data.encode()
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'self'; img-src 'self' blob:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        try:
            if not self.valid_host():
                return self.send_data({'error': 'Use the local SSH dashboard address.'}, 403)
            path = urlsplit(self.path).path
            if path in {'/', '/app.js', '/style.css'}:
                asset = ROOT / 'static' / ('index.html' if path == '/' else path[1:])
                return self.send_data(asset.read_bytes(), content_type=mimetypes.guess_type(asset.name)[0] or 'text/plain')
            token, csrf = self.get_session()
            if path == '/api/session':
                extra = {}
                if not csrf:
                    token, csrf = self.app.new_session()
                    extra['Set-Cookie'] = f'scoutdog_session={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=43200'
                return self.send_data({'csrf': csrf, 'mode': self.app.mode}, extra=extra)
            if not csrf:
                return self.send_data({'error': 'Refresh the dashboard to start a session.'}, 401)
            if path == '/api/status':
                return self.send_data(self.app.status())
            if path == '/api/snapshot':
                data = self.app.camera.snapshot()
                return self.send_data(data, content_type='image/jpeg', extra={
                    'Content-Disposition': 'attachment; filename="scoutdog-' + time.strftime('%Y%m%d-%H%M%S') + '.jpg"'})
            if path == '/api/stream':
                return self.stream()
            return self.send_data({'error': 'Not found'}, 404)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            self.send_data({'error': str(exc)}, 503)

    def stream(self):
        if not self.app.stream_slots.acquire(blocking=False):
            return self.send_data({'error': 'Three camera viewers are already connected.'}, 429)
        try:
            if not self.app.camera.status()['live']:
                return self.send_data({'error': 'Camera is not streaming yet.'}, 503)
            self.send_response(200)
            self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=SCOUTFRAME')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Connection', 'close')
            self.end_headers()
            self.connection.settimeout(3)
            camera = self.app.camera
            last = -1
            while not self.app.halt.is_set():
                with camera.condition:
                    camera.condition.wait_for(lambda: camera.frame_id != last, timeout=1)
                    if time.monotonic() - camera.frame_at > 2:
                        break
                    if camera.frame_id == last:
                        continue
                    last, frame = camera.frame_id, camera.frame
                self.wfile.write(b'--SCOUTFRAME\r\nContent-Type: image/jpeg\r\nContent-Length: ' + str(len(frame)).encode() + b'\r\n\r\n' + frame + b'\r\n')
            self.close_connection = True
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        finally:
            self.app.stream_slots.release()

    def do_POST(self):
        try:
            if not self.valid_host() or self.headers.get('Origin') != 'http://' + self.headers.get('Host', ''):
                return self.send_data({'error': 'The command must come from this dashboard.'}, 403)
            token, csrf = self.get_session()
            if not csrf or not secrets.compare_digest(self.headers.get('X-Scout-CSRF', ''), csrf):
                return self.send_data({'error': 'Refresh the dashboard to reconnect.'}, 403)
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 4096:
                return self.send_data({'error': 'Invalid request size'}, 400)
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                return self.send_data({'error': 'Expected a JSON object'}, 400)
            client = data.get('client', '')
            if not isinstance(client, str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,80}', client):
                return self.send_data({'error': 'Missing browser identifier'}, 400)
            owner = token + ':' + client
            path = urlsplit(self.path).path
            control = self.app.controller
            if path == '/api/stop':
                self.app.patrol.stop()
                self.app.follower.stop()
                self.app.vision.cancel()
                control.stop()
            elif path == '/api/initialize':
                with control.lock:
                    if data.get('control_epoch') != control.epoch:
                        raise ControlError('Controls changed. Try your command again.')
                    if self.app.vision.status()['busy']:
                        raise ControlError('Wait for camera analysis to finish before initializing the robot.')
                    if self.app.patrol.active or self.app.follower.active:
                        raise ControlError('Stop the automatic session before initializing the robot.')
                    if control.armed:
                        raise ControlError('Disable controls before initializing.')
                    self.app.vision.cancel()
                    self.app.driver.initialize()
            elif path == '/api/arm':
                with control.lock:
                    if data.get('control_epoch') != control.epoch:
                        raise ControlError('Controls changed. Try your command again.')
                    if self.app.vision.status()['busy']:
                        raise ControlError('Wait for camera analysis to finish before enabling motion.')
                    if self.app.patrol.active or self.app.follower.active:
                        raise ControlError('Stop the automatic session before enabling manual controls.')
                    epoch = control.arm(owner, {'operator_present': True, 'calibrated': True})
                    self.app.vision.cancel()
                return self.send_data({'ok': True, 'epoch': epoch})
            elif path == '/api/heartbeat':
                if data.get('epoch') is not None:
                    control.heartbeat(owner, data.get('epoch'))
                if data.get('patrol_id') is not None:
                    self.app.patrol.heartbeat(owner, data.get('patrol_id'))
                if data.get('follow_id') is not None:
                    self.app.follower.heartbeat(owner, data.get('follow_id'))
            elif path == '/api/action':
                with control.lock:
                    if self.app.patrol.active or self.app.follower.active:
                        raise ControlError('Stop the automatic session before issuing manual actions.')
                    control.command(owner, data.get('epoch'), data.get('action'),
                                    allow_missing_range=data.get('action') in control.WALK)
            elif path in {'/api/drive/start', '/api/drive/renew', '/api/drive/stop'}:
                with control.lock:
                    if path == '/api/drive/start':
                        if self.app.patrol.active or self.app.follower.active or self.app.vision.status()['busy']:
                            raise ControlError('Stop the automatic session before using manual walking.')
                        control.start_hold(owner, data.get('epoch'))
                    elif path == '/api/drive/renew':
                        control.renew_hold(owner, data.get('epoch'))
                    else:
                        control.end_hold(owner, data.get('epoch'))
            elif path == '/api/gait':
                with control.lock:
                    if control.action or control.driver.initializing or self.app.patrol.active or self.app.follower.active:
                        raise ControlError('Finish the current movement before changing walking pace.')
                    if control.armed:
                        control.authorize(owner, data.get('epoch'))
                    control.driver.set_gait_speed(data.get('speed'))
                    control.log('Walking pace: ' + data.get('speed') + '.')
            elif path == '/api/camera/retry':
                self.app.camera.start()
            elif path == '/api/vision/analyze':
                generation = self.app.analyze_scene()
                return self.send_data({'ok': True, 'generation': generation})
            elif path == '/api/huskylens/mode':
                with control.lock:
                    if self.app.patrol.active or self.app.follower.active:
                        raise ControlError('Stop the automatic session before manually switching modes.')
                    if control.action or self.app.driver.initializing:
                        raise ControlError('Wait for the robot to finish moving before switching modes.')
                    if control.armed:
                        control.authorize(owner, data.get('epoch'))
                    name = data.get('mode')
                    self.app.husky.set_mode(name)
                    control.log('Requested HUSKYLENS mode: ' + name.replace('_', ' ') + '.')
            elif path == '/api/follow/start':
                if self.app.mode != 'robot':
                    raise ControlError('Person following is available on the connected robot.')
                with control.lock:
                    if data.get('control_epoch') != control.epoch:
                        raise ControlError('Controls changed. Try your command again.')
                    if self.app.patrol.active or self.app.patrol.worker_busy or self.app.vision.status()['busy']:
                        raise ControlError('Finish the current AI session before following.')
                    run_id = self.app.follower.start(owner, data.get('epoch'))
                return self.send_data({'ok': True, 'follow_id': run_id})
            elif path == '/api/patrol/start':
                if self.app.mode != 'robot':
                    raise ControlError('AI patrol is available only on the connected robot.')
                with control.lock:
                    if self.app.follower.active:
                        raise ControlError('Stop person following before starting a patrol.')
                    if data.get('control_epoch') != control.epoch:
                        raise ControlError('Controls changed. Try your command again.')
                    if self.app.vision.status()['busy']:
                        raise ControlError('Wait for camera analysis to finish before starting the AI watch.')
                    scene = self.app.scene_for_watch() if data.get('task') == 'scene' else None
                    run_id = self.app.patrol.start(owner, data.get('epoch'), data.get('task'),
                        walking=data.get('walking', False), charger_unplugged=data.get('walking') is True,
                        scene=scene, allow_missing_range=data.get('walking') is True)
                return self.send_data({'ok': True, 'patrol_id': run_id})
            else:
                return self.send_data({'error': 'Unknown command'}, 404)
            self.send_data({'ok': True})
        except (ControlError, VisionError) as exc:
            self.send_data({'error': str(exc)}, 409)
        except (ValueError, TypeError) as exc:
            self.send_data({'error': 'Invalid request: ' + str(exc)}, 400)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            self.app.follower.stop(f'Command error: {exc}')
            self.app.patrol.stop(f'Command error: {exc}')
            self.app.controller.stop(f'Command error: {exc}')
            self.send_data({'error': str(exc)}, 500)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=['preview', 'robot'], default='preview')
    parser.add_argument('--port', type=int, default=8787)
    parser.add_argument('--camera-index', type=int, default=0)
    args = parser.parse_args()
    app = Dashboard(args.mode, args.camera_index)
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    server.daemon_threads = True
    server.app = app
    def shutdown(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, shutdown)
    print(f'ScoutDog {args.mode}: http://127.0.0.1:{args.port} (SSH access only)', flush=True)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        app.halt.set()
        app.husky.halt.set()
        app.vision.close()
        app.follower.stop('Dashboard service is shutting down.')
        app.patrol.stop('Dashboard service is shutting down.')
        app.controller.stop('Dashboard service is shutting down.')
        app.camera.shutdown()
        server.server_close()
        app.driver.close()


if __name__ == '__main__':
    main()
