# 7. Backups and recovery

Availability is best effort, not high availability: one hypervisor, one app VM
and one VPS. Recovery is manual. RPO is the latest successful nightly backup;
downloads, movies, TV and raw music staging are excluded by design.

Nightly `homelab-backup` writes local and offsite restic snapshots of `/opt`,
`/mnt/fast/dumps`, `/mnt/fast/personal`, `/mnt/data`, `/etc` and `/root/.ssh`.
It dumps or consistently copies databases before the snapshot, including
Immich SQL, live SQLite dumps (Jellyfin, Codetta, Gotify, Notes, Vaultwarden,
FreshRSS), the Filebrowser bbolt file and a paused Stirling config archive.
The VPS pull includes Caddy, nftables, WireGuard and CrowdSec configuration.
The retention script keeps three complete and three partial generations and
protects `restore-verified` snapshots. `homelab-backup-watchdog` alerts at 48
hours and the weekly restic check reads 5% of the data.

`malice-restic-backup` runs nightly at 04:45 to Hetzner S3 for the hypervisor
(`/etc`, `/etc/pve`, `/root`, `/usr/local/sbin`) with a weekly check. Bucket
`backupbackup` has versioning, 30-day noncurrent expiry and a bucket policy
restricting host keys; only `homelab-admin` can change bucket settings. There
is no object lock, so keep admin and host credentials in an independent
password manager or offline recovery.

Proxmox `weekly-vault` dumps every guest Sunday at 03:30 Paris with zstd and
keep-last 6 per guest, on host-only `/mnt/vault/dump`. A whole-VM archive is
not coverage for virtiofs data. Musicbot has no dedicated data-backup
guarantee by owner decision.

Recovery policy:

- Malice has a CyberPower UPS on USB managed by NUT, with a verified clean
  shutdown path (`upsmon -c fsd` stops the guests and the host). After a real
  power cut, check host mounts and filesystem errors before guest writes,
  then SMART, database recovery, failed units and external probes. Test
  battery runtime once before counting on it.
- Restore VM archives to a spare ID with no NIC, passthrough, shared storage,
  cloud-init or autostart before boot. Export only `/mnt/fast/chill-01` as
  `pve1-fast`, never the whole SSD.
- For a real restore, use the same snapshot for database and files, restore to
  private scratch, load SQL into an isolated matching database, run SQLite
  integrity checks and match a populated row to the file by size and hash.
- Check `df -B1 /mnt/vault` on malice against the last full generation before
  the Sunday run. Never delete archives to silence an alert.

Go deeper: [storage guide](../../.omp/skills/homelab-storage/SKILL.md),
[recovery policy](../../RUNBOOK.md#recovery-policy),
[service expectations](../../RUNBOOK.md#service-expectations),
[backup protection review](../../RUNBOOK.md#backup-protection-review-2026-12-23-updated-2026-12-27),
[backup stale](../../RUNBOOK.md#backup-stale).
Next: [Monitoring](08-monitoring.md).
