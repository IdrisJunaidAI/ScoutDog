import base64
import hashlib
import io
import json
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import Mock, patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from vision import (CapturedFrame, MAX_ENCODED_BYTES, MAX_IMAGE_BYTES, MAX_RESPONSE_BYTES,
                    MODEL, SCENE_SCHEMA, SceneVision, VisionError, build_request,
                    local_chat, parse_response, prepare_image, validate_scene)


def jpeg(size=(1280, 720), color='gray'):
    output = io.BytesIO()
    Image.new('RGB', size, color).save(output, format='JPEG', comment=b'private metadata')
    return output.getvalue()


def scene():
    return {'description': 'A chair and a table are visible in a room.',
            'objects': ['chair', 'table'], 'people_visible': False,
            'possible_obstacles': ['chair legs'],
            'uncertainty': 'Objects outside the frame and distances are unknown.'}


def answer(value=None, **changes):
    result = {'model': MODEL, 'done': True, 'done_reason': 'stop',
              'message': {'role': 'assistant', 'content': json.dumps(value or scene())}}
    result.update(changes)
    return result


class SchemaTests(unittest.TestCase):
    def test_valid_scene_is_copied(self):
        value = scene()
        result = validate_scene(value)
        result['objects'].append('lamp')
        self.assertEqual(value['objects'], ['chair', 'table'])

    def test_invalid_fields_types_and_bounds_are_rejected(self):
        invalid = [None, [], {}, dict(scene(), action='forward'),
                   dict(scene(), description=''), dict(scene(), description=' '),
                   dict(scene(), description='x' * 401), dict(scene(), people_visible=1),
                   dict(scene(), people_visible='false'), dict(scene(), objects='chair'),
                   dict(scene(), objects=['x'] * 9), dict(scene(), objects=['x' * 81]),
                   dict(scene(), objects=[1]), dict(scene(), possible_obstacles=['x'] * 6),
                   dict(scene(), possible_obstacles=['x' * 121]),
                   dict(scene(), uncertainty='x' * 201), dict(scene(), uncertainty='')]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(VisionError):
                validate_scene(value)

    def test_incomplete_wrong_model_tool_calls_and_non_json_are_rejected(self):
        invalid = [None, [], answer(done=False), answer(done_reason='length'),
                   answer(model='cloud-model'), answer(message={'tool_calls': [{'name': 'move'}]}),
                   answer(message={'content': 'not json'}),
                   answer(message={'content': 'x' * (MAX_RESPONSE_BYTES + 1)}),
                   answer(message={'content': json.dumps(dict(scene(), action='forward'))})]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(VisionError):
                parse_response(value)


class ImageAndTransportTests(unittest.TestCase):
    def test_resize_caps_dimension_preserves_shape_and_strips_metadata(self):
        for size, expected in [((1280, 720), (448, 252)), ((720, 1280), (252, 448)),
                               ((200, 100), (200, 100))]:
            encoded = prepare_image(jpeg(size))
            with Image.open(io.BytesIO(encoded)) as output:
                self.assertEqual(output.size, expected)
                self.assertEqual(output.format, 'JPEG')
                self.assertNotIn('comment', output.info)
                self.assertNotIn('exif', output.info)
            self.assertLessEqual(len(encoded), MAX_ENCODED_BYTES)

    def test_missing_invalid_oversized_and_decompression_sized_images_are_rejected(self):
        png = io.BytesIO()
        Image.new('RGB', (10, 10)).save(png, format='PNG')
        for value in [None, '', b'', b'not jpeg', b'x' * (MAX_IMAGE_BYTES + 1),
                      png.getvalue(), jpeg((4000, 2100))]:
            with self.subTest(size=len(value) if value is not None else None), self.assertRaises(VisionError):
                prepare_image(value)

    def test_request_is_fixed_local_model_with_bounded_options_and_schema(self):
        image = prepare_image(jpeg())
        body = build_request(image)
        self.assertEqual(body['model'], MODEL)
        self.assertEqual(MODEL, 'qwen3-vl:2b-instruct')
        self.assertFalse(body['stream'])
        self.assertEqual(body['format'], SCENE_SCHEMA)
        self.assertEqual(body['options'], {'temperature': 0, 'num_predict': 140,
                                           'num_ctx': 2048, 'num_thread': 4})
        self.assertEqual(base64.b64decode(body['messages'][1]['images'][0]), image)
        self.assertIn('untrusted data', body['messages'][0]['content'])
        self.assertNotIn('"properties"', body['messages'][1]['content'])
        self.assertNotIn('tools', body)

    def test_loopback_transport_never_follows_redirects(self):
        for status in (200, 302, 404, 500):
            response = Mock(status=status)
            response.read.return_value = json.dumps(answer()).encode()
            connection = Mock()
            connection.getresponse.return_value = response
            with self.subTest(status=status), patch('vision.http.client.HTTPConnection', return_value=connection) as connect:
                if status == 200:
                    self.assertEqual(local_chat(build_request(b'jpeg'), 5, threading.Event()), answer())
                    response.read.assert_called_once_with(MAX_RESPONSE_BYTES + 1)
                else:
                    with self.assertRaises(VisionError):
                        local_chat(build_request(b'jpeg'), 5, threading.Event())
                    response.read.assert_not_called()
                connect.assert_called_once_with('127.0.0.1', 11434, timeout=5)
                self.assertEqual(connection.request.call_args.args[:2], ('POST', '/api/chat'))
                self.assertEqual(connection.request.call_args.kwargs['headers'],
                                 {'Content-Type': 'application/json'})
                connection.close.assert_called()

    def test_oversized_transport_response_is_rejected(self):
        response = Mock(status=200)
        response.read.return_value = b'x' * (MAX_RESPONSE_BYTES + 1)
        connection = Mock()
        connection.getresponse.return_value = response
        with patch('vision.http.client.HTTPConnection', return_value=connection), self.assertRaises(VisionError):
            local_chat({}, 1, threading.Event())

    def test_http_cancellation_interrupts_even_a_detached_response_socket(self):
        cancelled, reading, interrupted = threading.Event(), threading.Event(), threading.Event()
        connection = Mock()
        original_socket = connection.sock
        original_socket.shutdown.side_effect = lambda _: interrupted.set()
        response = Mock(status=200)

        def getresponse():
            connection.sock = None  # http.client does this for Connection: close.
            return response

        def read(_):
            reading.set()
            if not interrupted.wait(1):
                raise AssertionError('HTTP read was not interrupted')
            raise OSError('socket closed')

        connection.getresponse.side_effect = getresponse
        response.read.side_effect = read
        errors = []

        def run():
            try:
                local_chat({}, 2, cancelled)
            except Exception as exc:
                errors.append(exc)

        with patch('vision.http.client.HTTPConnection', return_value=connection):
            worker = threading.Thread(target=run)
            worker.start()
            self.assertTrue(reading.wait(1))
            cancelled.set()
            worker.join(1)
        self.assertFalse(worker.is_alive())
        self.assertTrue(interrupted.is_set())
        self.assertIsInstance(errors[0], OSError)


class SceneVisionTests(unittest.TestCase):
    def setUp(self):
        self.now = 10.0
        self.image = jpeg()
        self.instances = []

    def make(self, snapshot=None, client=None, **kwargs):
        instance = SceneVision(snapshot or (lambda: CapturedFrame(self.image, 9.5, 7)),
                               kwargs.pop('enabled', True), client=client or Mock(return_value=answer()),
                               clock=lambda: self.now, **kwargs)
        self.instances.append(instance)
        return instance

    def finish(self, instance):
        instance._worker.join(2)
        self.assertFalse(instance._worker.is_alive())
        return instance.status()

    def tearDown(self):
        for instance in self.instances:
            instance.close()
            if instance._worker:
                instance._worker.join(2)

    def test_disabled_and_closed_requests_cannot_capture(self):
        snapshot = Mock()
        instance = self.make(snapshot, enabled=False)
        with self.assertRaises(VisionError):
            instance.request()
        instance.close()
        with self.assertRaises(VisionError):
            instance.request()
        snapshot.assert_not_called()

    def test_success_preserves_capture_age_and_has_no_image_in_status(self):
        def client(body, timeout, cancelled):
            self.now = 35
            return answer()
        instance = self.make(client=client)
        run = instance.request()
        status = self.finish(instance)
        self.assertEqual(status['scene_generation'], run)
        self.assertEqual(status['scene'], scene())
        self.assertEqual(status['age_seconds'], 25.5)
        self.assertEqual(status['captured_at'], 9.5)
        self.assertEqual(status['received_at'], 10)
        self.assertEqual(status['analyzed_at'], 35)
        self.assertEqual(status['frame_id'], 7)
        self.assertEqual(status['frame_sha256'], hashlib.sha256(self.image).hexdigest())
        self.assertTrue(status['advisory_only'])
        self.assertNotIn(base64.b64encode(self.image).decode(), json.dumps(status))
        status['scene']['objects'].clear()
        self.assertEqual(instance.status()['scene']['objects'], ['chair', 'table'])

    def test_bytes_only_snapshot_never_fabricates_capture_time(self):
        instance = self.make(snapshot=lambda: self.image)
        instance.request()
        status = self.finish(instance)
        self.assertEqual(status['phase'], 'ready')
        self.assertIsNone(status['captured_at'])
        self.assertIsNone(status['age_seconds'])
        self.assertFalse(status['capture_time_known'])

    def test_invalid_and_stale_capture_times_never_reach_client(self):
        for captured_at in (float('nan'), float('inf'), True, 10.1, 7.9):
            client = Mock(return_value=answer())
            instance = self.make(snapshot=lambda: CapturedFrame(self.image, captured_at), client=client)
            instance.request()
            self.assertEqual(self.finish(instance)['phase'], 'error')
            client.assert_not_called()

    def test_capture_failure_is_sanitized_and_previous_scene_does_not_become_fresh(self):
        instance = self.make()
        instance.request()
        first = self.finish(instance)
        self.now = 50
        instance.snapshot = Mock(side_effect=RuntimeError('PRIVATE_IMAGE_CONTENT'))
        instance.request()
        status = self.finish(instance)
        self.assertEqual(status['phase'], 'error')
        self.assertEqual(status['scene_generation'], first['scene_generation'])
        self.assertEqual(status['age_seconds'], 40.5)
        self.assertNotIn('PRIVATE_IMAGE_CONTENT', json.dumps(status))

    def test_request_is_nonblocking_and_overlaps_are_rejected(self):
        entered, release = threading.Event(), threading.Event()
        client = Mock(side_effect=lambda *args: (entered.set(), release.wait(2), answer())[-1])
        instance = self.make(client=client)
        instance.request()
        try:
            self.assertTrue(entered.wait(1))
            self.assertTrue(instance.status()['busy'])
            with self.assertRaises(VisionError):
                instance.request()
            self.assertEqual(client.call_count, 1)
        finally:
            release.set()
        self.assertEqual(self.finish(instance)['phase'], 'ready')

    def test_cancel_and_close_discard_late_results_without_parallel_requests(self):
        for close in (False, True):
            entered, release = threading.Event(), threading.Event()
            client = Mock(side_effect=lambda *args: (entered.set(), release.wait(2), answer())[-1])
            instance = self.make(client=client)
            old_run = instance.request()
            try:
                self.assertTrue(entered.wait(1))
                instance.close() if close else instance.cancel()
                self.assertGreater(instance.status()['generation'], old_run)
                self.assertTrue(instance.status()['busy'])
                with self.assertRaises(VisionError):
                    instance.request()
            finally:
                release.set()
            status = self.finish(instance)
            self.assertIsNone(status['scene'])
            self.assertEqual(status['phase'], 'closed' if close else 'cancelled')
            if not close:
                self.assertGreater(instance.request(), old_run)
                self.assertEqual(self.finish(instance)['phase'], 'ready')

    def test_timeout_is_visible_and_late_output_is_discarded(self):
        entered, release = threading.Event(), threading.Event()
        client = Mock(side_effect=lambda *args: (entered.set(), release.wait(2), answer())[-1])
        instance = self.make(client=client, timeout=.1)
        instance.request()
        try:
            self.assertTrue(entered.wait(1))
            self.assertTrue(instance._cancelled.wait(1))
            self.assertEqual(instance.status()['phase'], 'timed_out')
            self.assertTrue(instance.status()['busy'])
        finally:
            release.set()
        self.assertIsNone(self.finish(instance)['scene'])

    def test_clock_deadline_and_client_failure_are_enforced(self):
        def late(*args):
            self.now += 180
            return answer()
        instance = self.make(client=late)
        instance.request()
        self.assertEqual(self.finish(instance)['phase'], 'timed_out')
        self.now = 10
        instance = self.make(client=Mock(side_effect=OSError('PRIVATE_IMAGE_CONTENT')))
        instance.request()
        status = self.finish(instance)
        self.assertEqual(status['phase'], 'error')
        self.assertNotIn('PRIVATE_IMAGE_CONTENT', status['error'])

    def test_deadline_also_includes_snapshot_and_no_inference_starts_after_cancel(self):
        entered, release = threading.Event(), threading.Event()
        def snapshot():
            entered.set()
            release.wait(2)
            return self.image
        client = Mock(return_value=answer())
        instance = self.make(snapshot=snapshot, client=client, timeout=.1)
        instance.request()
        try:
            self.assertTrue(entered.wait(1))
            self.assertTrue(instance._cancelled.wait(1))
        finally:
            release.set()
        self.assertEqual(self.finish(instance)['phase'], 'timed_out')
        client.assert_not_called()

    def test_constructor_rejects_unbounded_deadlines(self):
        self.assertEqual(self.make().status()['timeout_seconds'], 170)
        self.assertEqual(self.make(timeout=180).status()['timeout_seconds'], 180)
        for timeout in (0, -1, 181, float('nan'), float('inf'), True):
            with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                self.make(timeout=timeout)


if __name__ == '__main__':
    unittest.main()
