# 1. Overview

The homelab serves friends and family: media, photos, documents, music and
personal apps. Everything runs at home except the small public entry point.

The lab is four machines plus a retired one:

- `malice`: the only hypervisor, running Proxmox VE on bare metal. It owns the
  disks and VM backups.
- `chill-01` (VM 101): the application VM. All Docker Compose stacks run here.
- `work-01` (VM 100): a small VM for the Hermes agent.
- The VPS: a small Debian server that runs Caddy and nftables. It has no apps;
  it forwards public traffic to `chill-01` over WireGuard.
- `debian-01` (VM 103): merged into `chill-01` on 2026-12-25. It is stopped and
  kept for rollback until the rollback week ends, then destroyed.

This repository is the source of truth: `host/` holds host scripts and units,
`stacks/` holds the Compose apps, `vps/` holds the public edge, and
`cloudflare/` holds the WAN heartbeat Worker. Secrets and application data
stay outside git.

Next: [Access](02-access.md).
