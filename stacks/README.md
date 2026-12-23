# stacks

Docker Compose stacks for chill-01. `make plan` checks the candidate against
live env, mounts, images and Compose on the guest. `make deploy APPROVE=<sha>:<plan>`
is for an existing installation. Restore live secrets, state, bind sources
and `/opt/music-bot/compose.yaml` first. Use `prepare-dirs.sh` only during
authorized provisioning after verifying the storage graph. Never copy data
or credentials from an operator checkout.

Use the [AGENTS.md scope router](../AGENTS.md#choose-a-scope) to find the
operating guide for a service or change. Public HTTP routes live in
[`vps/sites/`](../vps/sites/); private tailnet routes live in
[`stacks/edge/Caddyfile`](edge/Caddyfile).
