#!/bin/bash
# After uploading one homelab-restore-test.jpg and completing the next nightly backup.
set -euo pipefail
umask 077
fail() { echo "$1" >&2; exit 1; }
for mount in /mnt/backup /mnt/data; do
  mountpoint -q "$mount" || fail "Missing recovery mount: $mount"
done
[[ /mnt/data -ef /mnt/pool/takeover-primary/r1/mnt/data ]] || fail 'Wrong data mount'
docker inspect -f '{{.State.Running}}' photos-immich-db-1 | grep -qx true || fail 'Immich DB is not running'
source_dir=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Source}}{{end}}{{end}}' photos-immich-server-1)
[[ $source_dir == /mnt/data/photos ]] || fail 'Unexpected Immich storage'
query="SELECT id, \"originalPath\" FROM asset WHERE \"originalFileName\" = 'homelab-restore-test.jpg' AND \"deletedAt\" IS NULL"
# Reject ambiguous matches and path escapes, rather than silently choosing one.
row=$(docker exec photos-immich-db-1 psql -XAt -U immich -d immich -c "$query" | awk -F'|' 'NF == 2 && $2 !~ /\\/ { print $0 }')
[[ $(printf '%s\n' "$row" | wc -l) == 1 ]] || fail 'Expected exactly one matching asset'
[[ $row =~ ^[0-9a-f-]{36}\|/data/(upload|library)/[a-zA-Z0-9_./-]+$ ]] || fail 'Expected one active homelab-restore-test.jpg with a standard original path'
original=$source_dir/${row#*|/data/}
[[ $(realpath -e "$original") == "$original" && -s $original ]] || fail 'Missing or unsafe original'
expected=$(sha256sum < "$original")
image=$(docker inspect -f '{{.Image}}' photos-immich-db-1)
set -a
# shellcheck source=/dev/null
. /etc/homelab.env
set +a
for repo in local cloud; do (
  if [[ $repo == local ]]; then export RESTIC_REPOSITORY=/mnt/backup/restic; fi
  snapshot=$(restic --no-lock --no-cache snapshots --tag backup-complete --host "$(hostname)" --group-by host --latest 1 --json | python3 -c '
import sys,json
rows=[s for g in json.load(sys.stdin) for s in g["snapshots"]]
if len(rows)!=1 or "backup-partial" in rows[0]["tags"]: sys.exit("Expected one complete backup")
print(rows[0]["id"])')
  actual=$(restic --no-lock --no-cache dump "$snapshot" "$original" | sha256sum)
  [[ $actual == "$expected" ]] || fail "$repo: original mismatch"
  # The image declares an anonymous disk-backed PostgreSQL volume. --rm discards it.
  restored=$(restic --no-lock --no-cache dump "$snapshot" /mnt/fast/dumps/immich.sql | docker run --rm -i \
    --network none --user 999:999 --memory 2g --cpus 1 --pids-limit 128 --cap-drop ALL \
    --security-opt no-new-privileges --tmpfs /tmp:rw,exec,nosuid,nodev,uid=999,gid=999,mode=1777 --entrypoint sh "$image" -ec '
      export PGDATA=/var/lib/postgresql/drill PGHOST=/tmp PGUSER=immich
      initdb -U immich -A trust >/dev/null
      pg_ctl -l "$PGDATA/server.log" -o "-k /tmp -h \"\" -c shared_preload_libraries=vchord.so" -w start >/dev/null
      createdb immich
      psql -Xq -v ON_ERROR_STOP=1 -d immich >/dev/null 2>"$PGDATA/restore.log"
      psql -XAt -d immich -c "$1"
    ' drill "$query")
  # The final query also proves this is a real database row, not an SQL-echoed input.
  [[ $restored == "$row" ]] || fail "$repo: restored asset or path mismatch"
  echo "$repo ${snapshot:0:12}: PostgreSQL asset ID, original path and SHA-256 match"
); done
