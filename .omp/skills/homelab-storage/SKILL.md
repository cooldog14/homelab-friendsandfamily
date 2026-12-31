---
name: homelab-storage
description: Use when working on disks, mount sources, virtiofs, quotas, capacity, backups or recovery.
---

## Scope and inventory

Recorded disk roles on `malice`; verify live sources before touching them.

| Disk | Host mount | Share → guest mount | Role |
|---|---|---|---|
| sdd 4 TB | `/mnt/bulk` → bind `/mnt/pool` | `pve1-pool` → `/mnt/pool` | Movies, TV, downloads, and the backed-up takeover tree. |
| sdf 466 GB SSD | `/mnt/fast/chill-01` | `pve1-fast` → `/mnt/fast` | Cache, imports, scratch and dumps. Sibling `proxmox/images/100` is host-only. |
| sda 500 GB (ST500DM009) | `/mnt/vault` | None | Proxmox `data` requires this mount. Host-only `/mnt/vault/dump`, not a guest filesystem. |
| sdb 1 TB (Hitachi HDS721010CLA330) | `/mnt/backup` | `pve1-backup` → `/mnt/backup` | Local restic, backup-only. Replaced the 93%-full `sdc` on 2026-12-31; replaced the failing `sda` WD10TPVT 1 TB on-site. |
| sdc 500 GB (WD5000LPCX) | None | None | Retired unmounted spare (previous local restic disk). |
| sde SSD | Proxmox and `local-lvm` | VM disks | Keep bulk data off chill-01 root, which holds images and `/opt/stacks/*/state`. |

Guest `/mnt/data` is a bind from `/mnt/pool/takeover-primary/r1/mnt/data`. On the host, takeover `media/music` is bound read-only over `/mnt/pool/media/music`; `/mnt/bulk/media/music` follows.

[Chill backup](../../../host/backup.sh) writes nightly offsite and local restic snapshots of `/opt`, `/mnt/fast/dumps`, `/mnt/fast/personal`, `/mnt/data`, `/etc` and `/root/.ssh`. `backup_and_prune` excludes the live database files (Filebrowser bbolt, Jellyfin `jellyfin.db`/`playback_reporting.db`/`library.db`, IntroSkipper v2 and caches, Palco cache, AIOStreams `db.sqlite`, Codetta SQLite, Stirling config, Suwayomi state), slskd incomplete, movies/TV, Immich DB/model cache and Prometheus TSDB. Music review and curated `messy` stay included. The script pulls VPS config (including CrowdSec), creates the Immich SQL dump and live SQLite dumps (including `/mnt/data/apps/notes/notes.db` → `notes.db`, Jellyfin `jellyfin.db`/`playback_reporting.db`/`jellyfin-introskipper.db`, AIOStreams `aiostreams.db`, Codetta `library-added.sqlite3`), copies Filebrowser bbolt consistently, and pauses Suwayomi and Stirling for atomic archives. Use the script's dump list, not live files, to identify consistent database recovery artifacts. Both repositories include completed slskd staging (`/mnt/data/media/music/inbox/slskd/complete`) since the 1 TB local backup disk went live on 2026-12-31.

[Retention](../../../host/homelab-restic-retention) separates the newest three complete and three partial generations, protects `restore-verified` even during legacy cleanup, and retains unclassified history until three complete generations exist. Prefer `backup-complete` for restores. [Restic check](../../../host/homelab-restic-check) reads 5% weekly. [Malice backup](../../../host/malice-restic-backup) runs nightly at 04:45 to Hetzner S3 (host `/etc`, `/etc/pve`, `/root`, `/usr/local/sbin`); [weekly check](../../../host/malice-restic-check.timer) samples 5%.

Cloud bucket `backupbackup` (shared by chill and malice on Hetzner `hel1`) has
versioning, 30-day noncurrent-version expiry and a bucket policy since
2026-12-27. Hosts use dedicated `homelab-chill` / `homelab-malice` keys; the
policy denies them (and `towa`) permanent version deletion and bucket-config
changes (`homelab-admin` alone can change settings). No object lock
(unavailable on an existing bucket). Keep the admin and host credentials in an
independent password manager/offline recovery; `make restore-immich` checks a
disposable photo across both repositories once uploaded and captured in a
complete snapshot.

- Proxmox `weekly-vault` backs up VM disks Sundays 03:30 Paris, zstd, **keep-last 6 per guest**. Budget space for the next run before pruning; no manual deletion. No dedicated data backups for Musicbot by owner decision; see [recovery policy](../../../RUNBOOK.md#recovery-policy). A whole-VM archive is not coverage for virtiofs data.

## Hard rule: data placement

Never store persistent app data in the wrong path. Before adding, splitting or moving any app:

- **User/durable app data** goes only under `/mnt/data/apps/<app>/` on the pool bind. Private directories are mode `0700` with the container's UID/GID; create them in `stacks/prepare-dirs.sh`.
- **Stack/service state** goes under `/opt/stacks/<stack>/state/`. Standalone app repos may keep code and host-only `.env` under `/opt/<app>/`, but **never user data there** — `/opt/notes/state` was the 2026-12-28 mistake; moved to `/mnt/data/apps/notes`. `/opt` is VM root disk.
- **Caches/scratch** go under `/mnt/fast/<app>-cache`, not `/mnt/data`.
- **Compose mounts:** use absolute `/mnt/data/apps/<app>:/...`; never `./state` for user data.
- **SQLite:** every persistent DB needs a `sql_backup` line in `host/backup.sh` writing `$DUMP_DIR/<name>.db`, plus a restic `--exclude` for the live DB and its `-wal`/`-shm` files; restore from dumps, never live WAL files. After any change verify `.backup` + `PRAGMA quick_check`. H2/user-config archives use a brief container pause plus an atomic tar (Stirling, Suwayomi).
- **Markdown notes:** `# Title` is the first line.
- **Before starting:** check `findmnt -T /mnt/data`, `stat` owner/mode, and update `prepare-dirs.sh`, `host/backup.sh`, and the owning skill in the same change.

## Before changing

Use `findmnt -T /mnt/data` on chill-01 and `findmnt -T /mnt/pool` plus `df -h` on the affected host/guest. Confirm source, bind and capacity; an existing directory or similar file counts do not prove a mount. Reconcile any mismatch before a disk operation. See [migration guardrails](../../../RUNBOOK.md#storage-migration-guardrails) and [virtiofs space recovery](../../../RUNBOOK.md#lesson-2026-09-21-host-side-deletes-on-virtiofs-shares-dont-free-space).

## Verify

After authorized changes check the mount graph and affected workload from the guest. For backup failures use [backup stale](../../../RUNBOOK.md#backup-stale): check latest snapshot scope/freshness, mount prerequisites and expected dump files without printing secrets. Use [`make restore-test`](../../../Makefile) only for an authorized drill; it restores selected config and dumps to scratch and validates them, not an entire service recovery. See the [recorded drill](../../../RUNBOOK.md#drill-2026-09-29-restore-test-ok).
