# 8. Monitoring

Use [Home](https://home.1x8.me) on Tailscale to launch services. Its `/ops`
page shows service status, resource usage, alerts and logs. The dashboard
reads sanitized inventory produced by the host collector, not application
directories or the Docker socket.

Prometheus retains 15 days. For historical queries, forward it over SSH:
`ssh -N -L 9091:127.0.0.1:9091 chill-01`, then open
`http://127.0.0.1:9091`.

Alerts travel by three separate paths:

- Prometheus rules, then Alertmanager, then the Gotify bridge, then Gotify.
- Failed host timers, then `notify@.service`, then Gotify.
- External WAN heartbeat: Cloudflare Worker, then
  `health.malice.biz/monitoring`, then Healthchecks.io.

The [public status API](https://health.malice.biz/) exposes aggregate checks,
not the private inventory. `/live` tests reachability; `/services` summarizes
public HTTP apps; `/monitoring` checks the local alert components and fresh
app probe data. Healthy returns 200; degraded, critical or unknown returns 503.
Check `HomelabJobFailed` separately for failed backups.

Key checks: public HTTP every 15 minutes, backup watchdog at 48 hours, backup
stats every 6 hours, textfile metrics every 5 minutes, weekly restic check,
firewall isolation and weekly Docker prune. `homelab-pipeline-check` runs two
minutes after boot and waits for network, Docker and Tailscale;
`homelab-dashboard-containers` starts 30 seconds after boot.

Go deeper: [ops guide](../../.omp/skills/homelab-ops/SKILL.md),
[alert rules](../../stacks/observability/prometheus/rules/homelab.yml),
[public-check.sh](../../host/public-check.sh).

Back to [documentation index](../README.md).
