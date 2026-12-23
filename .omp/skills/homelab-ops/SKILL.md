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

## Before changing

- Broad deploys are frozen. Reconcile scoped changes, preserve live env/state, run Compose dry-runs and review pending recreations before lifting the freeze. Dashboard `+` denotes changes beyond the last full deployment.
- Keep `/run/homelab-dashboard` root-only via tmpfiles and `homelab-dashboard-containers.timer`; never give dashboard Docker socket access. Musicbot's external manifest is required, not the optional tools profile. cAdvisor intentionally collects CPU, memory, network and OOM metrics only. Use `malice` node exporter for vault space.
- Direct daily Gotify proof, local `homelab-pipeline-check` and WAN Worker → `health.malice.biz` → Healthchecks.io are distinct. Verify Worker schedule and failure routing in Cloudflare; a successful response alone only tests the endpoint.
- Render [SMART configuration](../../../host/malice-smartd-config) on malice. Validate with `smartd -q showtests -c <candidate>` before installing and reloading `smartmontools`. Never prepend `DEVICESCAN`. Check completed results with `smartctl -l selftest`, not the schedule alone.

- Use [`make check`](../../../Makefile) for repo validation. Commit/push the intended revision first; `make deploy` ships local stack files to chill-01 and preserves live env/state, but syncs the whole stacks tree, so inspect what is in the working tree. `make host` ships [`bootstrap.sh`](../../../bootstrap.sh) and host tooling to chill-01; `make vps` ships public edge settings via SSH. Run only the affected deploy target when authorized. Chill deploys require direct SSH/rsync and sudo; VPS uses key-only SSH and no rsync.
- Keep [root access and host-key guidance](../../../AGENTS.md#access-matrix); a VM stop/start can rotate the cloud-init host key. Verify against the guest agent before updating known_hosts. Keep the known-good shell and console fallback.
- Follow [deploy rollback](../../../RUNBOOK.md#deploy-rollback): redeploy the previous good revision of the affected surface before considering state restore; only restore for a confirmed data-changing migration.

## Verify

After authorized host or monitoring changes use `systemctl status` and `systemctl list-timers` on the affected host; check the affected scrape, probe or notification output. For a missing alert follow Prometheus rule state → Alertmanager routing/grouping → bridge delivery → Gotify; for timer alerts start with the unit and `notify@` journal. Do not simulate an outage for routine changes.
