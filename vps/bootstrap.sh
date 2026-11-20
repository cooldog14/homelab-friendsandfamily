#!/bin/sh
# Debian 13 VPS: public Caddy + nftables + static kernel WireGuard
# (chill0: 10.44.0.0/24). Re-running is fine.
set -eu
cd "$(dirname "$0")"

apt-get update
apt-get install -y caddy nftables unattended-upgrades wireguard
# Public edge SSH is key-only: 4522 is internet-exposed, and a password there
# is a brute-force target. The drop-in sorts before sshd_config, and OpenSSH
# uses the first value it reads, so it wins over `PermitRootLogin yes` there.
mkdir -p /etc/ssh/sshd_config.d
printf '%s\n' \
  '# Homelab: key-only. Root may log in with a key, never a password.' \
  'PermitRootLogin prohibit-password' \
  'PasswordAuthentication no' \
  'KbdInteractiveAuthentication no' \
  > /etc/ssh/sshd_config.d/00-homelab-hardening.conf
systemctl reload ssh
mkdir -p /var/log/caddy && chown caddy:caddy /var/log/caddy
mkdir -p /etc/systemd/system/caddy.service.d
cat > /etc/systemd/system/caddy.service.d/homelab.conf <<'EOF'
[Unit]
Wants=wg-quick@chill0.service
After=wg-quick@chill0.service
EOF

install -m 644 Caddyfile /etc/caddy/Caddyfile
mkdir -p /etc/caddy/sites
rm -f /etc/caddy/sites/*.caddy
install -m 644 sites/*.caddy /etc/caddy/sites/
# Log files must exist owned by caddy BEFORE validate/reload: `caddy
# validate` runs as root and creates them root-owned, which then makes
# the reload (running as caddy) fail with permission denied.
touch /var/log/caddy/caddy.log /var/log/caddy/access.log
chown caddy:caddy /var/log/caddy/caddy.log /var/log/caddy/access.log
chmod 600 /var/log/caddy/caddy.log /var/log/caddy/access.log

# Both static tables are their own files: apply without flushing
# /etc/nftables.conf (which carries provider/local and CrowdSec rules).
# Persist via includes once.
mkdir -p /etc/nftables.d
install -m 644 nftables.conf /etc/nftables.d/homelab_nat.conf
install -m 644 nftables-firewall.conf /etc/nftables.d/homelab_firewall.conf
grep -q 'nftables.d/homelab_nat.conf' /etc/nftables.conf \
  || echo 'include "/etc/nftables.d/homelab_nat.conf"' >> /etc/nftables.conf
grep -q 'nftables.d/homelab_firewall.conf' /etc/nftables.conf \
  || echo 'include "/etc/nftables.d/homelab_firewall.conf"' >> /etc/nftables.conf

install -m 755 homelab-traffic-report /usr/local/bin/homelab-traffic-report
install -m 644 homelab-traffic-report.service homelab-traffic-report.timer /etc/systemd/system/

# BBR survives policer/shaper loss (e.g. 30 Mbit/s client caps) far better
# than cubic, which collapses to cwnd 2-3 on loss. qdisc fq is BBR's pair.
printf 'net.ipv4.ip_forward=1\nnet.core.default_qdisc=fq\nnet.ipv4.tcp_congestion_control=bbr\n' > /etc/sysctl.d/99-homelab.conf
printf 'Unattended-Upgrade::Automatic-Reboot "true";\nUnattended-Upgrade::Automatic-Reboot-Time "01:30";\n' > /etc/apt/apt.conf.d/51homelab
echo tcp_bbr > /etc/modules-load.d/homelab-bbr.conf
modprobe tcp_bbr 2>/dev/null || true
sysctl --system > /dev/null

systemctl daemon-reload
systemctl enable --now wg-quick@chill0 nftables
nft -f /etc/nftables.d/homelab_nat.conf
nft -f /etc/nftables.d/homelab_firewall.conf
# The traffic-report timer is installed but stays disabled (live state).
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
systemctl enable --now caddy
systemctl reload caddy
echo "public vhosts live in /etc/caddy/sites; private/admin access uses Tailscale"
