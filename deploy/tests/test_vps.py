import os
from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'vps.sh'


class VpsDeployTests(unittest.TestCase):
    def test_caddy_reload_failure_restores_previous_files(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            etc = base / 'etc'
            sites = etc / 'caddy/sites'
            nft = etc / 'nftables.d'
            bindir = base / 'bin'
            for path in (sites, nft, bindir, base / 'state', base / 'run/lock'):
                path.mkdir(parents=True)
            (etc / 'caddy/Caddyfile').write_text('old caddy\n')
            (sites / 'health.caddy').write_text('old site\n')
            (nft / 'homelab_nat.conf').write_text('old nat\n')
            (nft / 'homelab_firewall.conf').write_text('old firewall\n')
            for name, body in {
                'caddy': '#!/bin/sh\nexit 0\n',
                'nft': '#!/bin/sh\n'
                       'if [ "$1" = "-f" ]; then echo "$@" >> "$VPS_NFT_CALLS"; fi\n'
                       'exit 0\n',
                'systemctl': '#!/bin/sh\n'
                             'case "$1" in reload) exit 1;; esac\n'
                             'exit 0\n',
            }.items():
                fake = bindir / name
                fake.write_text(body)
                fake.chmod(0o755)
            env = {
                **os.environ,
                'PATH': f'{bindir}:{os.environ["PATH"]}',
                'VPS_ETC': str(etc),
                'VPS_STATE': str(base / 'state'),
                'VPS_LOCK': str(base / 'run/lock/deploy.lock'),
                'VPS_NFT_CALLS': str(base / 'nft_calls'),
            }
            result = subprocess.run(
                ['sh', str(SCRIPT), 'apply'], cwd=SCRIPT.parents[1],
                env=env, text=True, capture_output=True, check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('Caddy reload failed', result.stderr)
            self.assertEqual((etc / 'caddy/Caddyfile').read_text(), 'old caddy\n')
            self.assertEqual((sites / 'health.caddy').read_text(), 'old site\n')
            self.assertFalse((sites / 'photos.caddy').exists())
            self.assertFalse((base / 'nft_calls').exists())
            self.assertEqual((nft / 'homelab_nat.conf').read_text(), 'old nat\n')
            self.assertEqual((nft / 'homelab_firewall.conf').read_text(), 'old firewall\n')


if __name__ == '__main__':
    unittest.main()
