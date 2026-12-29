#!/bin/sh
# Nightly restic. Dump live DBs first, else a restore is a coin flip.
# Success stays silent. A hard failure is owned by OnFailure=notify@; the
# alert() helper below is only for fail-open, partial failures where the unit
# still exits 0. Never alert twice for one event.
set -eu
repo_writable() {
  dir=$1
  [ -d "$dir" ] || return 1
  probe="$dir/.homelab-write-test.$$"
  if ( : > "$probe" ) 2>/dev/null; then rm -f "$probe"; return 0; fi
  return 1
}
if [ "${1:-}" = "--self-check" ]; then
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  repo_writable "$tmp" || exit 1
  ! repo_writable "$tmp/missing" || exit 1
  if [ "$(id -u)" -ne 0 ]; then
    mkdir "$tmp/readonly"
    chmod 500 "$tmp/readonly"
    ! repo_writable "$tmp/readonly" || exit 1
  fi
  echo "backup self-check ok"
  exit 0
fi
# Opt in only after the retention preview has been reviewed.
apply_retention=${HOMELAB_BACKUP_APPLY_RETENTION:-0}
# systemd oneshot has no HOME/XDG_CACHE_HOME; restic needs a cache dir.
export HOME="${HOME:-/root}"
export XDG_CACHE_HOME="${XDG_CACHE_HOME:-/root/.cache}"
# /etc/homelab.env lives on the host, not in git
set -a
# shellcheck source=/dev/null
. /etc/homelab.env
set +a
if ! mountpoint -q /mnt/data || ! mountpoint -q /mnt/pool ||
  ! source_identity=$(stat -c %d:%i /mnt/pool/takeover-primary/r1/mnt/data) ||
  ! mounted_identity=$(stat -c %d:%i /mnt/data) ||
  [ "$source_identity" != "$mounted_identity" ]; then
  echo "backup: /mnt/data is not the expected takeover bind" >&2
  exit 1
fi
mountpoint -q /mnt/fast
DUMP_DIR=/mnt/fast/dumps
mkdir -p "$DUMP_DIR"
chmod 700 "$DUMP_DIR"

log() { printf '[%s] %s\n' "$(date -Is)" "$*"; }
alert() {
  printf 'url = %s\n' "${ALERT_URL:-}" | \
    curl -fsS --config - -X POST -F "message=$1" -F "priority=5" > /dev/null ||
    logger -p user.err "homelab alert delivery failed: $1"
}

# VPS pull (Caddy, nftables, WireGuard identity, CrowdSec config) so restic carries it to cloud.
# Fail-open: a dark VPS must not kill the home backup. Data never lands in git.
# Pull into a temp dir and swap only on full success: deleting the old
# WireGuard copy first left no rollback identity if the scp then failed.
VPS_BAK=/opt/vps-backup
mkdir -p "$VPS_BAK"
VPS_SSH="ssh -i /root/.ssh/vps-backup -p 4522 -o BatchMode=yes -o ConnectTimeout=15 root@194.58.47.21"
VPS_TMP=$(mktemp -d "$VPS_BAK/.pull.XXXXXX")
chmod 700 "$VPS_TMP"
VPS_PULL_FAILED=
if $VPS_SSH "sudo cat /etc/caddy/Caddyfile" > "$VPS_TMP/Caddyfile" 2>/dev/null \
&& $VPS_SSH "sudo cat /etc/nftables.conf" > "$VPS_TMP/nftables.conf" 2>/dev/null \
&& scp -i /root/.ssh/vps-backup -P 4522 -o BatchMode=yes -o ConnectTimeout=15 -r \
  "root@194.58.47.21:/etc/wireguard" \
  "root@194.58.47.21:/etc/caddy/sites" \
  "root@194.58.47.21:/etc/nftables.d" \
  "root@194.58.47.21:/etc/crowdsec" \
  "$VPS_TMP/" 2>/dev/null; then
  chmod 700 "$VPS_BAK" "$VPS_TMP" "$VPS_TMP/wireguard" "$VPS_TMP/sites" "$VPS_TMP/nftables.d" "$VPS_TMP/crowdsec" "$VPS_TMP/crowdsec/bouncers" 2>/dev/null
  chmod 600 "$VPS_TMP/Caddyfile" "$VPS_TMP/nftables.conf" 2>/dev/null
  chmod 600 "$VPS_TMP/wireguard/"* "$VPS_TMP/sites/"* "$VPS_TMP/nftables.d/"* "$VPS_TMP/crowdsec/"*.yaml "$VPS_TMP/crowdsec/bouncers/"*.yaml 2>/dev/null || true
  rm -rf "$VPS_BAK/wireguard" "$VPS_BAK/sites" "$VPS_BAK/nftables.d" "$VPS_BAK/crowdsec"
  mv "$VPS_TMP/Caddyfile" "$VPS_TMP/nftables.conf" "$VPS_BAK"/
  mv "$VPS_TMP/wireguard" "$VPS_BAK/wireguard"
  mv "$VPS_TMP/sites" "$VPS_BAK/sites"
  mv "$VPS_TMP/nftables.d" "$VPS_BAK/nftables.d"
  mv "$VPS_TMP/crowdsec" "$VPS_BAK/crowdsec"
  rmdir "$VPS_TMP"
  log "vps pull ok"
else
  VPS_PULL_FAILED=1
  rm -rf "$VPS_TMP"
  log "vps pull FAILED (continuing backup without it)"
  # Fail-open for data, fail-loud for awareness: a config drift during a VPS outage
  # would otherwise vanish silently. Never fail the backup over this.
  alert "extraction VPS ÉCHOUÉE sur $(hostname) (sauvegarde poursuivie sans la config VPS)"
fi

PG_FAILED=
pg_dump_container() {
  container=$1
  out=$2
  if ! docker exec "$container" sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$out.new" \
    || [ ! -s "$out.new" ] \
    || ! grep -q "PostgreSQL database dump" "$out.new" \
    || ! mv -T -- "$out.new" "$out"; then
    rm -f "$out.new"
    log "postgres dump FAILED (continuing): $container"
    PG_FAILED="${PG_FAILED}${PG_FAILED:+, }$container"
    return 1
  fi
  log "postgres dump ok: $out"
}
pg_dump_container photos-immich-db-1 "$DUMP_DIR/immich.sql" || true
# SQLite hot-backup: raw restic copies of live sqlite files can be corrupt.
# Every dump is written aside, integrity-checked, then swapped only on success.
# A failure alerts and continues; the previous good dump remains untouched.
SQLITE_FAILED=
sql_backup() {
  src=$1
  out=$2
  tmp="$out.new"
  rm -f "$tmp"
  if [ ! -f "$src" ]; then
    log "sqlite dump FAILED (missing): $src"
    SQLITE_FAILED="${SQLITE_FAILED}${SQLITE_FAILED:+, }$src(missing)"
  elif timeout 120 sqlite3 "$src" ".backup '$tmp'" 2>/dev/null \
    && [ -s "$tmp" ] \
    && sqlite3 "$tmp" "PRAGMA quick_check;" 2>/dev/null | grep -qx ok \
    && mv -T -- "$tmp" "$out"; then
    log "sqlite dump ok: $out"
  else
    log "sqlite dump FAILED (continuing): $src"
    rm -f "$tmp"
    SQLITE_FAILED="${SQLITE_FAILED}${SQLITE_FAILED:+, }$src"
  fi
}
# Paused containers must be resumed even if the backup aborts mid-dump.
QUIESCE_FAILED=
SUWAYOMI_PAUSED=
FB_PAUSED=
JELLYFIN_PAUSED=
STIRLING_PAUSED=
cleanup_live_state() {
  if [ "$FB_PAUSED" != "" ]; then
    docker unpause "$FB_PAUSED" >/dev/null 2>&1 || {
      log "FAILED to unpause $FB_PAUSED"
      alert "$FB_PAUSED reste en pause sur $(hostname)"
    }
  fi
  if [ "$SUWAYOMI_PAUSED" = 1 ]; then
    docker unpause media-suwayomi-1 >/dev/null 2>&1 || {
      log "FAILED to unpause media-suwayomi-1"
      alert "media-suwayomi-1 reste en pause sur $(hostname)"
    }
  fi
  if [ "$JELLYFIN_PAUSED" = 1 ]; then
    docker unpause media-jellyfin-1 >/dev/null 2>&1 || {
      log "FAILED to unpause media-jellyfin-1"
      alert "media-jellyfin-1 reste en pause sur $(hostname)"
    }
  fi
  if [ "$STIRLING_PAUSED" = 1 ]; then
    docker unpause docs-stirling-pdf-1 >/dev/null 2>&1 || {
      log "FAILED to unpause docs-stirling-pdf-1"
      alert "docs-stirling-pdf-1 reste en pause sur $(hostname)"
    }
  fi
}
trap cleanup_live_state EXIT
# NOTE: filebrowser's bbolt files are not SQLite; their raw restic copies are
# outside the SQLite dump path. Dump the SQLite side of each Filebrowser.
sql_backup /opt/stacks/apps/state/filebrowser-quantum/database.sqlite "$DUMP_DIR/filebrowser-quantum.sqlite"

sql_backup /opt/stacks/media/state/slskd/data/transfers.db "$DUMP_DIR/slskd-transfers.db"
sql_backup /opt/stacks/media/state/slskd/data/events.db "$DUMP_DIR/slskd-events.db"
sql_backup /opt/stacks/media/state/slskd/data/messaging.db "$DUMP_DIR/slskd-messaging.db"
sql_backup /opt/stacks/media/state/slskd/data/search.db "$DUMP_DIR/slskd-search.db"
# Codetta keeps user listening state, verified/added albums and MusicBrainz
# fingerprints in /config. Its library index is disposable and rebuilt from
# the music files, so it is excluded rather than dumped.
sql_backup /opt/stacks/media/state/codetta/config/listening.sqlite3 "$DUMP_DIR/codetta-listening.sqlite3"
sql_backup /opt/stacks/media/state/codetta/config/musicbrainz-refresh.sqlite3 "$DUMP_DIR/codetta-musicbrainz-refresh.sqlite3"
sql_backup /opt/stacks/media/state/codetta/config/library-added.sqlite3 "$DUMP_DIR/codetta-library-added.sqlite3"
sql_backup /opt/stacks/media/state/aiostreams/data/db.sqlite "$DUMP_DIR/aiostreams.db"
# Jellyfin writes continuously; pause it only for the SQLite dumps.
# jellyfin.db is authoritative; playback_reporting.db holds watch history.
# introskipper.db holds skip segments; library.db is a zero-byte legacy artifact.
if docker inspect -f '{{.State.Running}}' media-jellyfin-1 2>/dev/null | grep -qx true; then
  if docker pause media-jellyfin-1 >/dev/null 2>&1; then
    JELLYFIN_PAUSED=1
  else
    QUIESCE_FAILED="${QUIESCE_FAILED}${QUIESCE_FAILED:+, }jellyfin-pause"
  fi
fi
sql_backup /opt/stacks/media/state/jellyfin-config/data/jellyfin.db "$DUMP_DIR/jellyfin.db"
sql_backup /opt/stacks/media/state/jellyfin-config/data/playback_reporting.db "$DUMP_DIR/jellyfin-playback-reporting.db"
sql_backup /opt/stacks/media/state/jellyfin-config/data/introskipper/introskipper-v2.db "$DUMP_DIR/jellyfin-introskipper.db"
if [ -s /opt/stacks/media/state/jellyfin-config/data/library.db ]; then
  sql_backup /opt/stacks/media/state/jellyfin-config/data/library.db "$DUMP_DIR/jellyfin-library.db"
fi
if [ "$JELLYFIN_PAUSED" = 1 ]; then
  JELLYFIN_PAUSED=
  if docker unpause media-jellyfin-1 >/dev/null 2>&1; then
    log "jellyfin resumed"
  else
    QUIESCE_FAILED="${QUIESCE_FAILED}${QUIESCE_FAILED:+, }jellyfin-resume"
    log "jellyfin unpause FAILED"
  fi
fi
sql_backup /opt/stacks/observability/state/gotify/gotify.db "$DUMP_DIR/gotify.db"
# Notes app (standalone repo at /opt/notes): user data on the /mnt/data bind.
sql_backup /mnt/data/apps/notes/notes.db "$DUMP_DIR/notes.db"
# Personal stack (moved from debian-01): consistent SQLite dumps.
sql_backup /mnt/data/apps/vaultwarden/db.sqlite3 "$DUMP_DIR/vaultwarden.db"
for db in /mnt/data/apps/freshrss/users/*/db.sqlite; do
  [ -f "$db" ] || continue
  user=$(basename "$(dirname "$db")")
  sql_backup "$db" "$DUMP_DIR/freshrss-$user.db"
done
if [ -n "$PG_FAILED" ] || [ -n "$SQLITE_FAILED" ]; then
  log "database dump incomplete: PG=[$PG_FAILED] SQLite=[$SQLITE_FAILED] (backup continuing; final status decides the alert)"
fi

# bbolt cannot be dumped with sqlite3. Pause each Filebrowser just long enough
# for a consistent copy, then resume it before the potentially long restic run.
filebrowser_bolt_copy() {
  container=$1
  src=$2
  out=$3
  if docker inspect -f '{{.State.Running}}' "$container" 2>/dev/null | grep -qx true; then
    if docker pause "$container" >/dev/null 2>&1; then
      FB_PAUSED=$container
    else
      QUIESCE_FAILED="${QUIESCE_FAILED}${QUIESCE_FAILED:+, }${container}-pause"
      return
    fi
  fi
  if cp -a "$src" "$out.new" && [ -s "$out.new" ] &&
    mv -T -- "$out.new" "$out"; then
    log "filebrowser state copied: $out"
  else
    rm -f "$out.new"
    QUIESCE_FAILED="${QUIESCE_FAILED}${QUIESCE_FAILED:+, }${container}-copy"
  fi
  if [ "$FB_PAUSED" = "$container" ]; then
    FB_PAUSED=
    if ! docker unpause "$container" >/dev/null 2>&1; then
      QUIESCE_FAILED="${QUIESCE_FAILED}${QUIESCE_FAILED:+, }${container}-resume"
    fi
  fi
}
filebrowser_bolt_copy apps-filebrowser-1 /opt/stacks/apps/state/filebrowser-quantum/database.db "$DUMP_DIR/filebrowser-quantum.boltdb"

# Suwayomi uses H2, which cannot be hot-copied with sqlite3; pause only long
# enough for an atomic tar.
if docker inspect -f '{{.State.Running}}' media-suwayomi-1 2>/dev/null | grep -qx true; then
  if docker pause media-suwayomi-1 >/dev/null 2>&1; then
    SUWAYOMI_PAUSED=1
  else
    QUIESCE_FAILED="${QUIESCE_FAILED}${QUIESCE_FAILED:+, }suwayomi-pause"
  fi
fi
suwayomi_tar="$DUMP_DIR/suwayomi-state.tar"
if tar -C /mnt/data/apps/suwayomi -cf "$suwayomi_tar.new" .; then
  chmod 600 "$suwayomi_tar.new"
  mv "$suwayomi_tar.new" "$suwayomi_tar"
  log "suwayomi archive ok"
else
  rm -f "$suwayomi_tar.new"
  QUIESCE_FAILED="${QUIESCE_FAILED}${QUIESCE_FAILED:+, }suwayomi-archive"
  log "suwayomi archive FAILED (previous archive retained if present)"
fi
if [ "$SUWAYOMI_PAUSED" = 1 ]; then
  SUWAYOMI_PAUSED=
  if docker unpause media-suwayomi-1 >/dev/null 2>&1; then
    log "suwayomi resumed"
  else
    QUIESCE_FAILED="${QUIESCE_FAILED}${QUIESCE_FAILED:+, }suwayomi-resume"
    log "suwayomi unpause FAILED"
  fi
fi

# Stirling's H2 database lives in config; pause only long enough for one
# atomic config archive (the versioned DB filename changes across upgrades).
if docker inspect -f '{{.State.Running}}' docs-stirling-pdf-1 2>/dev/null | grep -qx true; then
  if docker pause docs-stirling-pdf-1 >/dev/null 2>&1; then
    STIRLING_PAUSED=1
  else
    QUIESCE_FAILED="${QUIESCE_FAILED}${QUIESCE_FAILED:+, }stirling-pause"
  fi
fi
stirling_tar="$DUMP_DIR/stirling-config.tar"
if tar -C /mnt/data/apps/stirling -cf "$stirling_tar.new" config; then
  chmod 600 "$stirling_tar.new"
  mv -T -- "$stirling_tar.new" "$stirling_tar"
  log "stirling archive ok"
else
  rm -f "$stirling_tar.new"
  QUIESCE_FAILED="${QUIESCE_FAILED}${QUIESCE_FAILED:+, }stirling-archive"
  log "stirling archive FAILED (previous archive retained if present)"
fi
if [ "$STIRLING_PAUSED" = 1 ]; then
  STIRLING_PAUSED=
  if docker unpause docs-stirling-pdf-1 >/dev/null 2>&1; then
    log "stirling resumed"
  else
    QUIESCE_FAILED="${QUIESCE_FAILED}${QUIESCE_FAILED:+, }stirling-resume"
    log "stirling unpause FAILED"
  fi
fi

if [ -n "$QUIESCE_FAILED" ]; then
  log "live-state quiesce incomplete: $QUIESCE_FAILED (backup continuing; final status decides the alert)"
fi

# A run may save an incomplete snapshot even when restic exits nonzero.
# Never create a snapshot tagged complete; promote only after clean reads.
repository_failed=
run_partial="${PG_FAILED}${SQLITE_FAILED}${QUIESCE_FAILED}${VPS_PULL_FAILED}"
backup_repository() {
  scope=${1:-offsite}
  read_failed=0
  # A reboot during a run leaves restic locks behind; unlock drops stale locks only.
  restic unlock > /dev/null 2>&1 || log "restic unlock failed; continuing"
  set --
  if [ "$scope" = local ]; then
    # shortcut: the 500 GB local disk (~457 GiB) cannot hold the ~487 GiB full
    # snapshot; cloud keeps completed slskd downloads, local skips them.
    # Restore full local coverage once the disk is replaced or inbox is imported.
    set -- --exclude /mnt/data/media/music/inbox/slskd/complete
  fi
  # /mnt/data covers the takeover tree; live database internals are excluded
  # because the consistent dumps above are the restore source.
  if restic backup --tag backup-partial "$@" /opt "$DUMP_DIR" /mnt/data /mnt/fast/personal /etc /root/.ssh \
    --exclude /opt/stacks/apps/state/filebrowser-quantum/database.db \
    --exclude /opt/stacks/media/state/codetta/config/listening.sqlite3 \
    --exclude '/opt/stacks/media/state/codetta/config/listening.sqlite3-*' \
    --exclude /opt/stacks/media/state/codetta/config/musicbrainz-refresh.sqlite3 \
    --exclude '/opt/stacks/media/state/codetta/config/musicbrainz-refresh.sqlite3-*' \
    --exclude /opt/stacks/media/state/codetta/config/library-index.sqlite3 \
    --exclude '/opt/stacks/media/state/codetta/config/library-index.sqlite3-*' \
    --exclude /opt/stacks/media/state/codetta/config/library-added.sqlite3 \
    --exclude '/opt/stacks/media/state/codetta/config/library-added.sqlite3-*' \
    --exclude /opt/stacks/media/state/aiostreams/data/db.sqlite \
    --exclude '/opt/stacks/media/state/aiostreams/data/db.sqlite-*' \
    --exclude /opt/stacks/media/state/jellyfin-config/data/jellyfin.db \
    --exclude '/opt/stacks/media/state/jellyfin-config/data/jellyfin.db-*' \
    --exclude /opt/stacks/media/state/jellyfin-config/data/library.db \
    --exclude '/opt/stacks/media/state/jellyfin-config/data/library.db-*' \
    --exclude /opt/stacks/media/state/jellyfin-config/data/playback_reporting.db \
    --exclude '/opt/stacks/media/state/jellyfin-config/data/playback_reporting.db-*' \
    --exclude /opt/stacks/media/state/jellyfin-config/data/introskipper/introskipper-v2.db \
    --exclude '/opt/stacks/media/state/jellyfin-config/data/introskipper/introskipper-v2.db-*' \
    --exclude /opt/stacks/media/state/jellyfin-config/data/introskipper/introskipper-cache.db \
    --exclude '/opt/stacks/media/state/jellyfin-config/data/introskipper/introskipper-cache.db-*' \
    --exclude /opt/stacks/media/state/jellyfin-config/data/Palco/cache.db \
    --exclude '/opt/stacks/media/state/jellyfin-config/data/Palco/cache.db-*' \
    --exclude /mnt/data/apps/stirling/config \
    --exclude /mnt/data/apps/suwayomi \
    --exclude /mnt/data/media/music/inbox/slskd/incomplete \
    --exclude /mnt/data/media/movies \
    --exclude /mnt/data/media/tv \
    --exclude /opt/stacks/photos/state/immich/db \
    --exclude /opt/stacks/photos/state/immich/model-cache \
    --exclude /opt/stacks/observability/state/prometheus --json > "$backup_result"; then
    snapshot=$(python3 - "$backup_result" <<'PY'
import json
import re
import sys

with open(sys.argv[1]) as stream:
    for line in stream:
        event = json.loads(line)
        if event.get("message_type") == "summary":
            snapshot = event.get("snapshot_id", "")
            if re.fullmatch(r"(?:[0-9a-f]{8}|[0-9a-f]{64})", snapshot):
                print(snapshot)
                sys.exit(0)
sys.exit("missing restic backup snapshot ID")
PY
    ) || return 1
    log "snapshot $snapshot saved before classification"
    if [ -z "$run_partial" ]; then
      restic tag --add backup-complete --remove backup-partial "$snapshot" || return 1
    fi
  else
    rc=$?
    if [ "$rc" -ne 3 ]; then
      log "restic backup failed (exit $rc)"
      return "$rc"
    fi
    read_failed=3
    log "restic read errors (exit 3); snapshot remains partial"
  fi
  if [ "${RESTIC_PRUNE:-1}" = 1 ]; then
    if [ "$apply_retention" = 1 ]; then
      /usr/local/bin/homelab-restic-retention || return 1
    else
      log "retention preview only; no snapshots will be pruned"
      /usr/local/bin/homelab-restic-retention --dry-run || return 1
    fi
  fi
  return "$read_failed"
}

# DELIBERATE OMISSIONS: movies and TV are re-downloadable bulk media (and live
# on /mnt/pool, not /mnt/data, so those excludes are belt-and-braces);
# slskd/incomplete holds transient chunks.
# messy (65G raw-intake archive) and media/downloads (music review queue) ARE
# backed up since the 2026-10-16 sdc failure: hand-curated, irreplaceable,
# and static enough that restic dedup makes them near-free after one pass.
# (Sep 27 exclusion nearly lost both; only a retained Sep 27 cloud snapshot
# saved them. Never exclude curated archives to save one-time upload.)
# Append-only mode neither promotes tags (which rewrites snapshot metadata)
# nor prunes. Its snapshots remain unverified for automatic restore selection.
backup_result=$(mktemp)
trap 'rm -f "$backup_result"; cleanup_live_state' EXIT
if ! backup_repository; then
  repository_failed=offsite
  log "offsite repository failed; attempting local backup"
fi

# Local restic drive (500GB, host /mnt/backup, guest via pve1-backup virtiofs).
# Never mkdir past this point unguarded: a repo on the root disk would fill it.
if ! mountpoint -q /mnt/backup; then
  log "local restic mount missing: /mnt/backup"
  repository_failed="${repository_failed}${repository_failed:+, }local"
elif ! repo_writable /mnt/backup/restic; then
  log "local restic repository is not writable: /mnt/backup/restic"
  repository_failed="${repository_failed}${repository_failed:+, }local"
elif ! (export RESTIC_REPOSITORY=/mnt/backup/restic; backup_repository local); then
  repository_failed="${repository_failed}${repository_failed:+, }local"
  log "local repository failed; initialize it explicitly if this is a new disk"
fi
if [ -n "$PG_FAILED$SQLITE_FAILED$QUIESCE_FAILED$repository_failed" ]; then
  log "backup completed INCOMPLETE: PG=[$PG_FAILED] SQLite=[$SQLITE_FAILED] quiesce=[$QUIESCE_FAILED] repositories=[$repository_failed] (OnFailure=notify@ owns the page)"
  exit 1
fi
# VPS config failures are already alerted directly. The data snapshot is
# useful, but it doesn't advance the complete-backup watchdog.
if [ -n "$VPS_PULL_FAILED" ]; then exit 0; fi
# Success marker for the watchdog timer (a disabled timer fails silently otherwise).
mkdir -p /var/lib && date -Is > /var/lib/homelab-backup.last-ok
