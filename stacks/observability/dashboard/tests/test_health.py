import http.client
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest

spec = importlib.util.spec_from_file_location('health', Path(__file__).parents[1] / 'pipeline-health.py')
api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)


class HealthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = api.ThreadingHTTPServer(('127.0.0.1', 0), api.Handler)
        cls.address = server.server_address
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        api.TARGETS = Path(temp.name) / 'public.json'
        api.SNAPSHOT = Path(temp.name) / 'result.json'
        api.GAUGE = Path(temp.name) / 'pipeline.prom'
        api.TARGETS.write_text(json.dumps([{'targets': [api.LIVE, 'https://app.example']}]))
        api.GAUGE.write_text(''.join(f'homelab_alert_path_healthy{{component="{name}"}} 1\n'
                                     for name in ('prometheus', 'alertmanager', 'bridge', 'gotify')))
        self.publish()

    def publish(self, value='1', backup=False):
        rows = [{'metric': {'instance': api.LIVE}, 'value': [time.time(), '0']}]
        if value is not None:
            rows.append({'metric': {'instance': 'https://app.example'}, 'value': [time.time(), value]})
        if backup:
            rows.append({'metric': {}, 'value': [time.time(), '1']})
        api.SNAPSHOT.write_text(json.dumps({'status': 'success', 'data': {'result': rows}}))

    def check(self, path, code, status):
        conn = http.client.HTTPConnection(*self.address, timeout=2)
        try:
            conn.request('GET', path)
            response = conn.getresponse()
            self.assertEqual(response.status, code)
            self.assertEqual(response.getheader('Cache-Control'), 'no-store')
            raw = response.read()
            self.assertNotIn(b'app.example', raw)
            body = json.loads(raw)
            self.assertIs(body['ok'], code == 200)
            self.assertEqual(body['status'], status)
        finally:
            conn.close()

    def test_application_and_backup_outages_do_not_page_external_watchdog(self):
        self.check('/', 200, 'healthy')
        self.publish('0')
        self.check('/', 503, 'degraded')
        self.check('/services', 503, 'degraded')
        self.check('/monitoring', 200, 'healthy')
        self.publish(backup=True)
        self.check('/', 503, 'degraded')
        self.check('/services', 200, 'healthy')
        self.check('/monitoring', 200, 'healthy')

    def test_broken_pipeline_and_stale_or_missing_probes_fail_closed(self):
        os.utime(api.GAUGE, (1, 1))
        self.check('/monitoring', 503, 'critical')
        api.GAUGE.write_text(api.GAUGE.read_text().replace('gotify', 'bridge'))
        self.check('/', 503, 'critical')
        self.check('/services', 200, 'healthy')
        self.check('/live', 200, 'healthy')
        self.check('/details', 404, 'not_found')

    def test_incomplete_or_stale_monitoring_is_not_a_healthy_heartbeat(self):
        os.utime(api.SNAPSHOT, (1, 1))
        self.check('/monitoring', 503, 'critical')
        self.publish(None)
        self.check('/monitoring', 503, 'critical')
        self.check('/services', 503, 'unknown')
        api.SNAPSHOT.write_text('{')
        self.check('/', 503, 'critical')
        api.SNAPSHOT.unlink()
        self.check('/monitoring', 503, 'critical')
        self.check('/live', 200, 'healthy')
