---
name: homelab-ops
description: Use when working on Proxmox or VM operations, deployment, monitoring, Alertmanager notifications, host timers or overall service health.
---

## Scope and inventory

[Observability Compose](../../../stacks/observability/docker-compose.yml) declares:

| Service | Role |
|---|---|
| `gotify` | Alert delivery; private `go.1x8.me`. |
| `prometheus` | Scrapes [targets](../../../stacks/observability/prometheus/prometheus.yml) and evaluates [rules](../../../stacks/observability/prometheus/rules/homelab.yml); loopback `9091`. |
| `alertmanager`, `alertmanager-gotify-bridge` | Alertmanager (loopback `9093`) routes notifications through the bridge to Gotify. |
| `node-exporter`, `cadvisor` | Host and container metrics; cAdvisor is intentionally privileged. |
| `blackbox-exporter` | Endpoint probes; unlike container health, these test service reachability from the probe's network. |
| `dashboard` | [Home](https://hm.1x8.me) service launcher with Paris weather and optional FreshRSS headlines; `/ops` (private) keeps the service inventory, metrics, alerts and logs. Query historical series directly in Prometheus via the [SSH tunnel](../../../docs/tour/08-monitoring.md). |
| `pipeline-health` | Isolated public status API. Reads watchdog snapshots and the generated target inventory, without network access to Prometheus. |

 Host timer failure → [`notify@.service`](../../../host/notify@.service) → Gotify is separate from Prometheus → Alertmanager → bridge → Gotify. Check the journal for a missing `ALERT_URL` or delivery errors; malice backup also uses private Gotify via `OnFailure=notify@`. PVE notifications use the `gotify` endpoint at `https://go.1x8.me` with the `default-matcher` applied to all targets; the token lives in `/etc/pve/priv/notifications.cfg` (not in Git). Key chill checks: public HTTP every 15 min, backup watchdog at 48h, backup stats every 6h, textfile metrics every 5 min, weekly restic check, `homelab-firewall-neko` DOCKER-USER isolation, and weekly Docker prune without `-a`. `HypervisorSwapIn` only pages above 5 pages/s averaged over 15 min; `BackupRepositoryEmpty` allows 12 h for the first full backup of a new or rebuilt repository. Public reachability crosses into [edge](../homelab-edge/SKILL.md); backup/watchdog failures cross into [storage](../homelab-storage/SKILL.md).

See live timers in [Cockpit → Services → Timers](https://ck.1x8.me) on chill-01, or run `systemctl list-timers --all` on the host of interest. Repo-managed homelab schedules live in [`host/*.timer`](../../../host/), including `homelab-lego-renew.timer` (daily 04:30, reloads edge Caddy); it is included in `homelab-metrics` job monitoring. Backups include `/mnt/fast/personal` plus Vaultwarden/FreshRSS SQLite dumps. Blackbox probes every private vhost under `*.1x8.me`, plus the public `*.malice.biz` targets; host metrics collect WireGuard handshakes/peer counts for the VPS tunnel `wg0` and page when its handshake is stale or collection fails.

Gelato stages watched originals directly into the media libraries; there is no host import timer. See the [Jellyfin guide](../homelab-jellyfin/SKILL.md#gelato-staging-and-import).

## Before changing

- Bare `make` previews the committed application release. Review all file, image and recreation changes. The dashboard records the verified **application** revision, not the host/VPS revision. `unverified+` means a rollout has not passed verification.
- Keep `/run/homelab-dashboard` root-owned, group 54001, mode 0750. The host collector publishes isolated 0640 container/inventory/log feeds owned by group 54001; the dashboard UID/GID 54001 reads feeds, never application or secret-file mounts. The feeds are not writable by that group. Never expose the Docker socket. Logs are limited to the explicit allowlist and redacted before display. Musicbot's external manifest is required. cAdvisor collects CPU, memory, network and OOM metrics.
- Home at `/` is the launcher; monitoring, alerts and logs are at `/ops`. Home does not poll `/api/snapshot` or require Prometheus. Paris weather uses the fixed Open-Meteo request and renders `Forecast unavailable` on failure. FreshRSS headlines are opt-in via `DASHBOARD_FRESHRSS_FEED_URL` in host-only `.env` (mapped from `.env.example`), set only to an owner-authorized shared user-query RSS export at `https://r.1x8.me/i/?...` with `f=rss`, `order=DESC`, `nb=3` limited to shareable subscriptions. Leave it empty for shortcut-only; never use a master token, cookies, iframe or page scraping, and treat the full URL as a secret. The dashboard fetches it server-side without following redirects and exposes at most three validated publisher links.
- Direct daily Gotify proof, local `homelab-pipeline-check` and WAN Worker → `health.malice.biz/monitoring` → Healthchecks.io are distinct. Deploy `wrangler deploy --config cloudflare/wrangler.jsonc` to `homelab-wan-heartbeat` with the existing `HEARTBEAT_URL` secret (base ping URL), cron `*/5 * * * *`, no public route. Verify invocation logs and Healthchecks delivery; never print ping URLs. Only HTTP 200 with `ok:true` pings success. Explicit failures send `/fail` immediately; missed pings use the configured grace.
- Public `health.malice.biz`: `/live` checks reachability only, `/services` summarizes public HTTP apps excluding health itself, `/monitoring` checks the four local alert components and fresh, complete app probe data. `/` combines both plus firing alerts named `Backup.*`, not every alert. In particular, check `HomelabJobFailed` separately for failed backup runs. Healthy returns 200; degraded, critical or unknown returns 503. The five-minute watchdog samples probes at most two minutes old; snapshots expire after 15 minutes. A failed app probe does not fail the WAN heartbeat.
- Application releases generate `prometheus/public.json` from Git's `vps/sites` for Blackbox, the host public check and the host dashboard collector's public route inventory. Both use `/live` for the status host. Private HTTP targets and TCP ports remain explicit. Compare active Prometheus targets, not old samples, just after a deployment.
- Render [SMART configuration](../../../host/malice-smartd-config) on malice. Validate with `smartd -q showtests -c <candidate>` before installing and reloading `smartmontools`. `make plan SCOPE=malice` / `make malice APPROVE=<sha>` deploys `host/smartd-notify`, `host/homelab-metrics`, `host/homelab-backup-stats`, the backup-stats override and `/etc/smartd.conf`. Never prepend `DEVICESCAN`. Check completed results with `smartctl -l selftest`, not the schedule alone.

- Malice runs NUT in standalone mode: `usbhid-ups` section `cyberpower`, upsd bound to `127.0.0.1:3493`, `upsmon` primary triggers `shutdown -h +0` (PVE stops guests first). Config lives in `host/malice-nut/`; the upsd/upsmon password is generated on the host and never committed. Check with `upsc cyberpower` on malice. Forced-shutdown test: `upsmon -c fsd`; after reboot confirm with `last -x` and `journalctl -b -1 -u pve-guests -u nut-monitor`. Real battery runtime still needs one approved mains-cut test.
- Run `make check`, commit and publish the intended revision. Preview via `make plan [SCOPE=host|malice|vps]`. Apply only an authorized [target](../../../docs/tour/06-changing-things.md) with the full approval value (SHA plus plan fingerprint for apps). Host mode deploys one named unit family without starting jobs. Malice mode deploys the hypervisor scripts and SMART schedule without touching timers or data jobs. VPS mode validates Caddy and managed tables without bootstrapping. Keep SSH available. Do not mix provisioning with a rollout.
- Keep [root access and host-key guidance](../../../AGENTS.md#access-matrix); a VM stop/start can rotate the cloud-init host key. Verify against the guest agent before updating known_hosts. Keep the known-good shell and console fallback.
- Follow [deploy rollback](../../../RUNBOOK.md#deploy-rollback). Rollback is explicit and configuration-only. Check for migrations before restoring older images.

## Verify

The dashboard reads admin-only `/gelato/playback-metrics`. Query `homelab_jellyfin_requests_total`, `homelab_jellyfin_milliseconds_total` and `homelab_jellyfin_failures_total` by `stage` in Prometheus for negotiation, stream headers and provider calls. Client-reported failures and HTTP failures can overlap. These are server measurements, not time to first decoded frame.

After authorized host or monitoring changes use `systemctl status` and `systemctl list-timers` on the affected host; check the affected scrape, probe or notification output. For a missing alert follow Prometheus rule state → Alertmanager routing/grouping → bridge delivery → Gotify; for timer alerts start with the unit and `notify@` journal. Do not simulate an outage for routine changes.
