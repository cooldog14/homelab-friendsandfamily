#!/bin/sh
set -eu
umask 077
set -a
# shellcheck source=/dev/null
. /etc/homelab.env
set +a
mountpoint -q /mnt/backup
scratch=$(mktemp -d /opt/restore-test.XXXXXXXX)
trap 'rm -rf -- "$scratch"' EXIT
for repo in cloud local; do
  if [ "$repo" = local ]; then export RESTIC_REPOSITORY=/mnt/backup/restic; fi
  dest=$scratch/$repo
  # Pin the complete generation across all steps. Never fall back to partials.
  snapshot=$(restic --no-lock --no-cache snapshots --tag backup-complete --host "$(hostname)" --group-by host --latest 1 --json | python3 -c '
import json,sys
rows=[snap for group in json.load(sys.stdin) for snap in group["snapshots"]]
if len(rows)!=1 or "backup-partial" in rows[0]["tags"]: sys.exit("expected one complete backup")
print(rows[0]["id"])')
  restic --no-lock --no-cache restore "$snapshot" --target "$dest" \
    --include /mnt/fast/dumps/immich.sql \
    --include /mnt/fast/dumps/gotify.db \
    --include /etc/homelab.env \
    --include /opt/vps-backup/Caddyfile --include /opt/vps-backup/nftables.conf \
    --include /opt/vps-backup/sites --include /opt/vps-backup/nftables.d >/dev/null
  grep -q 'PostgreSQL database dump complete' "$dest/mnt/fast/dumps/immich.sql"
  file=$dest/mnt/fast/dumps/gotify.db
  test -s "$file"
  test "$(sqlite3 -readonly "$file" 'PRAGMA integrity_check;')" = ok
  grep -Eq '^[A-Z0-9_]+=' "$dest/etc/homelab.env"
  grep -Fq 'import /etc/caddy/sites/*.caddy' "$dest/opt/vps-backup/Caddyfile"
  grep -q homelab_nat "$dest/opt/vps-backup/nftables.conf"
  test -s "$dest/opt/vps-backup/nftables.d/homelab_nat.conf"
  test -s "$dest/opt/vps-backup/nftables.d/homelab_firewall.conf"
  test -s "$dest/opt/vps-backup/sites/health.caddy"
  test -s "$dest/opt/vps-backup/sites/1x8.caddy"
  restic --no-lock --no-cache ls --json "$snapshot" /mnt/data /etc/wireguard /opt/vps-backup/wireguard | python3 -c '
import json,sys
sizes={item.get("path"):item.get("size",0) for item in map(json.loads,sys.stdin)}
if "/mnt/data/photos" not in sizes or not sizes.get("/etc/wireguard/wg0.conf"): sys.exit("missing recovery paths")
if sizes.get("/opt/vps-backup/wireguard/chill0.conf",0)==0: sys.exit("missing or empty VPS configuration")'
  echo "$repo: complete snapshot smoke test passed"
done
