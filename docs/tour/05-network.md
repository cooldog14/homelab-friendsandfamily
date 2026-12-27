# 5. Network and edge

Public path: internet, then VPS Caddy for TLS, then WireGuard `chill0` on the
VPS to `wg0` on `chill-01` (`10.44.0.1` to `10.44.0.2`, UDP 51824), then the
app port. Public hostnames live in `vps/sites/*.caddy`. The VPS also DNATs P2P
ports 6881 and 50300 to gluetun at `10.30.0.4`.

P2P exit: the VPS `wg0` (`10.30.0.1:51820`) to gluetun (`10.30.0.4`).
qBittorrent, slskd, Prowlarr and FlareSolverr leave through the VPS public IP.
Only that peer is live; `10.30.0.5-7` are dead config.

Private path: tailnet client, then `chill-01` Tailscale address
`100.92.173.71`, then private Caddy, then the app. The firewall hook drops
80/443 from every interface except `tailscale0` (while returning
observability-bridge probes to the Tailscale address). The personal WireGuard
hub and Tailscale subnet route were retired; there is no `*.h.malice.biz`
fallback.

DNS: `*.1x8.me` and apex `1x8.me` point publicly at `100.92.173.71` with a
3600 s TTL. `*.malice.biz` stays public through the VPS. Cloud-init sets VM
nameservers to `8.8.8.8 1.1.1.1`; runtime `resolvectl dns` pins do not survive
a reboot.

Rules of thumb:

- Never touch `/etc/wireguard` contents or flush the VPS nftables ruleset.
- No `0.0.0.0` binds; use a specific IP or the shared `homelab-edge` network.
- A public route change needs both a VPS release and an app release; the app
  release generates the public probe list from `vps/sites`.
- After a change, verify allowed and denied paths from the right side
  (tailnet, public, VPS tunnel or LAN).

Go deeper: [edge guide](../../.omp/skills/homelab-edge/SKILL.md),
[vps/README.md](../../vps/README.md),
[WireGuard link](../../RUNBOOK.md#wireguard-link),
[private Caddy recovery](../../RUNBOOK.md#private-caddy-bad-config).
Next: [Changing things](06-changing-things.md).
