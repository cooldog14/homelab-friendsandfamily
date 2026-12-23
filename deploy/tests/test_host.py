import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "host.sh"


class HostPlanTests(unittest.TestCase):
    def fixture(self):
        temp = tempfile.TemporaryDirectory()
        root = Path(temp.name)
        (root / "deploy").mkdir()
        shutil.copy(SCRIPT, root / "deploy/host.sh")
        host = root / "host"
        host.mkdir()
        (host / "homelab-metrics.service").write_text(
            "[Unit]\nDescription=Test metrics\n\n[Service]\nType=oneshot\nExecStart=/bin/true\n"
        )
        (host / "homelab-metrics.timer").write_text(
            "[Unit]\nDescription=Test metrics timer\n\n[Timer]\nOnUnitActiveSec=5m\n\n[Install]\nWantedBy=timers.target\n"
        )
        (host / "homelab-metrics").write_text("#!/bin/sh\nexit 0\n")
        return temp, root

    def run_cli(self, root, *args):
        env = os.environ.copy()
        env["HOST_PLAN_ROOT"] = str(root / "live")
        return subprocess.run(
            ["sh", str(root / "deploy/host.sh"), *args], cwd=root,
            env=env, text=True, capture_output=True, check=False,
        )

    def test_explicit_plan_lists_only_changed_family(self):
        temp, root = self.fixture()
        with temp:
            result = self.run_cli(root, "plan", "homelab-metrics")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("unit:homelab-metrics.service", result.stdout)
        self.assertIn("unit:homelab-metrics.timer", result.stdout)
        self.assertIn("bin:homelab-metrics", result.stdout)
        self.assertNotIn("unit:homelab-firewall-neko.service", result.stdout)

    def test_unscoped_plan_lists_changes_without_installing(self):
        temp, root = self.fixture()
        with temp:
            result = self.run_cli(root, "plan")
            self.assertFalse((root / "live/etc/systemd/system").exists())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("host deployment plan", result.stdout)
        self.assertIn("bin:homelab-metrics", result.stdout)

    def test_mutations_require_known_explicit_chill_family(self):
        for args in (
            ("apply",),
            ("rollback",),
            ("apply", "all"),
            ("rollback", "all"),
            ("apply", "homelab-not-real"),
            ("plan", "malice-restic-backup"),
        ):
            with self.subTest(args=args):
                result = subprocess.run(
                    ["sh", str(SCRIPT), *args], cwd=SCRIPT.parents[1],
                    text=True, capture_output=True, check=False,
                )
                self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
