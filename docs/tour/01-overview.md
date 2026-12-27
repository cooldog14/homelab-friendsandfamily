# 1. Overview

The homelab serves friends and family: media, photos, documents, music and
personal apps. Everything runs at home except the small public entry point.

The lab is four machines:

- `malice`: the only hypervisor, running Proxmox VE on bare metal. It owns the
  disks and VM backups.
- `chill-01` (VM 101): the application VM. All Docker Compose stacks run here.
- `work-01` (VM 100): a small VM for the Hermes agent.
- The VPS: a small Debian server that runs Caddy and nftables. It has no apps;
  it forwards public traffic to `chill-01` over WireGuard.

This repository is the source of truth: `host/` holds host scripts and units,
`stacks/` holds the Compose apps, `vps/` holds the public edge, and
`cloudflare/` holds the WAN heartbeat Worker. Secrets and application data
stay outside git.

Next: [Access](02-access.md).
