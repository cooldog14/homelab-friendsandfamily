"""Background refresh loops.

One daemon thread per source group writes into a `Store`; the HTTP handler only
reads the last complete object. A failed refresh keeps the previous data and
records the error, so a dead integration degrades one panel instead of the page.
"""

from __future__ import annotations

import base64
import json
import re
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import clients
import parsers
import metrics
from config import DashboardConfig, Settings

DISK_MOUNTS = ("/", "/mnt/data", "/mnt/pool", "/mnt/fast", "/mnt/vault", "/mnt/backup")
NETWORK_DEVICE = "eth0"
LOG_CAPACITY = 500
CONTAINER_FEED_MAX_BYTES = 2 * 1024 * 1024
CONTAINER_FEED_MAX_AGE = 45
TITLE_TTL_SECONDS = 6 * 3600


def iso(epoch: float | None) -> str | None:
    if epoch is None:
        return None
    try:
        return datetime.fromtimestamp(float(epoch), tz=timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def _cpu_query(job: str) -> str:
    return (
        "100 * (1 - avg(rate("
        f'node_cpu_seconds_total{{job="{job}",mode="idle"}}[2m]'
        ")))"
    )


def _mem_query(job: str) -> str:
    return (
        "100 * (1 - "
        f'node_memory_MemAvailable_bytes{{job="{job}"}}'
        " / "
        f'node_memory_MemTotal_bytes{{job="{job}"}}'
        ")"
    )


def _net_query(direction: str) -> str:
    return (
        f'rate(node_network_{direction}_bytes_total'
        f'{{job="node",device="{NETWORK_DEVICE}"}}[1m])'
    )


_FS_FILTER = 'fstype!~"tmpfs|overlay|squashfs|ramfs|autofs"'


def _disk_metric(metric: str) -> str:
    return (
        f'max by (mountpoint, device) ({metric}{{job="node",{_FS_FILTER}}} '
        f'or {metric}{{job="malice",mountpoint="/mnt/vault"}})'
    )


DISK_SIZE_Q = _disk_metric("node_filesystem_size_bytes")
DISK_AVAIL_Q = _disk_metric("node_filesystem_avail_bytes")
DISK_USED_Q = f"100 * (1 - {DISK_AVAIL_Q} / {DISK_SIZE_Q})"

# cAdvisor: what each container actually uses.
CONTAINER_CPU_Q = (
    'sum by (name) (rate(container_cpu_usage_seconds_total{name!=""}[2m])) * 100'
)
CONTAINER_MEM_Q = 'sum by (name) (container_memory_working_set_bytes{name!=""})'
CONTAINER_OOM_Q = 'sum by (name) (increase(container_oom_events_total{name!=""}[24h]))'
# Restart counts are deliberately not derived here: a start-time delta cannot
# tell a crash from a recreated container, and cAdvisor's timestamp jitters by
# fractions of a second. The host collector publishes Docker's RestartCount
# for problems; the Prometheus restart-loop rule covers the rest.


class Store:
    """Last complete value for one refresh group, plus its error state."""

    def __init__(self, interval: float) -> None:
        self.interval = interval
        self._lock = threading.Lock()
        self._data: Any = None
        self._error: str | None = None
        self._updated: float | None = None

    def get(self) -> Any:
        with self._lock:
            return self._data

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "data": self._data,
                "updated_at": iso(self._updated),
                "updated_timestamp_seconds": self._updated,
                "error": self._error,
            }

    def set_ok(self, data: Any) -> None:
        with self._lock:
            self._data = data
            self._error = None
            self._updated = time.time()

    def set_error(self, message: str) -> None:
        with self._lock:
            # Previous data is deliberately kept: a stale panel with an error
            # banner beats an empty panel.
            self._error = message or "actualisation échouée"


class Refresher(threading.Thread):
    def __init__(self, name: str, store: Store, fetch: Callable[[], Any]) -> None:
        super().__init__(name=f"refresh-{name}", daemon=True)
        self.store = store
        self.fetch = fetch
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        while not self._stop.is_set():
            started = time.monotonic()
            try:
                self.store.set_ok(self.fetch())
            except Exception as exc:  # noqa: BLE001 - one group must never kill the server
                self.store.set_error(str(exc) or exc.__class__.__name__)
                print(f"dashboard: {self.name} refresh failed: {exc}", file=sys.stderr)
            elapsed = time.monotonic() - started
            self._stop.wait(max(1.0, self.store.interval - elapsed))


class LogRing:
    """De-duplicated ring of log events, newest first on read."""

    def __init__(self, capacity: int = LOG_CAPACITY) -> None:
        self.capacity = capacity
        self._lock = threading.Lock()
        self._items: list[dict] = []
        self._seen: set[tuple] = set()
        self._sequence = 0

    def add(self, events: list[dict]) -> None:
        with self._lock:
            for event in events:
                key = (event.get("service"), event.get("ts"), event.get("message"))
                if key in self._seen:
                    continue
                self._seen.add(key)
                self._sequence += 1
                stored = dict(event)
                stored["_seq"] = self._sequence
                self._items.append(stored)
            overflow = len(self._items) - self.capacity
            if overflow > 0:
                for event in self._items[:overflow]:
                    self._seen.discard(
                        (event.get("service"), event.get("ts"), event.get("message"))
                    )
                del self._items[:overflow]

    def recent(self, limit: int = 250) -> list[dict]:
        with self._lock:
            ordered = sorted(
                self._items, key=lambda item: (item.get("ts") or "", item["_seq"])
            )
            newest = ordered[-limit:][::-1]
        return [{k: v for k, v in item.items() if k != "_seq"} for item in newest]


class Collectors:
    def __init__(self, settings: Settings, config: DashboardConfig) -> None:
        self.settings = settings
        self.config = config
        self.prometheus = clients.Prometheus(settings.prometheus_url)
        self.tailscale = clients.Tailscale(settings.tailscale_socket)
        jellyfin = settings.integration("jellyfin")
        self.jellyfin = clients.Jellyfin(jellyfin.url, jellyfin.key)

        self.telemetry = Store(10)
        self.infra = Store(15)
        self.containers = Store(10)
        self.routes = Store(60)
        self.integrations = Store(60)
        self.network = Store(30)
        self.inventory = Store(60)
        self.logs = LogRing()

        self._threads: list[Refresher] = []

    # -- lifecycle -------------------------------------------------------- #

    def start(self) -> None:
        groups = (
            ("telemetry", self.telemetry, self._fetch_telemetry),
            ("infra", self.infra, self._fetch_infra),
            ("containers", self.containers, self._fetch_containers),
            ("routes", self.routes, self._fetch_routes),
            ("integrations", self.integrations, self._fetch_integrations),
            ("tailscale", self.network, self._fetch_tailscale),
            ("inventory", self.inventory, self._fetch_inventory),
        )
        for name, store, fetch in groups:
            thread = Refresher(name, store, fetch)
            thread.start()
            self._threads.append(thread)

    def stop(self) -> None:
        for thread in self._threads:
            thread.stop()

    def render_metrics(self, now: float | None = None) -> str:
        """Render cached stores only; scraping must never perform I/O."""
        return metrics.render(
            self.integrations.snapshot(), self.containers.snapshot(),
            time.time() if now is None else now,
        )

    # -- Prometheus ------------------------------------------------------- #

    def _fetch_telemetry(self) -> dict:
        prom = self.prometheus
        # This dashboard describes chill-01. The hypervisor and the VPS keep
        # their own Prometheus/Gotify alerting; they are not shown here.
        nodes = [
            {
                "name": "chill-01",
                "up": (prom.value('up{job="node"}') or 0.0) == 1.0,
                "cpu_pct": prom.value(_cpu_query("node")),
                "mem_pct": prom.value(_mem_query("node")),
                "net_rx": prom.value(_net_query("receive")),
                "net_tx": prom.value(_net_query("transmit")),
            }
        ]

        def by_mount_and_device(expression: str) -> dict[tuple, float]:
            table: dict[tuple, float] = {}
            for row in prom.query(expression):
                metric = row["metric"]
                table[(metric.get("mountpoint"), metric.get("device"))] = row["value"]
            return table

        used = by_mount_and_device(DISK_USED_Q)
        size = by_mount_and_device(DISK_SIZE_Q)
        avail = by_mount_and_device(DISK_AVAIL_Q)
        rows = [
            {
                "mountpoint": key[0],
                "device": key[1],
                "used_pct": value,
                "size_bytes": int(size.get(key) or 0),
                "avail_bytes": int(avail.get(key) or 0),
            }
            for key, value in used.items()
            if key[0] in DISK_MOUNTS
        ]
        disks = parsers.dedupe_disks(rows, DISK_MOUNTS)

        return {"nodes": nodes, "disks": disks}

    # -- Prometheus infrastructure ---------------------------------------- #

    def _fetch_infra(self) -> dict:
        prom = self.prometheus

        def index(expression: str, keys: tuple[str, ...]) -> dict[tuple, float]:
            table: dict[tuple, float] = {}
            for row in prom.query(expression):
                metric = row["metric"]
                table[tuple(metric.get(key) for key in keys)] = row["value"]
            return table

        jobs_by_metric: dict[str, dict[tuple, float]] = {}
        for row in prom.query(
            '{__name__=~"homelab_job_(timer_active|last_run_timestamp_seconds|'
            'next_run_timestamp_seconds|last_exit_code|failed|missed)",host="chill-01"}'
        ):
            metric = row["metric"]
            key = (metric.get("__name__"), metric.get("host"), metric.get("task"))
            jobs_by_metric.setdefault(key[0], {})[key[1:]] = row["value"]
        timer = jobs_by_metric.get("homelab_job_timer_active", {})
        last_run = jobs_by_metric.get("homelab_job_last_run_timestamp_seconds", {})
        next_run = jobs_by_metric.get("homelab_job_next_run_timestamp_seconds", {})
        exit_code = jobs_by_metric.get("homelab_job_last_exit_code", {})
        failed = jobs_by_metric.get("homelab_job_failed", {})
        missed = jobs_by_metric.get("homelab_job_missed", {})

        tasks = sorted(set(timer) | set(last_run) | set(next_run) | set(failed) | set(missed))
        jobs = [
            {
                "host": host,
                "task": task,
                "timer_active": timer.get((host, task)) == 1.0,
                "last_run": last_run.get((host, task)),
                "next_run": next_run.get((host, task)),
                "exit_code": exit_code.get((host, task)),
                "failed": failed.get((host, task)) == 1.0,
                "missed": missed.get((host, task)) == 1.0,
            }
            for host, task in tasks
        ]

        markers = [
            {
                "host": row["metric"].get("host"),
                "source": row["metric"].get("source"),
                "last_success": row["value"],
            }
            for row in prom.query("homelab_backup_last_success_timestamp_seconds")
        ]

        wireguard = [
            {"peer": row["metric"].get("peer"), "handshake": row["value"]}
            for row in prom.query("homelab_wireguard_latest_handshake_seconds")
        ]

        probe_map: dict[tuple, dict] = {}
        for row in prom.query(
            '{__name__=~"probe_success|probe_duration_seconds|'
            'probe_http_status_code|probe_ssl_earliest_cert_expiry",'
            'job=~"blackbox-http|blackbox-private"}'
        ):
            metric = row["metric"]
            key = (metric.get("job"), metric.get("instance"))
            probe = probe_map.setdefault(
                key, {"job": metric.get("job"), "instance": metric.get("instance")}
            )
            name = metric.get("__name__")
            if name == "probe_success":
                probe["success"] = row["value"] == 1.0
            elif name == "probe_duration_seconds":
                probe["duration"] = row["value"]
            elif name == "probe_http_status_code":
                probe["code"] = int(row["value"])
            elif name == "probe_ssl_earliest_cert_expiry":
                probe["expires_ts"] = row["value"]
        http_probes = [probe for probe in probe_map.values() if "success" in probe]

        repo_keys = ("host", "repository")
        repo_success = index("homelab_backup_stats_success", repo_keys)
        repo_size = index("homelab_backup_repo_size_bytes", repo_keys)
        repo_count = index("homelab_backup_snapshot_count", repo_keys)
        repo_latest = index("homelab_backup_latest_snapshot_timestamp_seconds", repo_keys)
        repo_latest_bytes = index("homelab_backup_latest_snapshot_bytes", repo_keys)
        repo_stamp = index("homelab_backup_stats_timestamp_seconds", repo_keys)
        repos = [
            {
                "host": host,
                "repository": repository,
                "success": repo_success.get((host, repository)) == 1.0,
                "size_bytes": int(repo_size.get((host, repository)) or 0),
                "snapshot_count": (
                    int(repo_count[(host, repository)])
                    if (host, repository) in repo_count
                    else None
                ),
                "latest_snapshot": repo_latest.get((host, repository)),
                "latest_snapshot_bytes": (
                    int(repo_latest_bytes[(host, repository)])
                    if (host, repository) in repo_latest_bytes
                    else None
                ),
                "stats_timestamp": repo_stamp.get((host, repository)),
            }
            for host, repository in sorted(
                set(repo_success) | set(repo_count) | set(repo_latest) | set(repo_stamp)
            )
        ]

        hosts_up = {
            row["metric"].get("job"): row["value"] == 1.0
            for row in prom.query('up{job="node"}')
        }

        cpu = index(CONTAINER_CPU_Q, ("name",))
        mem = index(CONTAINER_MEM_Q, ("name",))
        oom = index(CONTAINER_OOM_Q, ("name",))
        containers = {
            name[0]: {
                "cpu_pct": cpu.get(name),
                "mem_bytes": int(mem[name]) if name in mem else None,
                "oom_24h": int(oom.get(name) or 0),
            }
            for name in set(cpu) | set(mem) | set(oom)
            if name[0]
        }
        return {
            "containers": containers,
            "up": hosts_up,
            "jobs": jobs,
            "backup_markers": markers,
            "wireguard": wireguard,
            "http_probes": http_probes,
            "repos": repos,
            "prometheus_alerts": parsers.normalize_prometheus_alerts(prom.alerts()),
        }

    # -- Host container feed ---------------------------------------------- #

    def _fetch_containers(self) -> dict:
        path = Path(self.settings.container_feed)
        logs_path = path.with_name("logs.json")
        try:
            with path.open("rb") as source:
                body = source.read(CONTAINER_FEED_MAX_BYTES + 1)
        except OSError as exc:
            raise clients.ClientError(f"lecture du flux de conteneurs impossible : {exc.strerror}") from exc
        if len(body) > CONTAINER_FEED_MAX_BYTES:
            raise clients.ClientError("flux de conteneurs trop volumineux")
        try:
            feed = json.loads(body)
        except (ValueError, RecursionError) as exc:
            raise clients.ClientError("JSON du flux de conteneurs invalide") from exc
        if not isinstance(feed, dict) or type(feed.get("version")) is not int or feed["version"] != 1:
            raise clients.ClientError("flux de conteneurs non pris en charge")
        stamp = feed.get("collected_at")
        now = time.time()
        if type(stamp) not in (int, float) or not now - CONTAINER_FEED_MAX_AGE <= stamp <= now:
            raise clients.ClientError("horodatage du flux de conteneurs périmé ou invalide")
        rows = feed.get("containers")
        logs = feed.get("logs")
        if not isinstance(rows, list) or not isinstance(logs, dict):
            raise clients.ClientError("contenu du flux de conteneurs invalide")
        # Root-only source, parsed in memory and stripped of configured keys.
        try:
            raw_logs = logs_path.read_bytes()
            if len(raw_logs) > CONTAINER_FEED_MAX_BYTES:
                raise clients.ClientError("flux de journaux trop volumineux")
            other = json.loads(raw_logs)
            if other.get("collected_at") != stamp or not isinstance(other.get("logs"), dict):
                raise ValueError("flux de journaux incohérent")
            logs = other["logs"]
        except (OSError, ValueError, AttributeError) as exc:
            raise clients.ClientError("lecture du flux de journaux impossible") from exc
        by_key = {}
        for row in rows:
            if not isinstance(row, dict) or not all(
                isinstance(row.get(field), str) and row[field]
                for field in ("name", "stack", "service", "state")
            ):
                raise clients.ClientError("ligne invalide dans le flux de conteneurs")
            if (
                row.get("health") not in (None, "healthy", "unhealthy", "starting")
                or type(row.get("created")) is not int
                or not isinstance(row.get("image_id"), str)
            ):
                raise clients.ClientError("état invalide dans le flux de conteneurs")
            by_key.setdefault(f"{row['stack']}/{row['service']}", row)

        secrets = self.settings.secrets
        events = []
        for key, encoded in logs.items():
            if key not in by_key or not isinstance(encoded, str):
                raise clients.ClientError("extrait de journal invalide dans le flux de conteneurs")
            try:
                raw = base64.b64decode(encoded, validate=True)
            except ValueError as exc:
                raise clients.ClientError("encodage de journal invalide dans le flux de conteneurs") from exc
            events.extend(parsers.parse_docker_logs(raw, by_key[key]["service"], secrets))
        self.logs.add(events)
        return {"containers": rows, "by_key": by_key}

    # -- Caddy routes ----------------------------------------------------- #

    def _inventory_section(self, section: str) -> dict:
        path = Path(self.settings.container_feed).with_name("inventory.json")
        data = json.loads(path.read_bytes())
        if not time.time() - 120 <= data["collected_at"] <= time.time():
            raise clients.ClientError("inventaire de l'hôte périmé")
        return data[section]

    def _fetch_routes(self) -> dict:
        return self._inventory_section("routes")

    # -- Integrations ----------------------------------------------------- #

    def _fetch_integrations(self) -> dict:
        jellyfin = self.jellyfin
        if not jellyfin.configured:
            return {"jellyfin": {"configured": False, "error": None}}
        entry: dict = {"configured": True, "error": None}
        errors: list[str] = []
        for key, label, call in (
            ("session_payload", "sessions", jellyfin.sessions),
            ("info_payload", "infos", jellyfin.system_info),
            ("recent_payload", "récents", jellyfin.recent),
            ("playback_metrics", "lecture", jellyfin.playback_metrics),
        ):
            try:
                entry[key] = call()
            except clients.ClientError as exc:
                errors.append(f"{label}: {exc}")
        if errors:
            entry["error"] = "; ".join(errors)
        return {"jellyfin": entry}

    # -- Tailscale -------------------------------------------------------- #

    def _fetch_tailscale(self) -> dict:
        status = self.tailscale.status()
        self_info = status.get("Self") or {}
        peers = []
        for peer in (status.get("Peer") or {}).values():
            if not isinstance(peer, dict):
                continue
            addresses = peer.get("TailscaleIPs") or []
            peers.append(
                {
                    "id": peer.get("ID"),
                    "name": peer.get("HostName") or peer.get("DNSName"),
                    "dns_name": peer.get("DNSName"),
                    "ip": addresses[0] if addresses else None,
                    "os": peer.get("OS"),
                    "online": bool(peer.get("Online")),
                    "direct": bool(peer.get("CurAddr")),
                    "relay": peer.get("Relay"),
                    "last_seen": peer.get("LastSeen"),
                    "tx_bytes": peer.get("TxBytes"),
                    "rx_bytes": peer.get("RxBytes"),
                }
            )
        peers.sort(key=lambda row: (not row["online"], (row["name"] or "").lower()))
        self_addresses = self_info.get("TailscaleIPs") or []
        return {
            "available": True,
            "error": None,
            "self": {
                "name": self_info.get("HostName"),
                "dns_name": self_info.get("DNSName"),
                "ip": self_addresses[0] if self_addresses else None,
                "online": bool(self_info.get("Online")),
                "os": self_info.get("OS"),
            },
            "peers": peers,
        }

    # -- Inventory and deployed git state --------------------------------- #

    def _fetch_inventory(self) -> dict:
        return self._inventory_section("inventory")
