# homelab

homelab for friends&family.

## start here

[AGENTS.md](AGENTS.md): topology, access and safety rules, and routing to the scoped operating guides.
[TODO.md](TODO.md): open work at the top; older plans are historical.
[RUNBOOK.md](RUNBOOK.md): incident history and recovery procedures.

## layout

`host/`: bootstrap, backups, checks, and timers.
`stacks/`: Docker Compose apps deployed to `/opt/stacks`.
`vps/`: public Caddy, nftables, and WireGuard endpoint.
`cloudflare/`: scheduled WAN heartbeat, deployed separately from Compose.

## monitoring

Use [Home](https://home.1x8.me) (WireGuard or Tailscale) to launch services; its
`/ops` page shows service status, resource usage and alerts. For historical
queries, forward Prometheus over SSH:
`ssh -N -L 9091:127.0.0.1:9091 chill-01`, then open `http://127.0.0.1:9091`.
Prometheus retains 15 days. Alertmanager routes notifications to Gotify.

The [public status API](https://health.malice.biz/) exposes aggregate checks,
not the private inventory. The [operations guide](.omp/skills/homelab-ops/SKILL.md)
explains what each endpoint covers. A public route change requires both the
VPS and app releases: the latter generates the public probe list from `vps/sites`.

## make commands

`make check` validates Compose, Caddy, public checks and shell scripts, and
runs the dashboard, deployment and Worker tests (Python and Node.js).
Bare `make` is `make plan`. Read the preview before approving a write.
The launcher archives a clean Git revision, never local env/state. Publish
the reviewed commit to [GitHub `origin/main`](https://github.com/cooldog14/homelab-friendsandfamily) first. Use the full approval value from
the plan. Application approval includes a fingerprint of live containers,
pending actions and prior file contents. A changed plan requires fresh review.

| Preview | Apply |
|---|---|
| `make plan` | `make deploy APPROVE=<sha>:<plan>` |
| `make plan SCOPE=host` | `make host UNIT=homelab-metrics APPROVE=<sha>` |
| `make plan SCOPE=vps` | `make vps APPROVE=<sha>` |

Host changes require a single unit family. Bootstrap scripts are for provisioning,
not routine updates. No automatic orphan removal or database rollback.
See [rollback](RUNBOOK.md#deploy-rollback) before deploying.
`make restore-test` checks selected files and dumps from both repositories in private scratch. It does not boot a VM or start a restored application.
The dashboard reads sanitized inventory from the host collector, not application directories. Refresh its container image as part of a verified application release.
After uploading one test image named `homelab-restore-test.jpg` and completing the next nightly backup, `make restore-immich` checks both repositories. It imports into a disposable, networkless matching PostgreSQL image and compares the asset record and original SHA-256; it removes its scratch copies. No old Docker volume is removed. It does not test the mobile upload client or the full authentication flow.
