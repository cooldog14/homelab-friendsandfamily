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
apt-get install -y cockpit docker-ce docker-compose-plugin intel-gpu-tools python3-mutagen python3-yaml qemu-guest-agent restic rsync shellcheck sqlite3 tailscale ufw unattended-upgrades wireguard

getent group 54001 >/dev/null || groupadd --system --gid 54001 homelab-dashboard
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
install -m 755 host/homelab-gelato-import host/homelab-alert-check host/homelab-audit host/homelab-dashboard-containers host/homelab-download-payloads host/homelab-pipeline-check /usr/local/bin/
install -m 644 stacks/observability/dashboard/parsers.py /usr/local/bin/homelab_dashboard_parsers.py
install -m 644 host/homelab-dashboard.conf /etc/tmpfiles.d/
install -m 644 host/restore-immich.sh /usr/local/sbin/homelab-restore-immich
systemd-tmpfiles --create /etc/tmpfiles.d/homelab-dashboard.conf
install -m 755 host/homelab-music-dedupe /usr/local/bin/homelab-music-dedupe
install -m 755 host/homelab-music-organize /usr/local/bin/homelab-music-organize
PUBLIC_SITES_SRC=public-sites
[ -d "$PUBLIC_SITES_SRC" ] || PUBLIC_SITES_SRC=vps/sites
targets=$(PUBLIC_CADDY_SITES_DIR="$PUBLIC_SITES_SRC" host/public-check.sh --targets)
install -d -m 0755 /opt/stacks/observability/prometheus
printf '%s\n' "$targets" > /opt/stacks/observability/prometheus/public.json
install -m 644 host/homelab-*.service host/homelab-*.timer host/homelab-musicbot-proxy.socket host/notify@.service /etc/systemd/system/
# Refuse Docker start when shared virtiofs mounts are missing: containers would
# otherwise initialise empty root-disk dirs and write into them.
install -d -m 0755 /etc/systemd/system/docker.service.d
printf '[Unit]\nRequiresMountsFor=/mnt/data /mnt/pool /mnt/fast\n' > /etc/systemd/system/docker.service.d/homelab.conf
install -m 644 host/chill-sshd.conf /etc/ssh/sshd_config.d/homelab.conf
sshd -t
printf 'Unattended-Upgrade::Automatic-Reboot "true";\nUnattended-Upgrade::Automatic-Reboot-Time "02:30";\n' > /etc/apt/apt.conf.d/51homelab
ensure_virtiofs() {
  tag=$1
  target=$2
  if grep -Eq "^[^#[:space:]]+[[:space:]]+${target}[[:space:]]" /etc/fstab; then
    grep -Eq "^${tag}[[:space:]]+${target}[[:space:]]+virtiofs[[:space:]]" /etc/fstab ||
      { echo "unexpected $target mapping" >&2; exit 1; }
  else
    echo "$tag $target virtiofs rw,relatime,nofail 0 0" >> /etc/fstab
  fi
}
ensure_virtiofs pve1-fast /mnt/fast
ensure_virtiofs pve1-pool /mnt/pool
ensure_virtiofs pve1-backup /mnt/backup
data_source=/mnt/pool/takeover-primary/r1/mnt/data
if ! grep -Eq '^[^#[:space:]]+[[:space:]]+/mnt/data[[:space:]]' /etc/fstab; then
  echo "$data_source /mnt/data none rbind,nofail,x-systemd.requires-mounts-for=/mnt/pool 0 0" >> /etc/fstab
fi
mkdir -p /mnt/data /mnt/fast /mnt/pool /mnt/backup
mount -a
for target in /mnt/fast /mnt/pool /mnt/data; do mountpoint -q "$target"; done
[ "$data_source" -ef /mnt/data ] || { echo "unexpected /mnt/data source" >&2; exit 1; }
install -d -m 0755 -o 1000 -g 1000 /mnt/fast/jellyfin-cache /mnt/fast/scratch /mnt/fast/imports
install -d -m 0700 /mnt/fast/dumps

printf 'net.ipv4.ip_forward=1\n' > /etc/sysctl.d/99-homelab.conf
sysctl --system > /dev/null

# Humans use Tailscale/private Caddy for admin apps.
# Public app traffic arrives over the wg0 tunnel from the VPS.
# No DNS service here.
# Key-only SSH over both LAN and Tailscale, with Proxmox console fallback.
ufw allow in on eth0 from 192.168.1.0/24 to any port 22 proto tcp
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
for port in 3330 5050 3478; do
  ufw allow in on wg0 from 10.44.0.1 to 10.44.0.2 port "$port" proto tcp
done
for port in 3478 52100:52200; do
  ufw allow in on wg0 from 10.44.0.1 to 10.44.0.2 port "$port" proto udp
done
ufw allow in on tailscale0
# Personal WireGuard hub (wg1, 10.10.0.1/24): public UDP 51820; private app
# ports only through the tunnel. Syncthing GUI is reached via the edge Caddy.
ufw allow in on eth0 to any port 51820 proto udp
for port in 80 443 22000; do
  ufw allow in on wg1 to any port "$port" proto tcp
done
ufw allow in on wg1 to any port 22000 proto udp
ufw allow from 172.18.0.0/16 to any port 8384 proto tcp
ufw --force enable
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
docker network inspect homelab-edge >/dev/null 2>&1 ||
  docker network create --subnet 172.26.0.0/16 homelab-edge
docker network inspect homelab-dashboard >/dev/null 2>&1 ||
  docker network create --internal --subnet 10.253.253.0/29 homelab-dashboard
systemctl reload ssh
systemctl enable --now qemu-guest-agent tailscaled cockpit.socket homelab-firewall-neko.service homelab-musicbot-proxy.socket
for timer in host/homelab-*.timer; do systemctl enable --now "${timer##*/}"; done
# enable --now is a no-op for an already-active oneshot: restart re-applies
# the current wildcard rules after the script or bridges changed.
systemctl restart homelab-firewall-neko.service
# wg0 is the static VPS<->chill-01 tunnel. Keep /etc/wireguard/wg0.conf at
# 0600, then: systemctl enable --now wg-quick@wg0
# wg1 is the personal VPN hub (10.10.0.1/24) moved from debian-01; its config
# and key live host-only in /etc/wireguard/wg1.* (never in git).
# Edge Caddy publishes WG_IP=10.10.0.1, so Docker must wait for wg1 at boot.
install -d -m 0755 /etc/systemd/system/docker.service.d
cat > /etc/systemd/system/docker.service.d/10-wg1.conf <<'EOF'
[Unit]
Wants=wg-quick@wg1.service
After=wg-quick@wg1.service
EOF
# tailscaled is installed and running but unauthenticated: join the tailnet once,
# by hand, then it persists. `--accept-dns=false` keeps the host resolver alone
# (same reason AdGuard went away). Read the IP back for stacks/edge/.env:
#   tailscale up --accept-dns=false --hostname=chill-01 && tailscale ip -4
echo "next: tailscale up, write /etc/homelab.env + stacks/edge/.env, then make deploy"
