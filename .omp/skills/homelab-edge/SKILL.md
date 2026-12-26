---
name: homelab-edge
description: Use when working on reachability, private or public routes, DNS, access, bindings, Gluetun admin ports, ingress, egress, firewalls or tunnels.
---

## Scope and inventory

- Private `caddy`: [Compose](../../../stacks/edge/docker-compose.yml), [Caddyfile](../../../stacks/edge/Caddyfile). Publishes `TS_IP` (Tailscale) and `WG_IP` (personal hub `wg1`, `10.10.0.1`); serves `*.1x8.me` only (lego wildcard cert mounted from `/mnt/fast/personal/state/lego/certificates`, renewed by `homelab-lego-renew`). Exact `@… host` matchers use the 1x8.me name; `homelab-edge` is an external Docker network. Check each matcher and backend, including the service alias on the shared network when used. Cockpit is private only, blocked on the VPS tunnel. Never duplicate a public name in private Caddy.
- Public VPS: [Caddyfile](../../../vps/Caddyfile), [site definitions](../../../vps/sites/), [NAT](../../../vps/nftables.conf), [effective input/forward policy](../../../vps/nftables-firewall.conf), [VPS README](../../../vps/README.md). Public HTTP backends use `10.44.0.2`; Caddy forces h1/h2 (QUIC unreliable over DERP) and filters sensitive query/auth fields from logs. CrowdSec blacklist is active per recorded state.
- Shared `gluetun`: [media Compose](../../../stacks/media/docker-compose.yml). qBittorrent, Prowlarr, FlareSolverr, slskd and Bitmagnet share its namespace and egress via the VPS. Admin ports `8701`, `9696`, `5030` publish on `172.17.0.1` for private Caddy, not via public DNAT. Bitmagnet's `3333` publishes on `127.0.0.1` for SSH tunnel only. P2P DNAT is TCP/UDP `6881` and `50300` to `10.30.0.4`. Check Docker bridge subnet coverage against the [gluetun runbook](../../../RUNBOOK.md#lesson-2026-09-17-gluetun-outbound-subnets-must-cover-all-docker-bridges).

Personal WireGuard hub `wg1` on chill-01 (`10.10.0.1/24`, peers phone/laptop/workstation/laptop-Windows, `vpn.1x8.me` via `homelab-ddns-update`) carries `*.1x8.me` private apps; Livebox 6 forwards UDP 51820 (IPv4 `webui_wireguard` + IPv6 pinhole `webui_chill01`) to `192.168.1.200`. Tailscale is the backup/admin path and advertises the approved subnet route `10.10.0.1/32`, so `*.1x8.me` works identically over WireGuard or Tailscale (clients need accept-routes). VPS `chill0` ↔ chill `wg0` carries public backends (`10.44.0.1` ↔ `10.44.0.2`, VPS UDP `51824`); VPS `wg0` ↔ gluetun is P2P exit (`10.30.0.1:51820` ↔ `10.30.0.4/32`). `10.30.0.5–7` are stale config, not live peers.

- LAN SSH on chill-01 and tailnet SSH both require keys; no root, password or keyboard-interactive SSH. Test both new sessions and Proxmox console access before closing a known-good shell.
- Public `bot.malice.biz` reaches the Musicbot socket proxy; `musicbot.1x8.me` is private. `health.malice.biz` exposes aggregate status only; probe `/live` for reachability and `/monitoring` for the WAN heartbeat. No public admin shortcuts. UFW permits the VPS only host TCP 3330 on wg0. Docker forwarding is separate.
- AIOStreams publishes `127.0.0.1:8300` for an admin SSH tunnel only. No Caddy route, LAN or VPS binding.

Cockpit's [origin allowlist](../../../host/cockpit.conf) must match its private HTTPS hostname. An HTTP 200 on the login page does not verify the authenticated WebSocket.

## Before changing

Use `make plan SCOPE=vps` before `make vps APPROVE=<sha>` for public changes.
The VPS target checks Caddy imports and both nftables candidates, not bootstrap,
SSH or tunnel settings. Review additions and removals against the generated
probe inventory below. For private Caddy, the application rollout recreates
Caddy to refresh the file mount. Remove retired hosts from the private
Blackbox job too; unknown private names must return 404.

Start from the root with `PUBLIC_CADDY_SITES_DIR=vps/sites PRIVATE_CADDYFILE=stacks/edge/Caddyfile host/public-check.sh --config-lint`. Preserve documented exceptions: Jellyfin LAN TV bind and observability loopback bindings. Public non-HTTP forwards are only qBittorrent/slskd P2P to gluetun via the VPS. Do not widen bindings or add ports as a troubleshooting shortcut. Keep the [root rules and fallback shell](../../../AGENTS.md#access-matrix); never touch `/etc/wireguard` contents or flush VPS nftables.

`host/homelab-firewall-neko` prerouting drops 80/443 from every interface except `tailscale0` and `wg1`; add an exemption before exposing a new private tunnel interface. UFW allows `wg1` only 80/443 and Syncthing 22000, and 8384 from `172.18.0.0/16` for the edge Caddy. The same hook returns observability-bridge Blackbox probe traffic to `10.10.0.1` on ports 80/443, so Prometheus probes `*.1x8.me` from inside the VM.

## Verify

Jellyfin trusts forwarded headers only from VPS Caddy `10.44.0.1` and private Caddy `172.26.0.250` on `homelab-edge`. Keep the latter on `jellyfin:8096` rather than the host NAT gateway. Confirm authenticated `/System/Endpoint` reports public clients remote and tailnet clients local, even with a forged `X-Forwarded-For`.

Roll out the application release for every public route change as well as VPS Caddy. Compare `host/public-check.sh --targets` with `/opt/stacks/observability/prometheus/public.json` on chill and the live VPS sites before changing apps. After authorized changes test allowed and denied paths from the relevant sides (tailnet, public, VPS tunnel or LAN). Check expected route/backend and private-only rejection, not just DNS. See [private Caddy recovery](../../../RUNBOOK.md#private-caddy-bad-config) and [VPS Caddy recovery](../../../RUNBOOK.md#vps-caddy-bad-config).
