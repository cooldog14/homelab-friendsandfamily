"""Metrics rendering stays pure and fails closed without scrape-time I/O."""

from __future__ import annotations

import copy
import io
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import app
import metrics
from collectors import Collectors
from config import Settings, load_config


def samples(text: str) -> dict[str, float]:
    return {key: float(value) for key, value in (line.rsplit(" ", 1) for line in text.splitlines())}


def snapshots() -> tuple[dict, dict]:
    return (
        {"data": {"jellyfin": {}}, "error": None, "updated_timestamp_seconds": 1000},
        {"data": {"by_key": {"edge/caddy": {"state": "running", "health": "healthy"}}},
         "error": None, "updated_timestamp_seconds": 1000},
    )


class MetricsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.integrations, self.containers = snapshots()

    def render(self, now: float = 1001) -> str:
        return metrics.render(self.integrations, self.containers, now)

    def test_caddy_healthy_and_timestamp(self) -> None:
        text = self.render()
        values = samples(text)
        self.assertIn('homelab_app_healthy{app="caddy"} 1\n', text)
        self.assertEqual(values['homelab_app_check_timestamp_seconds{app="caddy"}'], 1000)

    def test_playback_exports_only_fresh_numeric_counters_and_known_stages(self) -> None:
        self.integrations["data"]["jellyfin"] = {"playback_metrics": {
            "video": {"requests": 3, "failures": 0, "milliseconds": 242, "url": "private"},
            "private": {"requests": 42}, "audio": {"failures": -1, "requests": "private"},
        }}
        text = self.render()
        self.assertIn('homelab_jellyfin_milliseconds_total{stage="video"} 242\n', text)
        self.assertIn('homelab_jellyfin_failures_total{stage="video"} 0\n', text)
        self.assertNotIn("private", text)
        self.assertNotIn('stage="audio"', text)
        self.assertNotIn("homelab_jellyfin_", self.render(now=1301))

    def test_absent_stopped_starting_and_unhealthy_containers_fail(self) -> None:
        key = "edge/caddy"
        for row in ({}, {"state": "exited"}, {"state": "running", "health": "unhealthy"}, {"state": "running", "health": "starting"}):
            with self.subTest(row=row):
                containers = copy.deepcopy(self.containers)
                containers["data"]["by_key"][key] = row
                text = metrics.render(self.integrations, containers, 1001)
                self.assertIn('homelab_app_healthy{app="caddy"} 0\n', text)
        self.containers["data"]["by_key"][key] = {"state": "running", "health": None}
        self.assertIn('homelab_app_healthy{app="caddy"} 0\n', self.render())

    def test_failed_or_stale_retained_stores_never_claim_success(self) -> None:
        for change in ({"error": "refresh failed"}, {"updated_timestamp_seconds": 600}, {"updated_timestamp_seconds": 1100}):
            with self.subTest(change=change):
                containers = copy.deepcopy(self.containers)
                containers.update(change)
                text = metrics.render(self.integrations, containers, 1001)
                self.assertIn('homelab_app_healthy{app="caddy"} 0\n', text)

    def test_empty_and_expired_cache_is_failed_and_timestamps_do_not_advance(self) -> None:
        text = metrics.render({"data": None}, {"data": None}, 1001)
        values = samples(text)
        self.assertIn('homelab_app_healthy{app="caddy"} 0\n', text)
        self.assertEqual(values['homelab_app_check_timestamp_seconds{app="caddy"}'], 0)
        expired = self.render(now=1301)
        self.assertNotIn('} 1\n', expired)
        self.assertEqual(samples(expired)['homelab_app_check_timestamp_seconds{app="caddy"}'], 1000)

    def test_render_does_not_mutate_inputs(self) -> None:
        original = copy.deepcopy((self.integrations, self.containers))
        self.render()
        self.assertEqual((self.integrations, self.containers), original)


class CollectorMetricsTests(unittest.TestCase):
    def collectors(self) -> Collectors:
        collector = Collectors(Settings.from_env({}), load_config())
        collector.jellyfin = Mock(configured=False)
        return collector

    def test_unconfigured_jellyfin_reports_no_error(self) -> None:
        collector = self.collectors()
        self.assertEqual(collector._fetch_integrations(), {"jellyfin": {"configured": False, "error": None}})

    def test_store_failure_invalidates_retained_values(self) -> None:
        collector = self.collectors()
        integrations, containers = snapshots()
        with patch("collectors.time.time", return_value=1000):
            collector.integrations.set_ok(integrations["data"])
            collector.containers.set_ok(containers["data"])
        collector.containers.set_error("failed")
        self.assertIn('homelab_app_healthy{app="caddy"} 0\n', collector.render_metrics(now=1001))
        self.assertEqual(collector.containers.snapshot()["updated_timestamp_seconds"], 1000)

    def test_metrics_handler_reads_cache_only(self) -> None:
        collector = self.collectors()
        collector._fetch_integrations = Mock(side_effect=AssertionError("scrape attempted network"))
        collector._fetch_containers = Mock(side_effect=AssertionError("scrape attempted feed read"))
        handler = object.__new__(app.Handler)
        handler.server = SimpleNamespace(collectors=collector)
        handler.path = "/metrics"
        handler.wfile = io.BytesIO()
        handler._headers = Mock()
        handler.do_GET()
        self.assertIn(b'homelab_app_healthy{app="caddy"} 0\n', handler.wfile.getvalue())
        handler._headers.assert_called_once()
        self.assertIn("text/plain; version=0.0.4", handler._headers.call_args.args[1])
        collector._fetch_integrations.assert_not_called()
        collector._fetch_containers.assert_not_called()


if __name__ == "__main__":
    unittest.main()
