#!/bin/sh
# Debian 13 -> homelab. Run as root from this dir. Re-running is fine.
# No Caddy and nothing on 80/443: the VPS is the front door, this box only talks over wg0.
set -eu
cd "$(dirname "$0")"
# /etc/os-release lives on the host, not in git
# shellcheck disable=SC1091
deb=$(. /etc/os-release && echo "$VERSION_CODENAME")

apt-get update
apt-get install -y ca-certificates curl
curl -fsSL https://download.docker.com/linux/debian/gpg -o /usr/share/keyrings/docker.asc
echo "deb [signed-by=/usr/share/keyrings/docker.asc] https://download.docker.com/linux/debian $deb stable" > /etc/apt/sources.list.d/docker.list
curl -fsSL "https://pkgs.tailscale.com/stable/debian/$deb.noarmor.gpg" -o /usr/share/keyrings/tailscale-archive-keyring.gpg
echo "deb [signed-by=/usr/share/keyrings/tailscale-archive-keyring.gpg] https://pkgs.tailscale.com/stable/debian $deb main" > /etc/apt/sources.list.d/tailscale.list
apt-get update
# wireguard is permanent, not transitional: wg0 carries the VPS return path for
# chill public vhosts. Tailscale is for roaming devices only.
apt-get install -y cockpit docker-ce docker-compose-plugin python3-mutagen qemu-guest-agent restic shellcheck sqlite3 tailscale ufw unattended-upgrades wireguard

install -d /opt/stacks
install -d -m 0755 /var/lib/node_exporter/textfile
# Restart docker only when its config actually changed: an unconditional
# restart flaps every container (and trips the public black-box check).
daemon_changed=0
cmp -s host/daemon.json /etc/docker/daemon.json || daemon_changed=1
install -m 644 host/daemon.json /etc/docker/daemon.json
install -m 755 host/backup.sh /usr/local/bin/homelab-backup
install -m 755 host/backup-watchdog.sh /usr/local/bin/homelab-backup-watchdog
install -m 755 host/public-check.sh /usr/local/bin/homelab-public-check
install -m 755 host/homelab-backup-stats /usr/local/bin/homelab-backup-stats
install -m 755 host/homelab-firewall-neko /usr/local/bin/homelab-firewall-neko
install -m 755 host/homelab-metrics /usr/local/bin/homelab-metrics
install -m 755 host/homelab-restic-check /usr/local/bin/homelab-restic-check
install -m 755 host/homelab-restic-retention /usr/local/bin/homelab-restic-retention
install -m 755 host/homelab-music-import /usr/local/bin/homelab-music-import
install -m 755 host/homelab-gelato-import /usr/local/bin/homelab-gelato-import
install -m 755 host/homelab-wrtag-import /usr/local/bin/homelab-wrtag-import
install -m 755 host/homelab-music-dedupe /usr/local/bin/homelab-music-dedupe
PUBLIC_SITES_SRC=public-sites
[ -d "$PUBLIC_SITES_SRC" ] || PUBLIC_SITES_SRC=vps/sites
install -d -m 0755 /usr/local/share/homelab-public-sites
rm -f /usr/local/share/homelab-public-sites/*.caddy
install -m 644 "$PUBLIC_SITES_SRC"/*.caddy /usr/local/share/homelab-public-sites/
install -m 644 host/homelab-backup.service host/homelab-backup.timer host/homelab-backup-watchdog.service host/homelab-backup-watchdog.timer host/homelab-public-check.service host/homelab-public-check.timer host/homelab-docker-prune.service host/homelab-docker-prune.timer host/homelab-firewall-neko.service host/homelab-metrics.service host/homelab-metrics.timer host/homelab-backup-stats.service host/homelab-backup-stats.timer host/homelab-restic-check.service host/homelab-restic-check.timer host/homelab-music-import.service host/homelab-music-import.timer 'host/notify@.service' /etc/systemd/system/
install -m 644 host/homelab-minecraft-restart.service host/homelab-minecraft-restart.timer /etc/systemd/system/
install -m 644 host/homelab-gelato-import.service host/homelab-gelato-import.timer /etc/systemd/system/
# Refuse Docker start when shared virtiofs mounts are missing: containers would
# otherwise initialise empty root-disk dirs and write into them.
install -d -m 0755 /etc/systemd/system/docker.service.d
printf '[Unit]\nRequiresMountsFor=/mnt/data /mnt/pool /mnt/fast\n' > /etc/systemd/system/docker.service.d/homelab.conf
# LAN keeps password SSH (no key needed on the home network); everywhere else
# stays key-only, root never logs in directly.
printf 'PasswordAuthentication no\nPermitRootLogin no\nMatch Address 192.168.1.0/24\n    PasswordAuthentication yes\n' > /etc/ssh/sshd_config.d/homelab.conf
printf 'Unattended-Upgrade::Automatic-Reboot "true";\nUnattended-Upgrade::Automatic-Reboot-Time "02:30";\n' > /etc/apt/apt.conf.d/51homelab
ensure_virtiofs() {
  tag=$1
  target=$2
  # Takeover guard (2026-11-02): /mnt/data is a pool bind, not virtiofs.
  # Never append over a live bind: check the mountpoint first.
  if grep -Eq "[[:space:]]${target}[[:space:]]" /etc/fstab; then
    echo "ensure_virtiofs: $target already in fstab, skipping $tag" >&2
    return 0
  fi
  # Match the full mount line, not a substring: "pve1-primary" also appears in
  # paths like /mnt/pool/takeover-primary, and a loose match skips the append.
  grep -qE "^${tag}[[:space:]]+${target}[[:space:]]" /etc/fstab \
    || echo "$tag $target virtiofs rw,relatime,nofail 0 0" >> /etc/fstab
}
# NOTE (2026-11-02): /mnt/data as a pool bind IS the live layout (takeover).
# Never auto-delete it: the guard above skips ensure_virtiofs when present.
# Renamed 2026-09-30: migrate old tags before ensuring the new ones.
sed -i 's|pve1-mirror /mnt/data|pve1-primary /mnt/data|' /etc/fstab
sed -i 's|pve1-archive /mnt/vault|pve1-vault /mnt/vault|' /etc/fstab
ensure_virtiofs pve1-primary /mnt/data
ensure_virtiofs pve1-fast /mnt/fast
ensure_virtiofs pve1-vault /mnt/vault
ensure_virtiofs pve1-pool /mnt/pool
ensure_virtiofs pve1-backup /mnt/backup
mkdir -p /mnt/data /mnt/fast /mnt/vault /mnt/pool /mnt/backup && mount -a
rmdir /mnt/archive 2>/dev/null || true
install -d -m 0755 -o 1000 -g 1000 /mnt/fast/jellyfin-cache /mnt/fast/scratch /mnt/fast/imports
install -d -m 0700 /mnt/fast/dumps

printf 'net.ipv4.ip_forward=1\n' > /etc/sysctl.d/99-homelab.conf
sysctl --system > /dev/null

# Humans use Tailscale/private Caddy for admin apps.
# Public app traffic arrives over the wg0 tunnel from the VPS.
# No DNS service here.
# LAN keeps plain SSH (no Tailscale/key needed on the home network).
ufw allow in on eth0 from 192.168.1.0/24 to any port 22 2>/dev/null || true
ufw delete allow 53/tcp 2>/dev/null || true
ufw delete allow 53/udp 2>/dev/null || true
install -D -m 644 host/cockpit.conf /etc/cockpit/cockpit.conf
# Cockpit is host admin + web terminal. Keep it a people-only path:
# tailscale0 allow covers direct tailnet clients; 172.18.0.0/16 covers ONLY
# the pinned edge_default subnet (edge Caddy proxies cockpit.h via
# host.docker.internal → 172.17.0.1 → host 9090); wg0 deny keeps it off the
# VPS/WireGuard path. Never widen back to 172.16/12: Neko (comms bridge)
# users would reach Cockpit + web terminal (audit CHILL-2).
ufw delete deny in on wg0 to any port 9090 2>/dev/null || true
ufw insert 1 deny in on wg0 to any port 9090
ufw delete allow from 172.16.0.0/12 to any port 9090 proto tcp 2>/dev/null || true
ufw allow from 172.18.0.0/16 to any port 9090 proto tcp
ufw allow in on wg0 from 10.44.0.1 && ufw allow in on tailscale0 && ufw --force enable
# DOCKER-USER isolation is installed by homelab-firewall-neko.service below.
# The unit re-runs after Docker and its interface wildcards survive bridge
# recreation; the legacy per-bridge loop is gone.
# LAN-only media playback (e.g. Jellyfin 8096 bound to the LAN IP in compose,
# never 0.0.0.0). Scoped to the home subnet; nothing internet-facing changes.
ufw allow in on eth0 from 192.168.1.0/24 to any port 8096 2>/dev/null || true

systemctl daemon-reload
if [ "$daemon_changed" -eq 1 ]; then
  systemctl restart docker
else
  echo "daemon.json unchanged, skipping docker restart"
fi
docker network inspect homelab-dashboard >/dev/null 2>&1 ||
  docker network create --internal --subnet 10.253.253.0/29 homelab-dashboard
systemctl reload ssh
systemctl enable --now qemu-guest-agent tailscaled cockpit.socket homelab-backup.timer homelab-backup-watchdog.timer homelab-public-check.timer homelab-docker-prune.timer homelab-metrics.timer homelab-backup-stats.timer homelab-restic-check.timer homelab-music-import.timer homelab-firewall-neko.service
systemctl enable --now homelab-minecraft-restart.timer
systemctl enable --now homelab-gelato-import.timer
# enable --now is a no-op for an already-active oneshot: restart re-applies
# the current wildcard rules after the script or bridges changed.
systemctl restart homelab-firewall-neko.service
# wg0 is the static VPS<->chill-01 tunnel. Keep /etc/wireguard/wg0.conf at
# 0600, then: systemctl enable --now wg-quick@wg0
# tailscaled is installed and running but unauthenticated: join the tailnet once,
# by hand, then it persists. `--accept-dns=false` keeps the host resolver alone
# (same reason AdGuard went away). Read the IP back for stacks/edge/.env:
#   tailscale up --accept-dns=false --hostname=chill-01 && tailscale ip -4
echo "next: tailscale up, write /etc/homelab.env + stacks/edge/.env, then make deploy"
