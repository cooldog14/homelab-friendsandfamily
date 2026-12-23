# homelab

homelab for friends&family.

## start here

[AGENTS.md](AGENTS.md): topology, access and safety rules, and routing to the scoped operating guides.
`TODO.md`: self explanatory.
`RUNBOOK.md`: incidents and notes.

## layout

`host/`: bootstrap, backups, checks, and timers.
`stacks/`: Docker Compose apps deployed to `/opt/stacks`.
`vps/`: public Caddy, nftables, and WireGuard endpoint.

## make commands

`make check` validates compose, Caddy/public checks, and shell scripts.
Bare `make` is `make plan`. Read the preview before approving a write.
The launcher archives a clean Git revision, never local env/state. Publish
the reviewed commit to `origin/main` first, then use its full SHA from the plan:

| Preview | Apply |
|---|---|
| `make plan` | `make deploy APPROVE=<sha>` |
| `make plan SCOPE=host` | `make host UNIT=homelab-metrics APPROVE=<sha>` |
| `make plan SCOPE=vps` | `make vps APPROVE=<sha>` |

Host changes require a single unit family. Bootstrap scripts are for provisioning,
not routine updates. No automatic orphan removal or database rollback.
See [rollback](RUNBOOK.md#deploy-rollback) before deploying.
`make restore-test` checks selected files and dumps from both repositories in private scratch. It does not boot a VM or start a restored application.
