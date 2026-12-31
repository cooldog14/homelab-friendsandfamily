import os
import tempfile
import unittest
import subprocess
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "malice.sh"


class MalicePlanTests(unittest.TestCase):
    def test_plan_lists_scripts_and_validates_smartd_without_installing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "deploy").mkdir()
            (root / "host").mkdir()
            (root / "bin").mkdir()
            (root / "live").mkdir()
            for target, script in {
                SCRIPT: None,
                root / "host/homelab-metrics": "#!/bin/sh\nexit 0\n",
                root / "host/homelab-backup-stats": "#!/usr/bin/env python3\nprint(1)\n",
                root / "host/smartd-notify": "#!/bin/sh\nexit 0\n",
                root / "host/malice-smartd-config": '#!/bin/sh\necho "/dev/sda -a"\n',
                root / "host/malice-backup-stats-env.conf": "[Service]\nEnvironment=X=1\n",
                root / "host/malice-nut/nut.conf": "MODE=standalone\n",
                root / "host/malice-nut/ups.conf": "[cyberpower]\n",
                root / "host/malice-nut/upsd.conf": "LISTEN 127.0.0.1 3493\n",
                root / "host/malice-nut/upsd.users.in": "password = @UPSMON_PASSWORD@\n",
                root / "host/malice-nut/upsmon.conf.in": "MONITOR @UPSMON_PASSWORD@\n",
                root / "bin/smartd": "#!/bin/sh\nexit 0\n",
            }.items():
                if script is None:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(script)
            (root / "deploy/malice.sh").write_text(SCRIPT.read_text())
            for path in root.rglob("*"):
                if path.is_file():
                    path.chmod(0o755)
            env = {
                **os.environ,
                "PATH": f"{root / 'bin'}:{os.environ['PATH']}",
                "MALICE_ROOT": str(root / "live"),
            }
            result = subprocess.run(
                ["sh", str(root / "deploy/malice.sh"), "plan"], cwd=root, env=env,
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("host/homelab-metrics", result.stdout)
            self.assertIn("host/smartd-notify", result.stdout)
            self.assertIn("smartd:/etc/smartd.conf", result.stdout)
            self.assertIn("host/malice-nut/ups.conf", result.stdout)
            self.assertIn("nut:/etc/nut/upsd.users", result.stdout)
            self.assertIn("nut:/etc/nut/upsmon.conf", result.stdout)
            self.assertFalse((root / "live/etc").exists())


if __name__ == "__main__":
    unittest.main()
