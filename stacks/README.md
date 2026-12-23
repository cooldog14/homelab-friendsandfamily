# stacks

Docker Compose stacks for chill-01. Deployment is frozen in the root Makefile.
After review, sync only configuration to `/opt/stacks`; live `.env`, secrets
and `state/` stay on the host. Restore the separately managed Musicbot manifest
at `/opt/music-bot/compose.yaml` before creating the dashboard.

Use the [AGENTS.md scope router](../AGENTS.md#choose-a-scope) to find the
operating guide for a service or change. Public HTTP routes live in
[`vps/sites/`](../vps/sites/); private tailnet routes live in
[`stacks/edge/Caddyfile`](edge/Caddyfile).
