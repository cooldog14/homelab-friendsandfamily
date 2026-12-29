from __future__ import annotations

import importlib.util
from importlib.machinery import SourceFileLoader
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

import clients
import parsers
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
            self.assertIn(path.split("/")[2][0], {"a", "b"})
            self.assertIn("&tail=30", path)
            self.assertEqual(limit, host.LOG_LIMIT)
            return b"2026-02-02T00:00:00Z warn private-dashboard-key\n"

        payload = host.collect(get)
        logs_path = self.path.with_name("logs.json")
        host.publish({"version": 1, "collected_at": payload["collected_at"], "logs": payload["logs"]}, logs_path)
        payload["logs"] = {}
        host.publish(payload, self.path)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o640)
        self.assertEqual(stat.S_IMODE(logs_path.stat().st_mode), 0o640)
        self.assertNotIn("private-dashboard-key", self.path.read_text())
        self.assertEqual(len(requests), 5)
        self.assertNotIn("private-", self.path.read_text())
        self.assertEqual(list(self.path.parent.iterdir()), [self.path, logs_path])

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
            with self.assertRaisesRegex(clients.ClientError, "horodatage du flux de conteneurs périmé") as error:
                self.collector._fetch_containers()
        self.collector.containers.set_error(str(error.exception))
        stale = snapshot.build_snapshot(self.collector, self.config, self.settings, NOW + 46)
        self.assertEqual({row["state"] for row in stale["services"]}, {"unknown"})
        self.assertIn("Flux de conteneurs indisponible", {alert["title"] for alert in stale["alerts"]})
        self.assertIn('homelab_app_healthy{app="caddy"} 0', self.collector.render_metrics(NOW + 46))

    def test_unavailable_or_malformed_feed_fails_without_inventing_a_list(self):
        with self.assertRaisesRegex(clients.ClientError, "lecture du flux de conteneurs impossible"):
            self.collector._fetch_containers()
        self.path.with_name("logs.json").write_text(json.dumps({"version": 1, "collected_at": 1770000000, "logs": {}}))
        for document, reason in (
            (b"{", "JSON du flux de conteneurs invalide"),
            (b'{"version":0}', "flux de conteneurs non pris en charge"),
            (b'{"version":1,"collected_at":1770000001}', "horodatage du flux de conteneurs périmé ou invalide"),
            (b'{"version":1,"collected_at":1770000000,"containers":[{}],"logs":{}}', "ligne invalide"),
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

    def test_raw_logs_are_separate_from_the_regular_feed(self):
        # Only the directory is mounted, but secrets stay in a separately written root file.
        self.assertEqual(host.LOG_FEED, host.FEED.with_name("logs.json"))
        self.assertNotEqual(host.LOG_FEED, host.FEED)

    def test_inventory_uses_memory_redacted_values_without_raw_log_file(self):
        self.assertEqual(host.LOG_FEED.name, "logs.json")
        self.assertEqual(self.settings.container_feed, str(self.path))

    def test_inventory_exposes_routes_and_service_fields_not_secrets(self):
        root = self.path.parent
        (root / "edge").mkdir()
        (root / "edge/Caddyfile").write_text("@app host private.example\nreverse_proxy @app backend:80\nheader X-Key secret-value\n")
        (root / "public.json").write_text(json.dumps([{"targets": [
            "https://public.example", "https://health.malice.biz/live"]}]))
        (root / "edge/docker-compose.yml").write_text("services: {proxy: {image: proxy:1, environment: {TOKEN: secret-value}}}")
        bot = root / "bot.yml"
        bot.write_text("services: {bot: {command: secret-value}}")
        (root / ".deployed-meta").write_text("commit=abc123\ndirty=0\nother=secret-value\n")
        path = root / "inventory.json"
        host.publish(host.inventory(parsers, root, bot, root / "public.json"), path)
        self.assertNotIn("secret-value", path.read_text())
        data = self.collector._fetch_inventory()
        self.assertIs(data["git"]["dirty"], False)
        self.assertEqual(data["compose"]["edge"]["services"]["proxy"]["image"], "proxy:1")
        self.assertIn("bot", data["compose"]["musicbot"]["services"])
        self.assertIn("notes", data["compose"]["notes"]["services"])
        self.assertIn("jellyfiesta", data["compose"]["jellyfiesta"]["services"])
        routes = self.collector._fetch_routes()
        self.assertEqual(routes["private"][0]["host"], "private.example")
        self.assertEqual({route["host"] for route in routes["public"]},
                         {"public.example", "health.malice.biz"})
        self.assertIsNone(routes["public"][0]["upstream"])
        with self.assertRaises(ValueError):
            host.inventory(parsers, root, bot, root / "missing.json")
        with patch("time.time", return_value=NOW + 121):
            with self.assertRaisesRegex(clients.ClientError, "inventaire de l'hôte périmé"):
                self.collector._fetch_inventory()

    def test_compose_uses_read_only_feed_without_engine_access(self):
        compose = yaml.safe_load((ROOT / "stacks/observability/docker-compose.yml").read_text())
        dashboard = compose["services"]["dashboard"]
        self.assertNotIn("DOCKER_SOCKET", dashboard["environment"])
        self.assertNotIn("DOCKER_HOST", dashboard["environment"])
        self.assertNotIn("docker.sock", str(dashboard["volumes"]))
        self.assertNotEqual(dashboard["user"].split(":")[0], "0")
        for mount in dashboard["volumes"]:
            source = mount["source"] if isinstance(mount, dict) else mount.split(":")[0]
            self.assertIn(source, {str(host.FEED.parent), "/var/run/tailscale"})
        self.assertIn({
            "type": "bind", "source": str(host.FEED.parent), "target": str(host.FEED.parent),
            "read_only": True, "bind": {"create_host_path": False},
        }, dashboard["volumes"])
