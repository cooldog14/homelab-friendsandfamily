# agents.md — homelab infrastructure reference for automation

For a human walkthrough, start at [docs/README.md](docs/README.md).
Its guided tour explains the lab in short chapters; this file and the scoped
skills are the detailed reference.

Read `AGENTS.md` first. Its hard rules apply to every session:
git is source of truth, never print/commit secrets, use Tailscale for
admin access except key-only local LAN SSH and console recovery.
WireGuard is VPS<->chill-01 only, never touch
`/etc/wireguard` contents, never flush VPS nftables, no `0.0.0.0`
binds unless documented. Persistent app data belongs under
`/mnt/data/apps/<app>/`, never on VM root (`/opt`); follow the
[storage hard rules](.omp/skills/homelab-storage/SKILL.md#hard-rule-data-placement).
Transient work lives in `TODO.md`, incidents in `RUNBOOK.md`.

## Choose a scope

Match the task by intent and component, not directory: media Compose and
Caddy span several scopes. Read the primary guide first via `skill://<name>`
or directly via its linked `.omp/skills/<name>/SKILL.md`.

| Task | Primary skill |
|---|---|
| Music acquisition, tagging, review, dedupe, library or playback | [homelab-music](.omp/skills/homelab-music/SKILL.md) |
| Jellyfin movies/TV requests, downloads, organization, subtitles, playback or transcodes | [homelab-jellyfin](.omp/skills/homelab-jellyfin/SKILL.md) |
| Disks, mount graph, quotas/capacity, backups or recovery | [homelab-storage](.omp/skills/homelab-storage/SKILL.md) |
| Other user apps: Filebrowser, Immich, Stirling, Suwayomi, Vaultwarden, FreshRSS or Syncthing | [homelab-apps](.omp/skills/homelab-apps/SKILL.md) |
| DNS, ingress/egress, access, bindings, firewall, tunnels or shared Gluetun | [homelab-edge](.omp/skills/homelab-edge/SKILL.md) |
| Proxmox/VM operations, deployment, monitoring, alerts or cross-stack incidents | [homelab-ops](.omp/skills/homelab-ops/SKILL.md) |

Load additional guides only for real dependencies: exposure changes require
edge; mount or restore changes require storage. Ordinary scoped work does not
automatically need ops. If no single app is implicated, choose edge for
reachability, storage for data, and ops for deployment or overall health.

If configuration is missing or contradictory, stop before changing live
state, inspect the relevant Git sources, and flag remaining uncertainty.
A route alone does not prove a running app. When a service, path, exposure or
operating check changes in Git, update its owning guide in the same change.
Compose, Caddy and scripts remain authoritative when reconciling inventory.

## topology

- `malice`: Proxmox VE 9.2.28 (kernel 7.0.14-26) bare metal, the only
  hypervisor. PVE firewall disabled. No ZFS pools. CyberPower CP1500 AVR on
  USB via NUT (`usbhid-ups`, localhost-only upsd) for graceful shutdown;
  forced shutdown verified, real battery runtime still untested. VM archives
  are host-only.
- VM 101 `chill-01` (running): 6 vCPU, 22G RAM, 80G `local-lvm` disk
  (`scsi0`, `virtio-scsi-single`, `iothread=1`),
  `hostpci0 00:02.0` Intel iGPU (UHD 630) and `hostpci1 01:00` NVIDIA GTX 1080
  passthrough, both vfio-pci.
  Runs the repo-managed stacks plus JellyFiesta and two external Musicbot services.
  IP LAN `192.168.1.200`,
  WG `10.44.0.2` (VPS tunnel), Tailscale `100.92.173.71`.
- VM 100 `work-01`: the Hermes agent VM (`2G RAM`, `onboot=1`, LAN
  `192.168.1.201`, Tailscale `100.64.201.69`, HTTPS via `tailscale serve` to
  `127.0.0.1:9120`). ufw denies ingress except LAN `:22`, `tailscale0` and UDP
  `41641`; SSH is key-only (`AllowUsers work`, no root).
  `homelab_work01_ed25519` is authorized on malice, VPS and chill-01. Weekly
  `weekly-vault` (`all 1`) covers it.
- VPS `debian-13` (`194.58.47.21:4522`): public edge, Caddy TLS +
  nftables NAT. No apps. SSH is key-only (`PermitRootLogin
  prohibit-password`, `PasswordAuthentication no` via
  `/etc/ssh/sshd_config.d/00-homelab-hardening.conf`, written by
  `vps/bootstrap.sh`); root still has a console password for the
  provider, but SSH never accepts it.

## tailnet + links

- Authority: UndauntedGeiger (`tail61489d.ts.net`). `malice .109`,
  `chill-01 .71`, workstation `fedora .28`. The tailnet is intentional and
  clean: every registered device is a live admin device the owner keeps
  (offline phones/laptops stay registered on purpose, they are not
  leftovers). Do not "audit and revoke" devices without asking.
- WireGuard backends: `chill0` on the VPS <-> `wg0` on `chill-01`
  (`10.44.0.1` <-> `10.44.0.2`, VPS `:51824`) carries public web backends.
- WireGuard P2P exit: VPS `wg0` (`10.30.0.1:51820`) <-> gluetun on
  `chill-01` (`10.30.0.4/32`, its tun0). slskd egresses via the VPS
  (verified public IP `194.58.47.21`); inbound `50300` DNAT to `10.30.0.4`
  (legacy `6881` DNAT remains unused).
- Private app names resolve to chill's Tailscale IP `100.92.173.71` under
  `*.1x8.me`; edge Caddy binds only that address, so they need the tailnet.
  Public `*.malice.biz` and the apex `1x8.me` landing page stay on the VPS.
  Local SSH requires a key.
- LAN `192.168.1.0/24` (`vmbr0`): host `.2`, chill `.200` (outside the
  Livebox DHCP pool `.10-.150`). Chill SSH works from the workstation over the
  LAN (`ssh -i ~/.ssh/homelab-ansible-bootstrap deploy@192.168.1.200`) or via
  Tailscale; from malice only `qm guest exec` works (the deploy key is not in
  `/root/.ssh` there). A guest stop/start rotates the
  cloud-init host key, so verify the new fingerprint with
  `qm guest exec 101 -- ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`
  before updating known_hosts.

## access matrix
| Target | Primary (Tailscale) | Fallback |
|---|---|---|
| malice | `ssh malice` | local/Proxmox console |
| chill-01 | `ssh <chill-01-tail-IP>` | `qm guest exec 101 -- <cmd>` via malice (JSON wrapper, no rsync/scp) |
| VPS | never via Tailscale | `ssh vps` (public `:4522`) |
| other guests | via malice (`qm`/`pct`) | Proxmox console |

Prefer direct SSH (deploys need rsync). Keep one proven shell open
while changing tailnets; verify both directions; keep fallback 24h.

## secrets

Never print/commit: `/etc/homelab.env`, stack `.env` files, WireGuard
privkeys, Tailscale auth keys.
