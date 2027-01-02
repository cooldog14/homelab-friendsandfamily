# VPS edge contract

The VPS is the public edge only: Caddy terminates HTTP(S), nftables forwards
P2P ports to gluetun on `chill-01` over WireGuard, and no apps run here.

## Git-owned files

- `/etc/caddy/Caddyfile` from `vps/Caddyfile`
- `/etc/caddy/sites/*.caddy` from `vps/sites/*.caddy`
- `/etc/nftables.d/homelab_nat.conf` from `vps/nftables.conf`
- `/etc/nftables.d/homelab_firewall.conf` from `vps/nftables-firewall.conf`
- `/etc/crowdsec/acquis.yaml`, `/etc/crowdsec/config.yaml.local` and
  `/etc/crowdsec/bouncers/crowdsec-firewall-bouncer.yaml` from `vps/crowdsec/`
  (installed by `vps/bootstrap.sh`; the bouncer API key stays in the 0600
  `.local` file and is never committed)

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
| qBittorrent (legacy, unused) | TCP+UDP `6881` | internet -> DNAT `10.30.0.4` |
| slskd | TCP+UDP `50300` | internet -> DNAT `10.30.0.4` |

slskd runs inside gluetun, whose tunnel IP is `10.30.0.4`; the legacy 6881 DNAT
is retained but no longer consumed.

`/etc/nftables.conf` on the box also carries provider/local rules and the
CrowdSec runtime sets. Never flush the ruleset; validate static files with
`nft -c -f` before shipping.

`vps/bootstrap.sh` also pins `module_blacklist=qxl` on the kernel command line
(QXL DRM hung PID 1 during the 2027-01-01 auto-reboot; this box is headless).
`vps/bootstrap.sh` installs CrowdSec and `crowdsec-firewall-bouncer-nftables`
from the official packagecloud repository, installs the config above, enables
the `caddy`, `base-http-scenarios` and `http-cve` collections, and keeps the
bouncer registered with `nftables_hooks` on the `input` and `forward` hooks.
`host/backup.sh` pulls `/etc/crowdsec` into `/opt/vps-backup/crowdsec` and
`host/restore-test.sh` checks the restored config. Live `table ip crowdsec` /
`ip6 crowdsec6` sets are bouncer-managed runtime state, not static config.

Anything else needs a matching Git change and runbook note before it becomes
permanent.
