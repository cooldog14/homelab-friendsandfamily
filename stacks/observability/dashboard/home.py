"""Home launcher data: service links without gathering monitoring telemetry."""

from __future__ import annotations

import http.client
import math
import re
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ElementTree
from typing import Any

import clients
from config import DashboardConfig, Settings

WEATHER_URL = (
    "https://api.open-meteo.com/v1/forecast"
    "?latitude=48.8566&longitude=2.3522"
    "&current=temperature_2m"
    "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max"
    "&timezone=Europe%2FParis&forecast_days=1"
)
WEATHER_TIMEOUT = 3.0
FEED_HOST = "r.1x8.me"
FEED_PATH = "/i/"
FEED_TIMEOUT = 3.0
MAX_FEED_BYTES = 1024 * 1024
MAX_HEADLINES = 3
WIDGET_TTL = 900.0
FAILURE_TTL = 60.0
_DTD_OR_ENTITY = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)

DASHBOARD_ID = "observability/dashboard"
FAVORITES = (
    "media/jellyfin",
    "photos/immich-server",
    "apps/filebrowser",
    "media/jellyseerr",
    "media/navidrome",
    "docs/paperless",
)


def _link(config: DashboardConfig, service_id: str) -> dict | None:
    if service_id == DASHBOARD_ID:
        return None
    meta = config.services.get(service_id)
    if not isinstance(meta, dict) or meta.get("internal"):
        return None
    url = config.private_url(service_id) or config.public_url(service_id)
    if not url:
        return None
    return {"label": config.label(service_id), "url": url}


def service_groups(config: DashboardConfig) -> list[dict]:
    """Browser shortcuts ordered favorites first, then configured categories."""
    favorites = [
        link for service_id in FAVORITES if (link := _link(config, service_id)) is not None
    ]

    order = config.category_order()
    buckets: dict[str, dict] = {}
    for service_id in config.services:
        if service_id in FAVORITES:
            continue
        link = _link(config, service_id)
        if link is None:
            continue
        category = config.category(service_id.partition("/")[0])
        row = order.get(category)
        if isinstance(row, dict):
            label = str(row.get("label") or category)
            try:
                rank = int(row.get("order", 1000))
            except (TypeError, ValueError):
                rank = 1000
            sort = (0, rank, category)
        else:
            label = category
            sort = (1, 0, category)
        bucket = buckets.get(category)
        if bucket is None:
            bucket = {"label": label, "sort": sort, "items": []}
            buckets[category] = bucket
        bucket["items"].append((link["label"].casefold(), service_id, link))

    groups: list[dict] = []
    if favorites:
        groups.append({"label": "Favorites", "links": favorites})
    for bucket in sorted(buckets.values(), key=lambda item: item["sort"]):
        links = [
            item[2] for item in sorted(bucket["items"], key=lambda item: (item[0], item[1]))
        ]
        groups.append({"label": bucket["label"], "links": links})
    return groups


def _number(raw: Any) -> float | None:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    value = float(raw)
    return value if math.isfinite(value) else None


def parse_weather(payload: Any) -> dict | None:
    if not isinstance(payload, dict):
        return None
    current = payload.get("current")
    daily = payload.get("daily")
    if not isinstance(current, dict) or not isinstance(daily, dict):
        return None
    current_c = _number(current.get("temperature_2m"))
    highs = daily.get("temperature_2m_max")
    lows = daily.get("temperature_2m_min")
    rains = daily.get("precipitation_probability_max")
    if not isinstance(highs, list) or not isinstance(lows, list) or not isinstance(rains, list):
        return None
    if not highs or not lows or not rains:
        return None
    high_c = _number(highs[0])
    low_c = _number(lows[0])
    rain_pct = _number(rains[0])
    if current_c is None or high_c is None or low_c is None or rain_pct is None:
        return None
    if rain_pct < 0 or rain_pct > 100:
        return None
    return {
        "current_c": round(current_c),
        "high_c": round(high_c),
        "low_c": round(low_c),
        "rain_pct": round(rain_pct),
    }


def fetch_weather() -> dict | None:
    try:
        payload = clients.http_json(WEATHER_URL, timeout=WEATHER_TIMEOUT)
    except clients.ClientError:
        return None
    return parse_weather(payload)


def _valid_feed_url(raw: str) -> urllib.parse.SplitResult | None:
    if not isinstance(raw, str) or not raw:
        return None
    try:
        parsed = urllib.parse.urlsplit(raw)
        parsed.port
        hostname = parsed.hostname
    except ValueError:
        return None
    if parsed.scheme.lower() != "https":
        return None
    if parsed.netloc != FEED_HOST or hostname != FEED_HOST:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    if parsed.port is not None:
        return None
    if parsed.path != FEED_PATH:
        return None
    if not parsed.query or parsed.fragment or "#" in raw:
        return None
    return parsed


def _fetch_feed(parsed: urllib.parse.SplitResult) -> bytes:
    target = parsed.path + "?" + parsed.query
    connection = http.client.HTTPSConnection(FEED_HOST, timeout=FEED_TIMEOUT)
    try:
        connection.request(
            "GET",
            target,
            headers={
                "User-Agent": clients.USER_AGENT,
                "Accept": "application/rss+xml, application/xml;q=0.9, text/xml;q=0.8",
            },
        )
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("unexpected feed status")
        body = response.read(MAX_FEED_BYTES + 1)
        if len(body) > MAX_FEED_BYTES:
            raise ValueError("feed body too large")
        return body
    finally:
        connection.close()


def _safe_headline_link(raw: str) -> bool:
    if not raw or any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F for ch in raw):
        return False
    try:
        parsed = urllib.parse.urlsplit(raw)
        hostname = parsed.hostname
        parsed.port
    except ValueError:
        return False
    if parsed.scheme.lower() not in ("http", "https"):
        return False
    if not parsed.netloc or not hostname:
        return False
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        return False
    return hostname.lower() != FEED_HOST


def parse_feed(raw: bytes) -> list[dict] | None:
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        return None
    try:
        text = bytes(raw).decode("utf-8")
    except UnicodeDecodeError:
        return None
    if _DTD_OR_ENTITY.search(text):
        return None
    try:
        root = ElementTree.fromstring(text)
    except (ElementTree.ParseError, ValueError):
        return None
    if root.tag != "rss":
        return None
    channel = root.find("channel")
    if channel is None:
        return None
    headlines: list[dict] = []
    seen: set[str] = set()
    for item in channel.findall("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not title or not link or link in seen:
            continue
        if not _safe_headline_link(link):
            continue
        seen.add(link)
        headlines.append({"title": title, "url": link})
        if len(headlines) >= MAX_HEADLINES:
            break
    return headlines


def fetch_headlines(feed_url: str) -> list[dict] | None:
    parsed = _valid_feed_url(feed_url)
    if parsed is None:
        return None
    try:
        return parse_feed(_fetch_feed(parsed))
    except Exception:
        return None


class _CachedSource:
    """One upstream cache with its own lock; failures expire sooner than results."""

    def __init__(
        self,
        loader,
        *,
        ttl: float = WIDGET_TTL,
        failure_ttl: float = FAILURE_TTL,
        clock=time.monotonic,
    ) -> None:
        self._loader = loader
        self._ttl = ttl
        self._failure_ttl = failure_ttl
        self._clock = clock
        self._lock = threading.Lock()
        self._entry: tuple[float, object] | None = None

    def get(self):
        entry = self._entry
        if entry is not None and self._clock() < entry[0]:
            return entry[1]
        with self._lock:
            entry = self._entry
            if entry is not None and self._clock() < entry[0]:
                return entry[1]
            try:
                value = self._loader()
            except Exception:
                value = None
            duration = self._ttl if value is not None else self._failure_ttl
            self._entry = (self._clock() + duration, value)
            return value


class HomeData:
    """Per-server Home data with the service catalogue generated once."""

    def __init__(
        self,
        config: DashboardConfig,
        settings: Settings,
        *,
        weather_loader=None,
        feed_loader=None,
        clock=time.monotonic,
    ) -> None:
        self.services = service_groups(config)
        feed_url = settings.freshrss_feed_url
        self._weather = _CachedSource(weather_loader or fetch_weather, clock=clock)
        self._headlines = _CachedSource(
            feed_loader or (lambda: fetch_headlines(feed_url)), clock=clock
        )

    def weather(self) -> dict | None:
        return self._weather.get()

    def headlines(self) -> list[dict] | None:
        return self._headlines.get()
