"""Public status from local snapshots only. No upstream calls or inventory in responses."""
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import time

GAUGE = Path(os.environ.get('PIPELINE_GAUGE', '/textfile/homelab-alert-path.prom'))
SNAPSHOT = GAUGE.with_name('homelab-public-health.json')
TARGETS = Path('/public.json')
MAX_AGE = 15 * 60
COMPONENTS = {'prometheus', 'alertmanager', 'bridge', 'gotify'}
LIVE = 'https://health.malice.biz/live'


def pipeline(now):
    try:
        stamp = GAUGE.stat().st_mtime
        expected = {f'homelab_alert_path_healthy{{component="{name}"}} 1' for name in COMPONENTS}
        rows = [line for line in GAUGE.read_text().splitlines() if not line.startswith('#')]
        return 0 <= now - stamp <= MAX_AGE and len(rows) == len(expected) and set(rows) == expected, stamp
    except (OSError, ValueError):
        return False, None


def probes(now):
    try:
        stamp = SNAPSHOT.stat().st_mtime
        expected = set(json.loads(TARGETS.read_text())[0]['targets'])
        expected.remove(LIVE)
        result = json.loads(SNAPSHOT.read_text())
        if not expected or result['status'] != 'success' or not 0 <= now - stamp <= MAX_AGE:
            return 'unknown', False, stamp
        samples = {}
        backup_alarm = False
        for row in result['data']['result']:
            metric = row['metric']
            value = row['value'][1]
            if metric == {}:  # count of firing backup alerts, absent when zero
                backup_alarm = int(value) > 0
            elif metric['instance'] in expected:
                samples[metric['instance']] = value
        if samples.keys() != expected or not set(samples.values()) <= {'0', '1'}:
            return 'unknown', False, stamp
        return 'degraded' if '0' in samples.values() else 'healthy', backup_alarm, stamp
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return 'unknown', False, None


def health(path):
    if path == '/live':
        return 200, {'ok': True, 'status': 'healthy'}
    if path not in ('/', '/monitoring', '/services'):
        return 404, {'ok': False, 'status': 'not_found'}

    now = time.time()
    services, backup_alarm, stamp = probes(now)
    if path == '/services':
        status = services
    else:
        ready, checked = pipeline(now)
        stamp = min(checked, stamp) if checked and stamp else None
        monitoring = 'healthy' if ready and services != 'unknown' else 'critical'
        status = monitoring
        if path == '/' and monitoring == 'healthy' and (services != 'healthy' or backup_alarm):
            status = 'degraded'
    body = {'ok': status == 'healthy', 'status': status,
            'updated_at': datetime.fromtimestamp(stamp, timezone.utc).isoformat(timespec='seconds') if stamp else None}
    if path == '/':
        body['checks'] = {'monitoring': monitoring, 'services': services}
    return (200 if body['ok'] else 503), body


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        code, result = health(self.path.partition('?')[0])
        body = json.dumps(result).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


if __name__ == '__main__':
    ThreadingHTTPServer(('0.0.0.0', int(os.environ.get('PORT', '8080'))), Handler).serve_forever()
