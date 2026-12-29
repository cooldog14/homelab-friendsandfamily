"""Outbound read-only clients.

Every call is timeout-bounded and raises `ClientError`; the collectors keep the
previous snapshot and surface the error instead of retrying inline. Nothing here
accepts a URL or path from a browser request.
"""

from __future__ import annotations

import http.client
import json
import math
import time
import socket
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

USER_AGENT = "homelab-dashboard/1"


class ClientError(RuntimeError):
    """A source could not be read now."""


def _decode(body: bytes) -> Any:
    try:
        return json.loads(body.decode("utf-8", "replace") or "null")
    except json.JSONDecodeError as exc:
        raise ClientError("JSON invalide depuis l'amont") from exc


def http_json(
    url: str,
    headers: dict[str, str] | None = None,
    timeout: float = 8.0,
) -> Any:
    """GET a JSON document. The API key travels in a header, never a query."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, **(headers or {})},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(8 * 1024 * 1024)
    except urllib.error.HTTPError as exc:
        raise ClientError(f"HTTP {exc.code}") from exc
    except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:
        raise ClientError(str(getattr(exc, "reason", exc))) from exc
    return _decode(body)


def _finite(raw: Any) -> float | None:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _iso(epoch: float | None) -> str | None:
    if epoch is None:
        return None
    try:
        return datetime.fromtimestamp(float(epoch), tz=timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


class Prometheus:
    def __init__(self, base_url: str, timeout: float = 8.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _api(self, path: str, params: dict[str, str]) -> Any:
        url = f"{self.base_url}{path}?{urllib.parse.urlencode(params)}"
        payload = http_json(url, timeout=self.timeout)
        if not isinstance(payload, dict) or payload.get("status") != "success":
            raise ClientError(f"prometheus: {payload.get('error') if isinstance(payload, dict) else 'réponse invalide'}")
        return payload.get("data") or {}

    def query(self, expression: str) -> list[dict]:
        data = self._api("/api/v1/query", {"query": expression})
        rows: list[dict] = []
        for series in data.get("result") or []:
            values = series.get("value") or [None, None]
            value = _finite(values[1] if len(values) > 1 else None)
            if value is None:
                continue
            rows.append(
                {
                    "metric": dict(series.get("metric") or {}),
                    "value": value,
                    "ts": _finite(values[0]),
                }
            )
        return rows

    def value(self, expression: str) -> float | None:
        rows = self.query(expression)
        return rows[0]["value"] if rows else None

    def alerts(self) -> list[dict]:
        """Alertmanager's view of Prometheus rules: firing and pending."""
        data = self._api("/api/v1/alerts", {})
        rows = data.get("alerts")
        if not isinstance(rows, list):
            raise ClientError("prometheus: charge utile d'alertes inattendue")
        return [row for row in rows if isinstance(row, dict)]


class _UnixConnection(http.client.HTTPConnection):
    def __init__(self, socket_path: str, timeout: float = 8.0) -> None:
        super().__init__("localhost", timeout=timeout)
        self._socket_path = socket_path

    def connect(self) -> None:
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        try:
            sock.connect(self._socket_path)
        except OSError:
            sock.close()
            raise
        self.sock = sock


class _UnixClient:
    def __init__(self, socket_path: str, host_header: str, timeout: float = 8.0) -> None:
        self.socket_path = socket_path
        self.host_header = host_header
        self.timeout = timeout

    def _call(
        self,
        method: str,
        path: str,
        extra_headers: dict[str, str] | None = None,
        limit: int = 16 * 1024 * 1024,
    ) -> bytes:
        connection = _UnixConnection(self.socket_path, self.timeout)
        try:
            connection.request(
                method,
                path,
                headers={"Host": self.host_header, "User-Agent": USER_AGENT, **(extra_headers or {})},
            )
            response = connection.getresponse()
            body = response.read(limit)
            status = response.status
        except (OSError, http.client.HTTPException) as exc:
            raise ClientError(f"{self.socket_path}: {exc}") from exc
        finally:
            connection.close()
        if status != 200:
            raise ClientError(f"HTTP {status} from {self.socket_path}")
        return body


class Tailscale(_UnixClient):
    """Tailscale LocalAPI. Status and ping only."""

    def __init__(self, socket_path: str = "/var/run/tailscale/tailscaled.sock", timeout: float = 6.0) -> None:
        super().__init__(socket_path, "local-tailscaled.sock", timeout)

    def status(self) -> dict:
        payload = _decode(self._call("GET", "/localapi/v0/status"))
        if not isinstance(payload, dict):
            raise ClientError("tailscale: charge utile de statut inattendue")
        return payload

    def ping(self, ip: str) -> dict:
        query = urllib.parse.urlencode({"ip": ip, "type": "disco"})
        payload = _decode(
            self._call("POST", f"/localapi/v0/ping?{query}", limit=64 * 1024)
        )
        if not isinstance(payload, dict):
            raise ClientError("tailscale: charge utile de ping inattendue")
        return payload


class Jellyfin:
    def __init__(self, url: str, key: str, timeout: float = 8.0) -> None:
        self.url = url.rstrip("/")
        self.key = key
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return bool(self.url and self.key)

    def _get(self, path: str) -> Any:
        return http_json(
            f"{self.url}{path}",
            headers={
                "Authorization": f'MediaBrowser Token="{self.key}"',
                "Accept": "application/json",
            },
            timeout=self.timeout,
        )

    def sessions(self) -> Any:
        return self._get("/Sessions")

    def system_info(self) -> Any:
        return self._get("/System/Info")

    def playback_metrics(self) -> Any:
        return self._get("/gelato/playback-metrics")

    def recent(self, limit: int = 12) -> Any:
        query = urllib.parse.urlencode(
            {
                "SortBy": "DateCreated",
                "SortOrder": "Descending",
                "IncludeItemTypes": "Movie,Episode",
                "Recursive": "true",
                "Limit": limit,
                "Fields": "DateCreated,SeriesName,ProductionYear",
            }
        )
        return self._get(f"/Items?{query}")


