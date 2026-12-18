# stacks

Docker Compose stacks for chill-01. `make deploy` syncs this folder to
`/opt/stacks`; live `.env` files and `state/` stay on the host.

Use the [AGENTS.md scope router](../AGENTS.md#choose-a-scope) to find the
operating guide for a service or change. Public HTTP routes live in
[`vps/sites/`](../vps/sites/); private tailnet routes live in
[`stacks/edge/Caddyfile`](edge/Caddyfile).
