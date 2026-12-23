# VPS edge contract

The VPS is the public edge only: Caddy terminates HTTP(S), nftables forwards
non-HTTP ports to `chill-01` over WireGuard, and no apps run here.

## Git-owned files

- `/etc/caddy/Caddyfile` from `vps/Caddyfile`
- `/etc/caddy/sites/*.caddy` from `vps/sites/*.caddy`
- `/etc/nftables.d/homelab_nat.conf` from `vps/nftables.conf`
- `/etc/nftables.d/homelab_firewall.conf` from `vps/nftables-firewall.conf`

`vps/nftables.conf` owns only the `ip homelab_nat` NAT table.
`vps/nftables-firewall.conf` is the authoritative input/forward policy: it
atomically `destroy`s and recreates `inet firewall` from `/etc/nftables.conf`,
so use `make plan SCOPE=vps` then `make vps APPROVE=<sha>`; do not edit live rules by hand. Neither
file may flush the whole ruleset (CrowdSec/provider tables must survive).

## Live firewall contract

Keep the live VPS input/forward policy aligned with this contract:

| Purpose | Protocol/port | Direction |
|---|---:|---|
| SSH admin | TCP `4522` | internet -> VPS |
| Public HTTP(S) | TCP `80`, `443` | internet -> VPS Caddy |
| WireGuard backend | UDP `51824` | internet/home -> VPS `chill0` |
| WireGuard P2P exit | UDP `51820` | home -> VPS `wg0` (gluetun) |
| Mumble | TCP+UDP `64738` | internet -> DNAT `10.44.0.2` |
| Neko WebRTC | TCP+UDP `52000` | internet -> DNAT `10.44.0.2` |
| Screego TURN | TCP+UDP `3478`, UDP `52100-52200` | internet -> DNAT `10.44.0.2` |
| Minecraft | TCP `25565` | internet -> DNAT `10.44.0.2` |
| qBittorrent | TCP+UDP `6881` | internet -> DNAT `10.30.0.4` |
| slskd | TCP+UDP `50300` | internet -> DNAT `10.30.0.4` |

The P2P rows are the only DNATs that do not land on `10.44.0.2`: those
services run inside gluetun, whose tunnel IP is `10.30.0.4`.

`/etc/nftables.conf` on the box also carries provider/local rules and the
CrowdSec runtime sets. Never flush the ruleset; validate static files with
`nft -c -f` before shipping.

Anything else needs a matching Git change and runbook note before it becomes
permanent.
