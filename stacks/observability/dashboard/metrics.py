"""Pure Prometheus rendering of cached dashboard observations; no I/O.

render(integrations, containers, now) accepts two Store.snapshot() dictionaries:
  {"data": ..., "error": str | None, "updated_timestamp_seconds": epoch | None}
Integrations data is keyed by app. Containers data has by_key["edge/caddy"]
with state and health. Caddy requires Docker healthy; both stores must be
<=300s old. Store errors invalidate retained data immediately. Timestamp
samples describe observations, never scrape time; an unobserved check is 0.

Metric contract: app_healthy/check_timestamp_seconds cover APPS (Caddy only);
jellyfin_* expose fresh numeric playback counters. All names have the
homelab_ prefix. No user/library metadata is rendered.
"""

from __future__ import annotations

import math
from typing import Any

APPS = ("caddy",)
MAX_AGE_SECONDS = 300


def _epoch(value: Any) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        return 0.0
    return float(value)


def _fresh(stamp: float, now: float) -> bool:
    return stamp > 0 and 0 <= now - stamp <= MAX_AGE_SECONDS


def _store_fresh(store: dict, now: float) -> bool:
    return not store.get("error") and _fresh(_epoch(store.get("updated_timestamp_seconds")), now)


def _label(value: Any) -> str:
    return str(value).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def render(integrations: dict, containers: dict, now: float) -> str:
    """Render cached snapshots at an explicit time; safe to call on every scrape."""
    entries = integrations.get("data") or {}
    by_key = (containers.get("data") or {}).get("by_key") or {}
    integration_fresh = _store_fresh(integrations, now)
    docker_fresh = _store_fresh(containers, now)
    docker_stamp = _epoch(containers.get("updated_timestamp_seconds"))
    samples: list[str] = []

    def emit(name: str, value: float | int, app: str) -> None:
        samples.append(f'homelab_{name}{{app="{_label(app)}"}} {value}')

    playback = (entries.get("jellyfin") or {}).get("playback_metrics")
    if integration_fresh and isinstance(playback, dict):
        for stage in ("audio", "video", "hls", "playback_info", "aiostreams", "deezer", "itunes", "jellyfiesta", "client"):
            row = playback.get(stage)
            if not isinstance(row, dict):
                continue
            for field in ("requests", "failures", "milliseconds"):
                value = row.get(field)
                if type(value) is int and 0 <= value <= 2**63 - 1:
                    samples.append(f'homelab_jellyfin_{field}_total{{stage="{stage}"}} {value}')

    for app in APPS:
        container = by_key.get("edge/caddy") or {}
        container_ok = (
            docker_fresh and container.get("state") == "running"
            and container.get("health") == "healthy"
        )
        stamp = docker_stamp
        healthy = bool(container_ok and _fresh(stamp, now))
        emit("app_healthy", int(healthy), app)
        emit("app_check_timestamp_seconds", stamp, app)
    return "\n".join(samples) + "\n"
