import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from deploy import apps


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        for name, value in {'LIVE': 'live', 'SOURCE': 'candidate', 'STATE': 'save', 'PENDING': 'save/pending'}.items():
            self.addCleanup(setattr, apps, name, getattr(apps, name))
            setattr(apps, name, self.root / value)
        apps.STATE.mkdir()

    def test_public_inventory_tracks_route_changes_without_probing_the_aggregate(self):
        def generate():
            return subprocess.run(['bash', 'host/public-check.sh', '--targets'],
                                  env={**os.environ, 'PUBLIC_CADDY_SITES_DIR': str(self.root)},
                                  capture_output=True, text=True)
        site = self.root / 'routes.caddy'
        site.write_text('health.malice.biz {\n}\nold.malice.biz {\n}\n')
        self.assertIn('https://old.malice.biz', json.loads(generate().stdout)[0]['targets'])
        site.write_text('health.malice.biz {\n}\nnew.malice.biz {\n}\n')
        self.assertEqual(json.loads(generate().stdout), [{'targets': [
            'https://health.malice.biz/live', 'https://new.malice.biz']}])
        site.unlink()
        self.assertNotEqual(generate().returncode, 0)

    def test_revision_is_readable_as_separate_dashboard_fields(self):
        sha = 'a' * 40
        apps.record_revision(sha)
        lines = (apps.LIVE / '.deployed-meta').read_text().splitlines()
        fields = dict(line.split('=', 1) for line in lines)
        self.assertEqual(fields['commit'], sha)
        self.assertEqual(fields['dirty'], '0')
        self.assertEqual(fields['branch'], 'main')
        self.assertIsNotNone(apps.datetime.fromisoformat(fields['deployed_at']).tzinfo)
        self.assertEqual((apps.LIVE / '.deployed-commit').read_text().strip(), sha)

    def test_partial_install_recovery_keeps_live_state_and_credentials(self):
        path = Path('edge/Caddyfile')
        added = Path('edge/new.conf')
        for rel in (path, added):
            apps.install(apps.SOURCE / rel, b'new')
        apps.install(apps.LIVE / path, b'previous')
        apps.install(apps.LIVE / '.deployed-meta', b'commit=old')
        private = ['edge/state/cert', 'edge/.env', 'media/suwayomi-auth-password']
        for rel in private:
            apps.install(apps.LIVE / rel, b'private', 0o600)
        apps.snapshot([path, added], {}, {})
        for rel in (path, added, '.deployed-meta'):
            apps.install(apps.LIVE / rel, b'broken')
        apps.restore_files(apps.PENDING, [path, added, *apps.MARKERS])
        self.assertEqual((apps.LIVE / path).read_bytes(), b'previous')
        self.assertEqual((apps.LIVE / '.deployed-meta').read_bytes(), b'commit=old')
        self.assertFalse((apps.LIVE / added).exists())
        for rel in private:
            self.assertFalse((apps.PENDING / rel).exists())
            with self.assertRaises(SystemExit):
                apps.restore_files(apps.PENDING, [rel])
            self.assertEqual((apps.LIVE / rel).read_bytes(), b'private')

    def test_mounted_file_and_directory_refresh_only_consumers(self):
        def bind(name):
            return {'volumes': [{'type': 'bind', 'source': str(apps.LIVE / name)}]}
        services = {'first': bind('edge/Caddyfile'), 'second': bind('edge/Caddyfile'),
                    'rules': bind('observability/rules'), 'other': bind('edge/state'),
                    'host-exporter': bind('/')}
        self.assertEqual(apps.consumers(services, ['edge/Caddyfile', 'observability/rules/alerts.yml']),
                         {'first', 'second', 'rules'})
        self.assertFalse(apps.consumers(services, ['edge/Caddyfile.bak']))

    def test_approval_expires_on_concurrent_maintenance_or_file_edit(self):
        rel = Path('media/docker-compose.yml')
        apps.install(apps.LIVE / rel, b'original')
        plans = {'media': ({}, {'flaresolverr'}, set())}
        row = dict(Id='abc', Image='old', HostConfig={'RestartPolicy': {'Name': 'unless-stopped'}},
                   State={'StartedAt': 'noon', 'Status': 'running'})
        def approval():
            return apps.approval_key([rel], plans, {'media': {'jellyfin': apps.runtime_state(row)}})
        accepted = approval()
        row['State']['Status'] = 'exited'
        self.assertNotEqual(approval(), accepted)
        row['State']['Status'] = 'running'
        plans['media'][1].add('jellyfin')
        self.assertNotEqual(approval(), accepted)
        plans['media'][1].remove('jellyfin')
        apps.install(apps.LIVE / rel, b'concurrent edit')
        self.assertNotEqual(approval(), accepted)

    def test_release_refuses_secret_or_symlink_input(self):
        link = apps.SOURCE / 'apps/mounted'
        link.parent.mkdir(parents=True)
        link.symlink_to(self.root)
        with self.assertRaises(SystemExit):
            list(apps.files(apps.SOURCE))
        link.unlink()
        (link.parent / '.env').touch()
        with self.assertRaises(SystemExit):
            list(apps.files(apps.SOURCE))

    def test_compose_recreate_does_not_count_running_or_temporary_containers(self):
        output = ''' Container games-mc-1 Recreate
 Container games-mc-1 Starting
 Container 7ee2c6593e48_games-mc-1 Waiting
 Container games-other-1 Running'''
        self.assertEqual(apps.actions(output, 'games'), {'mc'})

    def test_rollback_removes_added_service_and_activates_restored_only(self):
        old = apps.PENDING
        old.mkdir(parents=True)
        (old / 'inventory.json').write_text(json.dumps({
            'changes': [], 'affected': {'media': ['jellyfin', 'newsvc']}, 'images': {},
            'generation': 'g', 'containers': {'media': ['old-jellyfin']},
        }))
        with patch.object(apps, 'STACKS', ('media',)), \
                patch.object(apps, 'compose', side_effect=['', json.dumps({'services': {'jellyfin': {}}})]), \
                patch.object(apps, 'restore_files'), \
                patch.object(apps, 'inspect_stack', return_value={
                    'jellyfin': {'Id': 'new-jellyfin'}, 'newsvc': {'Id': 'new-container'}}), \
                patch.object(apps, 'run') as run, \
                patch.object(apps, 'activate') as activate, \
                patch.object(apps, 'verify'), \
                patch.object(apps, 'retire'):
            apps.rollback()
        run.assert_called_once_with('docker', 'rm', '-f', 'new-container',
                                    label='media/newsvc rollback removal')
        activate.assert_called_once_with('media', {'jellyfin'}, {'jellyfin'})
        self.assertTrue((apps.STATE / 'recovered').is_dir())
