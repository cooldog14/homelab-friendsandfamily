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
`make deploy`, `make host` and `make vps` are frozen pending review. Use `make check` for validation. Never deploy an old checkout as a shortcut around the freeze.
`make restore-test` checks selected files and dumps from both repositories in private scratch. It does not boot a VM or start a restored application.
