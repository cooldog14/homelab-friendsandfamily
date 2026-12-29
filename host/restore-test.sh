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
  snapshot=$(restic --no-lock --no-cache snapshots --tag backup-complete --host "$(hostname)" --group-by host --json | python3 -c '
import json,sys
rows=[snap for group in json.load(sys.stdin) for snap in group["snapshots"]]
rows=[snap for snap in rows if "backup-partial" not in snap.get("tags",[])]
if not rows: sys.exit("no complete backup")
print(max(rows, key=lambda snap: snap["time"])["id"])')
  restic --no-lock --no-cache restore "$snapshot" --target "$dest" \
    --include /mnt/fast/dumps/immich.sql \
    --include /mnt/fast/dumps/gotify.db \
    --include /mnt/fast/dumps/jellyfin-playback-reporting.db \
    --include /mnt/fast/dumps/jellyfin-introskipper.db \
    --include /mnt/fast/dumps/aiostreams.db \
    --include /mnt/fast/dumps/codetta-library-added.sqlite3 \
    --include /mnt/fast/dumps/stirling-config.tar \
    --include /etc/homelab.env \
    --include /opt/vps-backup/Caddyfile --include /opt/vps-backup/nftables.conf \
    --include /opt/vps-backup/sites --include /opt/vps-backup/nftables.d \
    --include /opt/vps-backup/crowdsec >/dev/null
  grep -q 'PostgreSQL database dump complete' "$dest/mnt/fast/dumps/immich.sql"
  for db in gotify.db jellyfin-playback-reporting.db jellyfin-introskipper.db aiostreams.db codetta-library-added.sqlite3; do
    file=$dest/mnt/fast/dumps/$db
    test -s "$file"
    test "$(sqlite3 -readonly "$file" 'PRAGMA integrity_check;')" = ok
  done
  test -s "$dest/mnt/fast/dumps/stirling-config.tar"
  tar -tf "$dest/mnt/fast/dumps/stirling-config.tar" | grep -qE '^config/stirling-pdf-DB-[^/]+\.mv\.db$'
  grep -Eq '^[A-Z0-9_]+=' "$dest/etc/homelab.env"
  grep -Fq 'import /etc/caddy/sites/*.caddy' "$dest/opt/vps-backup/Caddyfile"
  grep -q homelab_nat "$dest/opt/vps-backup/nftables.conf"
  test -s "$dest/opt/vps-backup/nftables.d/homelab_nat.conf"
  test -s "$dest/opt/vps-backup/nftables.d/homelab_firewall.conf"
  test -s "$dest/opt/vps-backup/sites/health.caddy"
  test -s "$dest/opt/vps-backup/sites/1x8.caddy"
  grep -q use_wal "$dest/opt/vps-backup/crowdsec/config.yaml.local"
  grep -q '/var/log/caddy/access.log' "$dest/opt/vps-backup/crowdsec/acquis.yaml"
  grep -q nftables_hooks "$dest/opt/vps-backup/crowdsec/bouncers/crowdsec-firewall-bouncer.yaml"
  test -s "$dest/opt/vps-backup/crowdsec/bouncers/crowdsec-firewall-bouncer.yaml.local"
  restic --no-lock --no-cache ls --json "$snapshot" /mnt/data /etc/wireguard /opt/vps-backup/wireguard | python3 -c '
import json,sys
sizes={item.get("path"):item.get("size",0) for item in map(json.loads,sys.stdin)}
if "/mnt/data/photos" not in sizes or not sizes.get("/etc/wireguard/wg0.conf"): sys.exit("missing recovery paths")
if sizes.get("/opt/vps-backup/wireguard/chill0.conf",0)==0: sys.exit("missing or empty VPS configuration")'
  echo "$repo: complete snapshot smoke test passed"
done
