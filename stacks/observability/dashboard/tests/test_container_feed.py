from __future__ import annotations

import importlib.util
from importlib.machinery import SourceFileLoader
import json
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

import clients
import snapshot
from collectors import Collectors
from config import Settings, load_config

ROOT = Path(__file__).resolve().parents[4]
LOADER = SourceFileLoader("host_container_feed", str(ROOT / "host/homelab-dashboard-containers"))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
host = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(host)
NOW = 1770000000


def docker_row(id_char, stack, service, *, state="running", status="Up (healthy)"):
    return {
        "Id": id_char * 64,
        "Labels": {
            "com.docker.compose.project": stack,
            "com.docker.compose.service": service,
            "sensitive": "private-label",
        },
        "Names": [f"/{stack}-{service}-1"],
        "State": state,
        "Status": status,
        "ImageID": "sha256:example",
        "Created": NOW - 300,
        "Mounts": ["private-mount"],
    }


class ContainerFeedTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "containers.json"
        self.settings = Settings.from_env({
            "CONTAINER_FEED": str(self.path),
            "JELLYFIN_API_KEY": "private-dashboard-key",
        })
        self.config = load_config()
        self.collector = Collectors(self.settings, self.config)
        clock = patch("time.time", return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)

    def test_inventory_flows_from_host_to_snapshot_and_metrics(self):
        docker_list = [
            docker_row("a", "edge", "caddy"),
            docker_row("b", "media", "jellyfin", state="exited", status="Exited (137)"),
            docker_row("c", "media", "bazarr", status="Up (health: starting)"),
            docker_row("d", "media", "sonarr", status="Up (unhealthy)"),
            docker_row("e", "standalone", "", state="exited", status="Exited (1)"),
        ]
        detail = {
            "Config": {"Env": ["TOKEN=private-env"]},
            "RestartCount": 3,
            "State": {
                "ExitCode": 137,
                "OOMKilled": True,
                "StartedAt": "2026-02-02T00:00:00Z",
                "FinishedAt": "2026-02-02T00:01:00Z",
                "Error": "private-error",
                "Health": {"Log": ["private-health-log"]},
            },
        }
        requests = []

        def get(path, limit):
            requests.append((path, limit))
            if path == "/containers/json?all=1":
                return json.dumps(docker_list).encode()
            if path.endswith("/json"):
                self.assertIn(path.split("/")[2][0], {"b", "d"})
                return json.dumps(detail).encode()
            self.assertIn(path.split("/")[2][0], {"a", "b", "d"})
            self.assertIn("&tail=30", path)
            self.assertEqual(limit, host.LOG_LIMIT)
            return b"2026-02-02T00:00:00Z warn private-dashboard-key\n"

        payload = host.collect(get)
        host.publish(payload, self.path)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.assertEqual(len(requests), 6)
        self.assertNotIn("private-", self.path.read_text())
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

        self.collector.containers.set_ok(self.collector._fetch_containers())
        self.collector.inventory.set_ok({"compose": {
            "edge": {"services": {"caddy": {}}},
            "media": {"services": dict.fromkeys(("bazarr", "jellyfin", "sonarr", "radarr"), {})},
        }})
        data = snapshot.build_snapshot(self.collector, self.config, self.settings, NOW)
        rows = {row["id"]: row for row in data["services"]}
        self.assertEqual(rows["edge/caddy"]["health"], "healthy")
        self.assertEqual(rows["media/bazarr"]["health"], "starting")
        self.assertEqual(rows["media/sonarr"]["health"], "unhealthy")
        self.assertEqual(rows["media/jellyfin"]["state"], "exited")
        self.assertEqual(rows["media/jellyfin"]["detail"]["exit_code"], 137)
        self.assertTrue(rows["media/jellyfin"]["detail"]["oom_killed"])
        self.assertEqual(rows["media/radarr"]["state"], "absent")
        self.assertEqual({event["message"] for event in data["logs"]}, {"warn ***"})
        self.assertIn('homelab_app_healthy{app="caddy"} 1', self.collector.render_metrics(NOW))

        with patch("time.time", return_value=NOW + 46):
            with self.assertRaisesRegex(clients.ClientError, "timestamp is stale") as error:
                self.collector._fetch_containers()
        self.collector.containers.set_error(str(error.exception))
        stale = snapshot.build_snapshot(self.collector, self.config, self.settings, NOW + 46)
        self.assertEqual({row["state"] for row in stale["services"]}, {"unknown"})
        self.assertIn("Host container feed unavailable", {alert["title"] for alert in stale["alerts"]})
        self.assertIn('homelab_app_healthy{app="caddy"} 0', self.collector.render_metrics(NOW + 46))

    def test_unavailable_or_malformed_feed_fails_without_inventing_a_list(self):
        with self.assertRaisesRegex(clients.ClientError, "cannot read host container feed"):
            self.collector._fetch_containers()
        for document, reason in (
            (b"{", "invalid host container feed JSON"),
            (b'{"version":0}', "unsupported host container feed"),
            (b'{"version":1,"collected_at":1770000001}', "timestamp is stale or invalid"),
            (b'{"version":1,"collected_at":1770000000,"containers":[{}],"logs":{}}', "invalid row"),
        ):
            with self.subTest(document=document):
                self.path.write_bytes(document)
                with self.assertRaisesRegex(clients.ClientError, reason):
                    self.collector._fetch_containers()

    def test_failed_publication_preserves_previous_snapshot(self):
        host.publish({"old": True}, self.path)
        with patch.object(host.os, "replace", side_effect=OSError("rename failed")):
            with self.assertRaises(OSError):
                host.publish({"old": False}, self.path)
        self.assertEqual(json.loads(self.path.read_bytes()), {"old": True})
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_compose_uses_read_only_feed_without_engine_access(self):
        compose = yaml.safe_load((ROOT / "stacks/observability/docker-compose.yml").read_text())
        dashboard = compose["services"]["dashboard"]
        self.assertNotIn("DOCKER_SOCKET", dashboard["environment"])
        self.assertNotIn("DOCKER_HOST", dashboard["environment"])
        self.assertNotIn("docker.sock", str(dashboard["volumes"]))
        self.assertIn({
            "type": "bind", "source": str(host.FEED.parent), "target": str(host.FEED.parent),
            "read_only": True, "bind": {"create_host_path": False},
        }, dashboard["volumes"])
