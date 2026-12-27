# 3. Data and storage

`malice` owns the disks and shares the needed trees into `chill-01` with
virtiofs. Verify live sources with `findmnt` and `df` before touching them;
current roles are recorded in the storage guide.

- `sdd` 4 TB: mounted at `/mnt/bulk`, bind-mounted at `/mnt/pool`, shared as
  `pve1-pool` to `/mnt/pool`. Holds movies, TV, downloads and the backed-up
  takeover tree. Guest `/mnt/data` is a bind of
  `/mnt/pool/takeover-primary/r1/mnt/data`, not its own disk.
- `sdc` 2 TB: retired primary disk, online but unmounted. Do not mount it as a
  live data source.
- `sdf` 466 GB SSD: host `/mnt/fast/chill-01`, shared as `pve1-fast` to
  `/mnt/fast`. Holds cache, imports, scratch, dumps and personal app data.
  Host-only `/mnt/fast/proxmox` holds VM 100's disk.
- `sdb` 466 GB: host `/mnt/vault`. Holds Proxmox VM dumps only (not shared into
  guests). Proxmox `data` requires it mounted.
- `sda` 1 TB: host `/mnt/backup`, shared as `pve1-backup` to `/mnt/backup`.
  Local restic repository.
- `sde` SSD: Proxmox and `local-lvm`, where VM disks live.

Keep bulk data off `chill-01`'s root disk; it holds Docker images and
`/opt/stacks/*/state`. Delete shared-tree data from the guest when possible:
host-side deletes may not free space until guest caches are released.

Go deeper: [storage guide](../../.omp/skills/homelab-storage/SKILL.md),
[storage migration guardrails](../../RUNBOOK.md#storage-migration-guardrails),
[backup stale](../../RUNBOOK.md#backup-stale).
Next: [Apps and stacks](04-apps.md).
