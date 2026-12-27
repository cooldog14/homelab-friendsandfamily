# homelab

homelab for friends&family.

Start with the [documentation index](docs/README.md). It opens with a short
guided tour of how the lab fits together.

## layout

`host/`: bootstrap, backups, checks, and timers.
`stacks/`: Docker Compose apps deployed to `/opt/stacks`.
`vps/`: public Caddy, nftables, and WireGuard endpoint.
`cloudflare/`: scheduled WAN heartbeat.
