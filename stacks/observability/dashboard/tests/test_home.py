"""Home launcher: service links, widgets, feed safety and caching."""

from __future__ import annotations

import http.client
import json
import socket
import threading
import time
import unittest
from unittest.mock import patch

import app
import home
from collectors import Collectors
from config import Settings, load_config

SENTINEL = "fixture-secret-sentinel"
FEED_URL = f"https://r.1x8.me/i/?a=rss&token={SENTINEL}&f=rss&order=DESC&nb=3"
WEATHER_PAYLOAD = {
    "current": {"temperature_2m": 10.2},
    "daily": {
        "temperature_2m_max": [11.4],
        "temperature_2m_min": [6.6],
        "precipitation_probability_max": [0],
    },
}
WEATHER = {"current_c": 10, "high_c": 11, "low_c": 7, "rain_pct": 0}
HEADLINES = [
    {"title": "First", "url": "https://news.example/a"},
    {"title": "Second", "url": "https://news.example/b"},
    {"title": "Third", "url": "https://news.example/c"},
]
FIXTURE_FEED = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
<channel>
  <title>Channel</title>
  <link>https://r.1x8.me/i/?token={SENTINEL}</link>
  <atom:link rel="self" href="https://r.1x8.me/i/?token={SENTINEL}" />
  <item><title>First</title><link>https://news.example/a</link><description>SECRET-DESC</description></item>
  <item><title>Duplicate</title><link>https://news.example/a</link></item>
  <item><title>No title link</title></item>
  <item><title>Credentials</title><link>https://user:pw@news.example/b</link></item>
  <item><title>Self</title><link>https://r.1x8.me/i/?token={SENTINEL}</link></item>
  <item><title>Script</title><link>javascript:alert(1)</link></item>
  <item><title>Second</title><link>https://news.example/b</link></item>
  <item><title>Third</title><link>https://news.example/c</link></item>
  <item><title>Fourth</title><link>https://news.example/d</link></item>
</channel>
</rss>""".encode("utf-8")
EMPTY_FEED = b'<rss version="2.0"><channel></channel></rss>'


class FakeResponse:
    def __init__(self, status: int, body: bytes) -> None:
        self.status = status
        self._body = body

    def read(self, amount: int = -1) -> bytes:
        if amount is None or amount < 0:
            return self._body
        return self._body[:amount]


class FakeConnection:
    def __init__(self, transport: "FakeTransport", host: str, timeout: float | None) -> None:
        self.transport = transport
        self.host = host
        self.timeout = timeout
        self.target = None
        self.closed = False

    def request(self, method: str, target: str, headers=None) -> None:
        self.method = method
        self.target = target
        self.headers = headers

    def getresponse(self) -> FakeResponse:
        return FakeResponse(self.transport.status, self.transport.body)

    def close(self) -> None:
        self.closed = True


class FakeTransport:
    def __init__(self, status: int = 200, body: bytes = b"") -> None:
        self.status = status
        self.body = body
        self.instances: list[FakeConnection] = []

    def connection(self, host: str, timeout: float | None = None) -> FakeConnection:
        connection = FakeConnection(self, host, timeout)
        self.instances.append(connection)
        return connection


class HomeTests(unittest.TestCase):
    def serve(self, *, weather_loader=None, feed_loader=None, feed_url: str = "", clock=None):
        config = load_config()
        env = {"DASHBOARD_FRESHRSS_FEED_URL": feed_url} if feed_url else {}
        settings = Settings.from_env(env)
        kwargs = {"weather_loader": weather_loader, "feed_loader": feed_loader}
        if clock is not None:
            kwargs["clock"] = clock
        home_data = home.HomeData(config, settings, **kwargs)
        collectors = Collectors(settings, config)
        server = app.DashboardServer(("127.0.0.1", 0), collectors, settings, home_data=home_data)
        thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        thread.start()

        def stop() -> None:
            server.shutdown()
            server.server_close()
            thread.join(2)

        self.addCleanup(stop)
        return server

    def request(self, server, path: str):
        connection = http.client.HTTPConnection(*server.server_address, timeout=3)
        try:
            connection.request("GET", path)
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def get_json(self, server, path: str):
        status, body = self.request(server, path)
        self.assertEqual(status, 200)
        return json.loads(body)

    def test_service_groups_from_real_config(self):
        groups = home.service_groups(load_config())
        self.assertEqual(
            [group["label"] for group in groups],
            [
                "Media",
                "Photos",
                "Documents",
                "Files & Apps",
                "Communications",
                "Observability",
            ],
        )
        all_links = [link for group in groups for link in group["links"]]
        by_label = {link["label"]: link["url"] for link in all_links}
        self.assertEqual(by_label["Jellyfin"], "https://jellyfin.1x8.me")
        self.assertEqual(by_label["AudioMuse"], "https://audiomuse.1x8.me")
        self.assertEqual(by_label["Requests"], "https://requests.malice.biz")
        self.assertEqual(by_label["Files"], "https://files.1x8.me")
        self.assertEqual(by_label["Notes"], "https://notes.1x8.me")
        self.assertEqual(by_label["Vaultwarden"], "https://v.1x8.me")
        self.assertEqual(by_label["FreshRSS"], "https://r.1x8.me")
        self.assertEqual(by_label["Syncthing"], "https://s.1x8.me")
        urls = [link["url"] for link in all_links]
        self.assertEqual(len(urls), len(set(urls)))
        labels = [link["label"] for link in all_links]
        for service in ("Jellyfin", "Immich", "Files", "Requests"):
            self.assertEqual(labels.count(service), 1, service)
        self.assertFalse(any("home.h.malice.biz" in url or "home.1x8.me" in url for url in urls))
        self.assertFalse(any("192.168.1.200" in url for url in urls))
        for absent in ("Home", "Prometheus", "cAdvisor", "Mumble", "Minecraft", "Paperless", "Family files", "Upload drop"):
            self.assertNotIn(absent, labels)
        for group in groups:
            self.assertTrue(group["links"], group["label"])
        self.assertEqual(
            [link["label"] for link in groups[0]["links"]],
            [
                "AudioMuse",
                "Bazarr",
                "Codetta",
                "Jellyfin",
                "Prowlarr",
                "qBittorrent",
                "Radarr",
                "Requests",
                "slskd",
                "Sonarr",
                "SuggestArr",
                "Suwayomi",
            ],
        )
        self.assertEqual([link["label"] for link in groups[1]["links"]], ["Immich"])
        self.assertEqual(
            [link["label"] for link in groups[2]["links"]],
            ["Stirling PDF"],
        )
        self.assertEqual(
            [link["label"] for link in groups[3]["links"]],
            ["Files", "FreshRSS", "Notes", "Syncthing", "Vaultwarden"],
        )

    def test_home_endpoints_do_not_need_monitoring_snapshot(self):
        server = self.serve(
            weather_loader=lambda: dict(WEATHER),
            feed_loader=lambda: list(HEADLINES),
        )
        with patch.object(app.snapshot_module, "build_snapshot") as snapshot:
            services = self.get_json(server, "/api/home/services")
            weather = self.get_json(server, "/api/home/weather")
            headlines = self.get_json(server, "/api/home/headlines")
        snapshot.assert_not_called()
        self.assertEqual(services, {"groups": home.service_groups(load_config())})
        self.assertEqual(weather, {"weather": WEATHER})
        self.assertEqual(headlines, {"headlines": HEADLINES})

    def test_home_and_ops_pages_and_health(self):
        server = self.serve()
        status, body = self.request(server, "/")
        self.assertEqual(status, 200)
        page = body.decode("utf-8")
        self.assertIn("<h1>Home</h1>", page)
        self.assertIn("Find a service", page)
        self.assertIn('href="/ops"', page)
        self.assertIn("Paris weather", page)
        self.assertIn("Reading", page)
        self.assertIn("https://r.1x8.me/", page)
        self.assertIn("https://open-meteo.com/", page)
        self.assertNotIn("/static/app.js", page)
        self.assertNotIn("/api/snapshot", page)

        for path in ("/ops", "/ops/"):
            status, body = self.request(server, path)
            self.assertEqual(status, 200)
            ops = body.decode("utf-8")
            self.assertIn("id=\"alerts\"", ops)
            self.assertIn("id=\"logs\"", ops)
            self.assertIn('href="/">Home</a>', ops)
            self.assertIn("/static/app.js", ops)
            self.assertNotIn("/static/home.js", ops)

        status, body = self.request(server, "/static/home.js")
        self.assertEqual(status, 200)
        script = body.decode("utf-8")
        self.assertIn("/api/home/services", script)
        self.assertIn("/api/home/weather", script)
        self.assertIn("/api/home/headlines", script)
        self.assertNotIn("/api/snapshot", script)
        self.assertIn("location.replace('/ops#'", script)

        health = self.get_json(server, "/api/health")
        self.assertIs(health["ok"], True)

    def test_weather_loader_and_missing_daily_field(self):
        self.assertEqual(home.parse_weather(WEATHER_PAYLOAD), WEATHER)
        missing = {
            "current": {"temperature_2m": 10.2},
            "daily": {
                "temperature_2m_max": [11.4],
                "temperature_2m_min": [6.6],
            },
        }
        self.assertIsNone(home.parse_weather(missing))
        self.assertIsNone(
            home.parse_weather(
                {
                    "current": {"temperature_2m": 10.2},
                    "daily": {
                        "temperature_2m_max": [11.4],
                        "temperature_2m_min": [6.6],
                        "precipitation_probability_max": [101],
                    },
                }
            )
        )
        with patch.object(home.clients, "http_json", return_value=WEATHER_PAYLOAD) as http_json:
            self.assertEqual(home.fetch_weather(), WEATHER)
        http_json.assert_called_once_with(home.WEATHER_URL, timeout=3.0)

        server = self.serve(weather_loader=lambda: home.parse_weather(WEATHER_PAYLOAD))
        self.assertEqual(self.get_json(server, "/api/home/weather"), {"weather": WEATHER})

        failed = self.serve(weather_loader=lambda: home.parse_weather(missing))
        self.assertEqual(self.get_json(failed, "/api/home/weather"), {"weather": None})

    def test_feed_fixture_limits_and_never_leaks_sentinel(self):
        self.assertEqual(home.parse_feed(FIXTURE_FEED), HEADLINES)
        self.assertNotIn(SENTINEL, json.dumps(HEADLINES))

        transport = FakeTransport(body=FIXTURE_FEED)
        with patch.object(home.http.client, "HTTPSConnection", transport.connection):
            fetched = home.fetch_headlines(FEED_URL)
        self.assertEqual(fetched, HEADLINES)
        self.assertEqual(len(transport.instances), 1)
        connection = transport.instances[0]
        self.assertEqual(connection.host, "r.1x8.me")
        self.assertEqual(connection.timeout, 3.0)
        self.assertTrue(connection.target.startswith("/i/?"))
        self.assertTrue(connection.closed)

        server = self.serve(feed_url=FEED_URL, feed_loader=lambda: home.parse_feed(FIXTURE_FEED))
        status, body = self.request(server, "/api/home/headlines")
        self.assertEqual(status, 200)
        self.assertNotIn(SENTINEL.encode(), body)
        self.assertNotIn(b"SECRET-DESC", body)
        self.assertEqual(json.loads(body), {"headlines": HEADLINES})

    def test_feed_url_validation_and_failure_modes(self):
        transport = FakeTransport(body=FIXTURE_FEED)
        invalid_urls = [
            "",
            "http://r.1x8.me/i/?x=1",
            f"https://user:pass@r.1x8.me/i/?x={SENTINEL}",
            "https://r.1x8.me:443/i/?x=1",
            "https://r.1x8.me/i?x=1",
            "https://r.1x8.me/i/?",
            "https://r.1x8.me/i/?x=1#frag",
            "https://r.1x8.me/other/?x=1",
            "https://evil.example/i/?x=1",
        ]
        with patch.object(home.http.client, "HTTPSConnection", transport.connection):
            for url in invalid_urls:
                self.assertIsNone(home.fetch_headlines(url), url)
            self.assertEqual(transport.instances, [])

        with patch.object(home.http.client, "HTTPSConnection", transport.connection):
            server = self.serve(feed_url="https://evil.example/i/?x=1")
            self.assertEqual(self.get_json(server, "/api/home/headlines"), {"headlines": None})
            self.assertEqual(transport.instances, [])

        self.assertEqual(home.parse_feed(EMPTY_FEED), [])
        server = self.serve(feed_url=FEED_URL, feed_loader=lambda: home.parse_feed(EMPTY_FEED))
        self.assertEqual(self.get_json(server, "/api/home/headlines"), {"headlines": []})

        for bad in (
            b"",
            b"<html></html>",
            b'<rss version="2.0"><channel>',
            b"<!DOCTYPE rss [<!ENTITY xxe SYSTEM \"file:///etc/passwd\">]><rss version=\"2.0\"><channel/></rss>",
            b"<!ENTITY foo \"bar\"><rss/>",
            b"<feed><entry/></feed>",
            b"\xff\xfe<rss/>",
        ):
            self.assertIsNone(home.parse_feed(bad), bad)

        cases = [
            FakeTransport(status=200, body=b""),
            FakeTransport(status=200, body=b"x" * (home.MAX_FEED_BYTES + 1)),
            FakeTransport(status=200, body=b'<!DOCTYPE rss><rss version="2.0"><channel/></rss>'),
            FakeTransport(status=302, body=FIXTURE_FEED),
            FakeTransport(status=500, body=FIXTURE_FEED),
        ]
        for fake in cases:
            with patch.object(home.http.client, "HTTPSConnection", fake.connection):
                self.assertIsNone(home.fetch_headlines(FEED_URL))
            self.assertEqual(len(fake.instances), 1)

    def test_widget_cache_isolated_and_expires(self):
        now = [0.0]
        weather_calls = [0]
        feed_calls = [0]

        def weather_loader():
            weather_calls[0] += 1
            return dict(WEATHER)

        def feed_loader():
            feed_calls[0] += 1
            return list(HEADLINES)

        server = self.serve(
            weather_loader=weather_loader,
            feed_loader=feed_loader,
            clock=lambda: now[0],
        )
        for _ in range(2):
            self.assertEqual(self.get_json(server, "/api/home/weather"), {"weather": WEATHER})
            self.assertEqual(self.get_json(server, "/api/home/headlines"), {"headlines": HEADLINES})
        self.assertEqual((weather_calls[0], feed_calls[0]), (1, 1))

        now[0] = 899.9
        self.assertEqual(self.get_json(server, "/api/home/weather"), {"weather": WEATHER})
        self.assertEqual(self.get_json(server, "/api/home/headlines"), {"headlines": HEADLINES})
        self.assertEqual((weather_calls[0], feed_calls[0]), (1, 1))

        now[0] = 900.1
        self.assertEqual(self.get_json(server, "/api/home/weather"), {"weather": WEATHER})
        self.assertEqual(self.get_json(server, "/api/home/headlines"), {"headlines": HEADLINES})
        self.assertEqual((weather_calls[0], feed_calls[0]), (2, 2))

        # A failing source is cached for 60 s, not 15 minutes, and does not break the other.
        failures = {"weather": 0, "feed": 0}

        def broken_weather():
            failures["weather"] += 1
            raise RuntimeError("weather down")

        def broken_feed():
            failures["feed"] += 1
            return None

        failing = self.serve(
            weather_loader=broken_weather,
            feed_loader=broken_feed,
            clock=lambda: now[0],
        )
        now[0] = 0.0
        self.assertEqual(self.get_json(failing, "/api/home/weather"), {"weather": None})
        self.assertEqual(self.get_json(failing, "/api/home/headlines"), {"headlines": None})
        self.assertEqual(self.get_json(failing, "/api/home/services")["groups"][0]["label"], "Media")
        self.assertEqual(failures, {"weather": 1, "feed": 1})

        now[0] = 59.9
        self.assertEqual(self.get_json(failing, "/api/home/weather"), {"weather": None})
        self.assertEqual(self.get_json(failing, "/api/home/headlines"), {"headlines": None})
        self.assertEqual(failures, {"weather": 1, "feed": 1})

        now[0] = 60.1
        self.assertEqual(self.get_json(failing, "/api/home/weather"), {"weather": None})
        self.assertEqual(self.get_json(failing, "/api/home/headlines"), {"headlines": None})
        self.assertEqual(failures, {"weather": 2, "feed": 2})

    def test_head_omits_bodies_and_oversized_post_closes(self):
        server = self.serve()
        self.assertEqual(app.Handler.timeout, 10)
        for path in ("/api/health", "/metrics", "/static/styles.css"):
            with self.subTest(path=path):
                conn = http.client.HTTPConnection(*server.server_address, timeout=3)
                try:
                    conn.request("GET", path)
                    response = conn.getresponse()
                    body = response.read()
                    status = response.status
                    length = response.getheader("Content-Length")
                finally:
                    conn.close()
                conn = http.client.HTTPConnection(*server.server_address, timeout=3)
                try:
                    conn.request("HEAD", path)
                    head = conn.getresponse()
                    self.assertEqual(head.status, status)
                    self.assertEqual(head.getheader("Content-Length"), length)
                    self.assertEqual(head.read(), b"")
                    self.assertEqual(int(length), len(body))
                finally:
                    conn.close()
        conn = http.client.HTTPConnection(*server.server_address, timeout=3)
        try:
            conn.request("POST", "/api/tailscale/ping", body=b"x" * (app.MAX_BODY + 1),
                         headers={"Content-Type": "application/json"})
            response = conn.getresponse()
            self.assertEqual(response.status, 413)
            self.assertEqual(response.getheader("Connection"), "close")
            self.assertTrue(response.will_close)
            response.read()
        finally:
            conn.close()
        # Unread oversized bytes and a pipelined request must not produce a second response.
        with socket.create_connection(server.server_address, timeout=3) as sock:
            sock.sendall(
                b"POST /api/tailscale/ping HTTP/1.1\r\nHost: localhost\r\nContent-Length: 5000\r\n\r\n"
                + b"x" * 5000
                + b"GET /api/health HTTP/1.1\r\nHost: localhost\r\n\r\n"
            )
            raw = b""
            while chunk := sock.recv(4096):
                raw += chunk
        self.assertIn(b" 413 ", raw)
        self.assertEqual(raw.count(b"HTTP/1.1 "), 1)

    def test_concurrent_weather_misses_coalesce_without_blocking_headlines(self):
        started = threading.Event()
        release = threading.Event()
        counts = {"weather": 0, "feed": 0}

        def slow_weather():
            counts["weather"] += 1
            started.set()
            release.wait(2)
            return dict(WEATHER)

        def quick_feed():
            counts["feed"] += 1
            return list(HEADLINES)

        config = load_config()
        data = home.HomeData(
            config,
            Settings.from_env({}),
            weather_loader=slow_weather,
            feed_loader=quick_feed,
        )
        results = []
        first = threading.Thread(target=lambda: results.append(data.weather()))
        first.start()
        self.assertTrue(started.wait(1))
        self.assertEqual(data.headlines(), HEADLINES)
        second = threading.Thread(target=lambda: results.append(data.weather()))
        second.start()
        time.sleep(0.05)
        release.set()
        first.join(2)
        second.join(2)
        self.assertEqual(results, [WEATHER, WEATHER])
        self.assertEqual(counts, {"weather": 1, "feed": 1})


if __name__ == "__main__":
    unittest.main()
