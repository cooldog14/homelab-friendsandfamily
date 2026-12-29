---
name: homelab-edge
description: Use when working on reachability, private or public routes, DNS, access, bindings, Gluetun admin ports, ingress, egress, firewalls or tunnels.
---

## Scope and inventory

- Private `caddy`: [Compose](../../../stacks/edge/docker-compose.yml), [Caddyfile](../../../stacks/edge/Caddyfile). Publishes only `TS_IP` (chill's Tailscale address `100.92.173.71`); serves `*.1x8.me` only (lego wildcard cert mounted from `/mnt/fast/personal/state/lego/certificates`, renewed by `homelab-lego-renew`). Exact `@… host` matchers use the 1x8.me name; `homelab-edge` is an external Docker network. Check each matcher and backend, including the service alias on the shared network when used. Cockpit is private only, blocked on the VPS tunnel. Never duplicate a public name in private Caddy.
- Public VPS: [Caddyfile](../../../vps/Caddyfile), [site definitions](../../../vps/sites/), [NAT](../../../vps/nftables.conf), [effective input/forward policy](../../../vps/nftables-firewall.conf), [VPS README](../../../vps/README.md). Public HTTP backends use `10.44.0.2`; Caddy forces h1/h2 (QUIC unreliable over DERP) and filters sensitive query/auth fields from logs. CrowdSec + the nftables bouncer are provisioned by `vps/bootstrap.sh` from [vps/crowdsec](../../../vps/crowdsec) (packagecloud repo, caddy access-log and ssh-journal acquisitions, `caddy`/`base-http-scenarios`/`http-cve` collections); `host/backup.sh` pulls `/etc/crowdsec` into `/opt/vps-backup/crowdsec` and `host/restore-test.sh` validates it.
- Shared `gluetun`: [media Compose](../../../stacks/media/docker-compose.yml). slskd shares its namespace and egress via the VPS. Admin port `5030` publishes on `172.17.0.1` for private Caddy, not via public DNAT. P2P DNAT is TCP/UDP `50300` to `10.30.0.4` (legacy `6881` DNAT remains unused). Check Docker bridge subnet coverage against the [gluetun runbook](../../../RUNBOOK.md#lesson-2026-09-17-gluetun-outbound-subnets-must-cover-all-docker-bridges).

`*.1x8.me` resolves publicly to chill-01's Tailscale IP `100.92.173.71`; clients need the tailnet directly. Apex `1x8.me` is a public VPS landing page (`vps/sites/1x8.caddy`) backed by `10.44.0.2:8100`. VPS `chill0` ↔ chill `wg0` carries public backends (`10.44.0.1` ↔ `10.44.0.2`, VPS UDP `51824`); VPS `wg0` ↔ gluetun is P2P exit (`10.30.0.1:51820` ↔ `10.30.0.4/32`).

- LAN SSH on chill-01 and tailnet SSH both require keys; no root, password or keyboard-interactive SSH. Test both new sessions and Proxmox console access before closing a known-good shell.
- Public `bot.malice.biz` reaches the Musicbot socket proxy; `mb.1x8.me` is private. `health.malice.biz` exposes aggregate status only; probe `/live` for reachability and `/monitoring` for the WAN heartbeat. No public admin shortcuts. UFW permits the VPS only host TCP 3330 on wg0. Docker forwarding is separate.
- AIOStreams publishes `127.0.0.1:8300` for an admin SSH tunnel only. No Caddy route, LAN or VPS binding.

Cockpit's [origin allowlist](../../../host/cockpit.conf) must match its private HTTPS hostname. An HTTP 200 on the login page does not verify the authenticated WebSocket.

## Before changing

Use `make plan SCOPE=vps` before `make vps APPROVE=<sha>` for public changes.
`*.1x8.me` is public authoritative DNS with a 3600 s TTL; after an A/AAAA change, clients and blackbox probes keep the old address until caches expire. Lower the TTL before an IP move or expect a short `PrivateEndpointDown` window. chill-01 and work-01 cloud-init `nameserver` is `8.8.8.8 1.1.1.1` set via `qm set <vmid> --nameserver`; runtime `resolvectl dns` pins do not survive reboot.
The VPS target checks Caddy imports and both nftables candidates, not bootstrap,
SSH or tunnel settings. Review additions and removals against the generated
probe inventory below. For private Caddy, the application rollout recreates
Caddy to refresh the file mount. Unknown private names must return 404.

Start from the root with `PUBLIC_CADDY_SITES_DIR=vps/sites PRIVATE_CADDYFILE=stacks/edge/Caddyfile host/public-check.sh --config-lint`. Preserve documented exceptions: Jellyfin LAN TV bind and observability loopback bindings. Public non-HTTP forwards are only slskd P2P to gluetun via the VPS (legacy unused 6881 DNAT remains). Do not widen bindings or add ports as a troubleshooting shortcut. Keep the [root rules and fallback shell](../../../AGENTS.md#access-matrix); never touch `/etc/wireguard` contents or flush VPS nftables.

`host/homelab-firewall-neko` prerouting drops 80/443 from every interface except `tailscale0`; add an exemption before exposing a new private tunnel interface. UFW allows `tailscale0`, and 8384 from `172.18.0.0/16` for the edge Caddy. The same hook returns observability-bridge Blackbox probe traffic to `100.92.173.71` on ports 80/443, so Prometheus probes `*.1x8.me` from inside the VM.

## Verify

Jellyfin trusts forwarded headers only from VPS Caddy `10.44.0.1` and private Caddy `172.26.0.250` on `homelab-edge`. Keep the latter on `jellyfin:8096` rather than the host NAT gateway. Confirm authenticated `/System/Endpoint` reports public clients remote and tailnet clients local, even with a forged `X-Forwarded-For`.

Roll out the application release for every public route change as well as VPS Caddy. Compare `host/public-check.sh --targets` with `/opt/stacks/observability/prometheus/public.json` on chill and the live VPS sites before changing apps. After authorized changes test allowed and denied paths from the relevant sides (tailnet, public, VPS tunnel or LAN). Check expected route/backend and private-only rejection, not just DNS. See [private Caddy recovery](../../../RUNBOOK.md#private-caddy-bad-config) and [VPS Caddy recovery](../../../RUNBOOK.md#vps-caddy-bad-config).
