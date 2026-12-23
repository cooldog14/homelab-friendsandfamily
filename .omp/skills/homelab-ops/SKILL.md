---
name: homelab-ops
description: Use when working on Proxmox or VM operations, deployment, monitoring, Alertmanager notifications, host timers or overall service health.
---

## Scope and inventory

[Observability Compose](../../../stacks/observability/docker-compose.yml) declares:

| Service | Role |
|---|---|
| `gotify` | Alert delivery; private `gotify.h.malice.biz`. |
| `prometheus` | Scrapes [targets](../../../stacks/observability/prometheus/prometheus.yml) and evaluates [rules](../../../stacks/observability/prometheus/rules/homelab.yml); loopback `9091`. |
| `alertmanager`, `alertmanager-gotify-bridge` | Alertmanager (loopback `9093`) routes notifications through the bridge to Gotify. |
| `node-exporter`, `cadvisor` | Host and container metrics; cAdvisor is intentionally privileged. |
| `blackbox-exporter` | Endpoint probes; unlike container health, these test service reachability from the probe's network. |
| `dashboard`, `grafana` | Private `home.h.malice.biz` and `grafana.h.malice.biz`. |

Host timer failure → [`notify@.service`](../../../host/notify@.service) → Gotify is separate from Prometheus → Alertmanager → bridge → Gotify. Check the journal for a missing `ALERT_URL` or delivery errors; malice backup also uses private Gotify via `OnFailure=notify@`. There is no PVE notification target recorded. Key chill checks: public-check every 15 min (including retired-host rejection), backup watchdog at 48h, backup stats every 6h, textfile metrics every 5 min, weekly restic check, Neko DOCKER-USER isolation, and weekly Docker prune without `-a` to retain images of stopped containers. Public reachability crosses into [edge](../homelab-edge/SKILL.md); backup/watchdog failures cross into [storage](../homelab-storage/SKILL.md).

See live timers in [Cockpit → Services → Timers](https://cockpit.h.malice.biz) on chill-01, or run `systemctl list-timers --all` on the host of interest. Repo-managed homelab schedules live in [`host/*.timer`](../../../host/), including the Tuesday Minecraft restart.

`homelab-gelato-import.timer` runs daily at 06:30 Europe/Paris. For staging ownership and import preview see the [Jellyfin guide](../homelab-jellyfin/SKILL.md#gelato-staging-and-import).

## Before changing

- Bare `make` previews the committed application release. Review all file, image and recreation changes. The dashboard records the verified **application** revision, not the host/VPS revision. `unverified+` means a rollout has not passed verification.
- Keep `/run/homelab-dashboard` root-owned, group 54001, mode 0750. The host collector publishes isolated 0640 container/inventory/log feeds owned by group 54001; the dashboard UID/GID 54001 reads feeds, never application or secret-file mounts. Neither feed is writable by that group. Never expose the Docker socket. Logs are limited to the explicit allowlist and redacted before display. Musicbot's external manifest is required. cAdvisor collects CPU, memory and OOM metrics only.
- Direct daily Gotify proof, local `homelab-pipeline-check` and WAN Worker → `health.malice.biz` → Healthchecks.io are distinct. Verify Worker schedule and failure routing in Cloudflare; a successful response alone only tests the endpoint.
- Render [SMART configuration](../../../host/malice-smartd-config) on malice. Validate with `smartd -q showtests -c <candidate>` before installing and reloading `smartmontools`. Never prepend `DEVICESCAN`. Check completed results with `smartctl -l selftest`, not the schedule alone.

- Run `make check`, commit and publish the intended revision. Preview via `make plan [SCOPE=host|vps]`. Apply only an authorized [target](../../../README.md#make-commands) with the full approval value (SHA plus plan fingerprint for apps). Host mode deploys one named unit family without starting jobs. VPS mode validates Caddy and managed tables without bootstrapping. Keep SSH available. Do not mix provisioning with a rollout.
- Keep [root access and host-key guidance](../../../AGENTS.md#access-matrix); a VM stop/start can rotate the cloud-init host key. Verify against the guest agent before updating known_hosts. Keep the known-good shell and console fallback.
- Follow [deploy rollback](../../../RUNBOOK.md#deploy-rollback). Rollback is explicit and configuration-only. Check for migrations before restoring older images.

## Verify

Grafana Homelab overview shows Jellyfin playback negotiation, successful stream headers (initial ranges and segment zero), outgoing provider latency and failures over 15 minutes. The dashboard reads admin-only `/gelato/playback-metrics`; check `homelab_jellyfin_requests_total`, `homelab_jellyfin_milliseconds_total` and `homelab_jellyfin_failures_total` by `stage`. Client-reported failures and HTTP failures can overlap. These are server measurements, not time to first decoded frame.

After authorized host or monitoring changes use `systemctl status` and `systemctl list-timers` on the affected host; check the affected scrape, probe or notification output. For a missing alert follow Prometheus rule state → Alertmanager routing/grouping → bridge delivery → Gotify; for timer alerts start with the unit and `notify@` journal. Do not simulate an outage for routine changes.
