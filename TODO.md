# todo

Current work and follow-ups are at the top. The Archive section is historical,
not current instructions. Current procedures live in [RUNBOOK.md](RUNBOOK.md);
the [documentation tour](docs/README.md) explains the lab.

## Audit follow-ups (2026-12-29; live + repo audit)

DONE 2026-12-29: code fixes deployed to `origin/main` (`c2acf0d` plus the backup self-check follow-up) and live:
- #2 backup pipeline: `host/backup.sh` now checks the local restic repository is writable (fails fast instead of retrying a read-only mount for 4h), pulls `/etc/caddy/sites` and `/etc/nftables.d` from the VPS, and `host/homelab-backup.service` waits for `network-online.target`. `host/backup.sh --self-check` is part of `make check`.
- #3 root disk: removed retired/unused images, old build cache and journal; `chill-01` `/` went from 88% to 56% (34G free). `homelab-docker-prune.service` now prunes unused images/build cache older than 14 days (`-a`, until=336h). Remaining stale state directories under `/opt/stacks/*/state` were not deleted; review before removing.
- #4 Docker isolation: `host/homelab-firewall-neko` now installs `br-+` wildcard blocks for host/LAN/tailnet destinations, an edge-subnet exemption, an established/related return, and no longer exits without rules when `edge_default` is absent. `host/homelab-firewall-neko.timer` refreshes per-bridge cross-bridge rules every 30s; enabled live and exercised (`Result=success`, timer active, wildcard rules present). `homelab-metrics` guards the timer. `make verify` passed.
- #5 VPS log redaction: `vps/Caddyfile` now also redacts `apiKey`, `Secret`, `secret`, `pass`, `password` in both the error and access filters; verified live with a test QuickConnect query (no plaintext in log). Drained current logs and removed the rotated log containing old secrets.
- #6 VPS config backup: refreshed `/opt/vps-backup` on chill with current Caddyfile, all six `sites/*.caddy`, `wireguard/*`, `/etc/nftables.conf` and `/etc/nftables.d/*`; removed retired `vps.env` and `state/wg-easy`. `host/restore-test.sh` now restores/checks sites and nftables.d and fails on missing (not just empty) `chill0.conf`.
- #14 public HTTP apex: `vps/sites/malice.caddy` now has an explicit `http://malice.biz` 308 redirect; live checked `308 https://malice.biz/`.
- #7 Codetta source: created fork `github.com/cooldog14/codetta` and pushed `feature/jellyfiesta` (`404001b`). Image publish is **still blocked**: the stored GitHub credential has only `repo` scope, not `write:packages` (or `workflow` for Actions), so `docker push ghcr.io/cooldog14/codetta:0.25.2-jf` returns `permission_denied`. Publish with a token that has `write:packages` (or build in Actions with packages write), then verify a fresh pull and record the digest.
- #8 malice drift: added `host/smartd-notify`, `host/malice-backup-stats-env.conf` and the `make plan SCOPE=malice` / `make malice APPROVE=<sha>` deploy path (`deploy/malice.sh`), removed the Ansible reference, deployed repo `homelab-metrics`/`homelab-backup-stats` and reloaded `smartd` with the new `sdc` schedule. Live hashes match repo; PVE Gotify endpoint moved to `https://go.1x8.me` and the test notification returned success.
- #13 backup coverage: `host/backup.sh` now dumps Jellyfin `playback_reporting.db` (and `library.db` only if non-empty) while paused, dumps Codetta `library-added.sqlite3`, archives Stirling config under a brief pause, and excludes those live DBs/config from restic. `host/restore-test.sh` validates the new dumps, archive and VPS CrowdSec files. Live quick_check and VPS pull verified; the next successful backup run must produce a complete snapshot containing them.
- #15 CrowdSec: `vps/bootstrap.sh` now installs CrowdSec + `crowdsec-firewall-bouncer-nftables` from packagecloud, installs `vps/crowdsec/` config (keeping the API key in the 0600 `.local`), enables the caddy/base-http/http-cve collections and restarts both services. `host/backup.sh` pulls `/etc/crowdsec` into `/opt/vps-backup/crowdsec` (live pull verified); `host/restore-test.sh` checks it. Live config hashes match repo and `crowdsec -t` / bouncer `-t` pass; bootstrap was not re-run on the already-provisioned VPS.

REMAINING from 2026-12-29 audit:
- #1 **local backup disk replaced 2026-12-29:** wiped the 500GB WD `sdc` (old Windows install had no recoverable personal data/crypto keys; Edge profile saved logins/cookies were the only recoverable item), formatted ext4 label `backup` UUID `01883021-f907-42e4-839a-4ae2d28b271b`, commented failing `sda` in `fstab`, mounted it at `/mnt/backup` (458G free), and initialized a fresh local restic repo. Added `sdc` to `smartd`. Old local restic history was not migrated (cloud has history); `sda` still needs physical pull. First full local backup and a successful cloud/local run remain to verify; investigate the 2026-12-29 cloud run timeout.
- #7 image publish (blocked on `write:packages` as above); keep `ghcr.io/gavndev/codetta:0.17.0` for rollback until verified.
- #9 Dashboard `/ops` omits live external `notes/notes` and `jellyfiesta/jellyfiesta` (28 services shown vs 30 containers); `config.yml` maps `apps/notes` to a nonexistent Compose service. Parse external manifests or add explicit external service mapping and align catalogue keys.
- #10 `stacks/prepare-dirs.sh` omits bind sources required by Compose on a fresh host (`media/state/codetta/config`, `media/state/aiostreams/data`, `/mnt/data/media/music/inbox/jellyfiesta`, `octo-fiesta`); add them or make preflight list missing bind sources.
- #11 STT server buffers the full upload before `MAX_BYTES` (`stacks/apps/config/stt/server.py:114-117`) and the Compose service has no `mem_limit`; enforce streaming/content-length before buffering and add a memory limit.
- #12 Syncthing LAN sync is not allowed: UFW has no 22000/21027 LAN rule although `stacks/personal/docker-compose.yml:79` says LAN rules; either add scoped LAN rules or correct the comment/docs to tailnet-only.
- #16 Retired Jellyseerr port `5055` remains in `host/homelab-firewall-neko`'s `vps_backends` allowlist; remove it.
- #17 Dead/redundant `stacks/media/config/jellyfiesta/compose.override.yaml` is deployed under `/opt/stacks/media/config/jellyfiesta` but live JellyFiesta uses only `compose.v2.yaml`; update skill/docs/remove duplicate, and fix the stale `host/alert-path-check.sh` comment in `prometheus/rules/homelab.yml`.

## Tailscale-only private access (2026-12-27)

DONE 2026-12-27: apex `1x8.me` landing page is public through the VPS
(`vps/sites/1x8.caddy` -> `10.44.0.2:8100`), and `www.1x8.me` redirects to
the apex; `*.1x8.me` subdomains remain tailnet-only.

DONE 2026-12-27: retired personal WireGuard hub `wg1`; `*.1x8.me` now
points at chill Tailscale `100.92.173.71`, edge Caddy binds `TS_IP` only;
removed ddns timer/records, wg1 firewall/probe/metrics/alerts, Livebox UDP
51820 forward+pinhole, Tailscale subnet route, wg1 config/UFW/docker drop-in.
`wg0` VPS tunnels unchanged.

DONE 2026-12-27: boot fixes — Proxmox cloud-init nameserver `8.8.8.8 1.1.1.1`
persists on VMs 100/101; `homelab-pipeline-check` waits for
network/docker/tailscale and runs 2 min after boot instead of `Persistent`
catch-up; `homelab-dashboard-containers` starts 30 s after boot; chill-01 / work-01
RAM made static at 22 / 2 GiB (`balloon: 0`).

## Audit follow-ups (2026-12-25; full-repo audit)

DONE 2026-12-25: findings 1-18 fixed and verified with `make check`.
- VPS deploy loads validated nftables candidates before touching `/etc` and restores Caddy files if reload/active check fails.
- Host dashboard inventory reads `/opt/stacks/observability/prometheus/public.json`; `vps/sites` is no longer shipped to host deploys.
- App rollback saves container IDs, removes containers for services absent from the restored Compose file, and activates restored services only.
- `make check` runs `promtool test rules` (pinned `prom/prometheus:v3.16.0`) and `host/check-alert-rules.py` (43 rules).
- Bootstrap installs `homelab-ddns-update`, `homelab-lego-renew`, and `homelab-bulk-import`.
- Dashboard guards non-dict `PlayState`/`media`/`requestedBy`, sets socket timeout 10 s, closes on body errors, and omits HEAD bodies.
- Retention classify/plan tests run in `make check`; Navidrome `4533` allowlist and comments removed; vacuous parser assertion deleted; dead retention options/tag, `collect_logs` stub, and `blackbox-tcp` query removed.

## VM merge: debian-01 (103) into chill-01 (started 2026-12-25; wg1/DDNS/fallback hostnames superseded 2026-12-27 — see top section)

Decisions:
- Private/admin default domain becomes **`1x8.me`** (wildcard already resolves to
  the personal WireGuard hub `10.10.0.1`). Public f&f apps stay on `*.malice.biz`
  through the VPS Caddy; public setup unchanged.
- Personal WireGuard hub moves to chill as **`wg1`** (`10.10.0.1/24`);
  existing chill `wg0` stays the VPS backend tunnel. Same keys/peers so clients
  need no edits (`vpn.1x8.me`).
- Tailscale stays as backup/admin access; `*.h.malice.biz` kept as fallback
  hostnames. Optional Tailscale route for `10.10.0.1/32` later.
- Personal apps (Vaultwarden, FreshRSS, Syncthing) move into `stacks/personal`;
  data under `/mnt/fast/personal`; primary backups fold into chill's restic.
  The old Hetzner S3 restic repo stays available during the rollback week.
- **Landing page:** the original silver spinning logo plan was dropped; the
  user subsequently implemented MALICE landing drafts live at `malice.biz`
  (commits `491e1e1..65c4e9a`). No further work here.
- VM 103 stayed powered off (`onboot=0`) after cutover 2026-12-25; destroy it
  after the rollback week.

Cutover done 2026-12-25 (apps verified `65c4e9ae758dbe46134e12c44fca82e51668850f`):
- VM 103 stopped + `onboot=0`; snapshots `pre-merge-20261225` /
  `pre-remediation-20261117` retained for rollback.
- `/srv/{etc,state,media/sync}` from debian-01 is live at chill
  `/mnt/fast/personal` (1.3G). Vaultwarden, FreshRSS, Syncthing run from
  `stacks/personal`; Syncthing uses GUI `172.17.0.1:8384` with a healthcheck
  on that address. All healthy.
- Personal WireGuard hub live as chill `wg1` (`10.10.0.1/24`,
  `vpn.1x8.me`), peers unchanged. Livebox 6 IPv4 forward `webui_wireguard`
  and IPv6 pinhole `webui_chill01` now target chill; debian pinhole deleted.
  DDNS timer active (`vpn.1x8.me` A + AAAA = chill IPv6).
- Private Caddy serves `*.1x8.me` via `TS_IP` + `WG_IP` with lego cert; keeps
  `*.h.malice.biz` fallback. Dashboard `private_domain: 1x8.me` and personal
  service links live. Host units `homelab-ddns-update`, `homelab-lego-renew`
  enabled; `homelab-firewall-neko` wg1 exemption deployed; backup paths/dumps
  include `/mnt/fast/personal`. AGENTS/RUNBOOK/skills updated.
- Verified: WG handshake (workstation over IPv6 pinhole), `*.1x8.me` private
  routes 200/302, `*.h.malice.biz` Tailscale fallback, public check exit 0,
  Syncthing connection to `fedora` on `10.10.0.1:22000`, Vaultwarden/FreshRSS
  data present.

Cleanup 2026-12-25 (third pass):
- Removed Paperless stack services (kept Stirling PDF), public Filebrowser
  family/upload drops, and Immich machine-learning. Archived Paperless +
  Filebrowser family/upload state to
  `/mnt/data/archive/removed-paperless-filebrowser-20261225.tar.gz` (19M).
- Pruned old VM100/VM103 dumps except final VM100 2026-12-25 (15G) and latest
  VM103 2026-12-20 (3.2G); `/mnt/vault` now 68% (142G free).

Cleanup 2026-12-25 (second pass):
- Removed stacks/comms (Mumble, Neko, Screego) and stacks/games (Minecraft),
  their VPS DNATs/vhosts, wg0 UFW ports, blackbox TCP probes, Minecraft
  restart timer/quiesce, and dashboard entries. Archived their state + world
  to `/mnt/data/archive/removed-comms-games-20261225.tar.gz` and removed the
  live directories/images.
- Gally removal reversed 2026-12-26: VM 100 `work-01` restored from the
  2026-12-25 vault dump and repurposed Hermes-only (Gally/Docker removed,
  hardened, LAN `.201`); keep the `work-01` tailnet device.
- Urgent: malice host is crashing/rebooting uncleanly (multiple crashes
  2026-12-26, `last -x` shows crash, no shutdown logs) — buy UPS + replace
  PSU; interim dirty-writeback caps and ext4 remount-ro applied. Fresh
  offsite/vault backup needed once power is stable.
- Tailscale subnet route `10.10.0.1/32` approved; verified Tailscale-only
  access with wg0 stopped. Retired `*.h.malice.biz`: private Caddy site and h
  matchers removed, 17 fallback probes removed (37→20), Cloudflare DNS-01 and
  CF_API_TOKEN removed from edge Caddy, host URLs/Cockpit origin/Codetta host
  moved to 1x8.me, firewall probe exception narrowed.

Remaining:
- After ~1 week stable: destroy VM 103 (`qm destroy 103`; old 103 dumps on
  `/mnt/vault/dump` need explicit approval before pruning), archive
  `homelab-perso`, decide whether to keep the old Hetzner S3 restic repo or
  fold its independent copy role into chill.
- Backup verification: DONE 2026-12-27 — Dec 26–27 scheduled runs completed in
  both repos and include `/mnt/fast/personal` (see DONE entry above). Manual
  2026-12-25 run was stopped after the Jellyfin SQLite dump looped; the dumps
  were validated directly (`vaultwarden.db`, `freshrss-francis.db`, integrity ok).

## Current follow-up (2026-12-25; supersedes older plans below)

- **Aim (JellyFiesta/Codetta):** let Codetta's `!jf` search and request albums
  from JellyFiesta; JellyFiesta acquires them asynchronously, and Codetta hands
  the finished album to its Inbox so it is matched, tagged and filed into
  `/music`. Existing Soulseek, Inbox and Jellyfin plugin flows must stay
  unchanged, with rollback possible for both Codetta and JellyFiesta.
- **JellyFiesta/Codetta:** JellyFiesta engine API deployed at
  `91d6ad796cf8386f2dae8b52fa168defa0635b48`; container healthy, and
  `/health`, `/queue`, `/search/albums`, `/albums/{id}` verified. No host
  port is published. Codetta integration commit
  `1ee0a2c775ed6e95c1df481d56261f91ddd40be0` and music organizer commit
  `047a5cf636155ac0500c1fef952404a82faebb80` are pushed to `origin/main`.
  Codetta is pinned to `ghcr.io/cooldog14/codetta:0.25.2-jf`, configured
  with `/inbox` and JellyFiesta env/mount; deploy and verify succeeded.
  Config backup is on chill-01 at
  `/opt/stacks/media/state/codetta/config-backup-20261225-192222.tar.gz`;
  `0.17.0` image remains available for rollback.
- **Open JellyFiesta/Codetta:** The `0.25.2-jf` image is only locally loaded
  on chill-01 (linux/amd64, sha256
  `566801d65c328e7458c5e5ad763a6c9bf3419e3b03d6e716a88fb6d21da35a1d`).
  Fork `github.com/cooldog14/codetta` and branch `feature/jellyfiesta`
  (`404001b4884897752ad9f6db2a90413cea1b52a5`) now exist; tests: 93 passed.
  GHCR publish is still blocked because the available GitHub credential has
  only `repo` scope, not `write:packages` (and not `workflow` for Actions).
  Publish the fork image or choose another distribution, then update deployment.
- **Live validation:** Complete end-to-end `!jf` validation via Codetta
  API/UI: use the correct `Host: codetta.h.malice.biz` (internal call without
  it returned HTTP 421), search/request a small real album, poll its job,
  and verify inbox handoff, matching/tagging/auto-file under `/music`, and
  Navidrome/Jellyfin visibility. Never force-confirm partial albums; record
  any test album path. Also verify config migration/login, external inbox,
  existing Soulseek jobs, `!slskd` and Lidarr regression, and that Codetta
  can reach `http://jellyfiesta:8077/health` from its container.
- **Overlay mismatch:** The host override at
  `/opt/jellyfiesta/jellyfiesta/compose.override.yaml` references
  `fiesta-cache` and `fiesta-stage`, absent from v2 compose. v2 was deployed
  without that override; resolve/document the mismatch and update the guide
  if needed. Keep JellyFiesta without a published host port.
- **Known limitation:** Codetta cancel stops polling only; the engine job may
  continue and leave files in the JellyFiesta inbox.

- DONE 2026-12-27: Dec 24/25 `homelab-backup` failures were stale restic locks
  from a Dec 23 run killed by an unclean reboot; locks cleared Dec 25. Dec 26–27
  runs are complete in both repos (`e781a78a` offsite, `6d270e2c` local, both
  include `/mnt/fast/personal`), weekly check clean. `host/backup.sh` now runs
  `restic unlock` before each backup.

- **Power:** repair or replace the failed UPS. Test battery runtime and
  unattended graceful shutdown during an approved window.
- Gotify stored the marked audit message; owner confirmed it in the inbox.
  Device push delivery remains unverified. Four Gotify clients are configured.
- Verify the next weekly-vault run and retained generations. Dec 20 generation
  was 53.5 GB with 72.1 GB available before that run (about 18.6 GB margin).
  Long tests are scheduled for sdf Dec 24, sde Dec 26, sda Dec 28, sdb Dec 29
  and sdd Dec 30. sdc is still online/unmounted and has no scheduled test.
- Upload one `homelab-restore-test.jpg`, wait for the next complete snapshot,
  then run `make restore-immich`. Keep the old anonymous volume until verified.
- Cloud bucket `backupbackup`: DONE 2026-12-27 versioning enabled + 30-day
  noncurrent-version expiry, recovery tested; bucket policy denies
  `DeleteObjectVersion` and bucket-config changes to `towa`, `homelab-chill`
  and `homelab-malice`; hosts rotated to their own keys and restic verified;
  `homelab-admin` is the only bucket-config key. Remaining: move
  `/home/francis/hetzner` secrets into a password manager/offline recovery;
  object lock still off (needs a new bucket).

## Archive (historical, not current instructions)

## next (updated 2026-10-21)

### Music pipeline (2026-11-20)
- ROOT CAUSE: Octo-Fiesta fills missing album tracks into
  `/mnt/data/media/downloads/octo-fiesta`; the old importer queued the
  partial folder as a new release. wrtag needs a full track match (Zara
  score 80, Boris 43) -> `needs-input`; 503s -> `error` and never retried.
  NOT the user's tags. Do NOT `confirm=true` partials: tested on a copy,
  `wrtag move -yes` overwrote track 1 with another recording and deleted
  an unmatched track.
- DONE P0: `host/homelab-music-import` (merge-aware),
  `homelab-wrtag-import`, `homelab-music-dedupe`, units added;
  `bootstrap.sh` installs scripts + `python3-mutagen` + enables the timer;
  `make check` runs the self-checks. Live Octo is `DownloadMode: Album`
  with downloads on `/mnt/data/media/downloads/octo-fiesta` (2026-11-20).
- DONE P1: gap-fill merge by track no/title (never overwrite), lyrics/
  sidecars follow the track; hold when files < TRACKTOTAL; complete new
  albums queue; 5xx errors retry after 6h (max 3); stale jobs deleted;
  Navidrome scan triggered. Verified 2026-11-20: Zara 1->3 tracks (track 1
  hash unchanged), 18 Carat +Iced, Boris held 1/13, wrtag jobs 0.
- DONE P2 (2026-11-20): `_to-review` exact dedupe removed 1,593 files /
  79.3 GiB (117G -> 38G); follow-up dry-run reports 0 duplicate groups.
  133 timestamped files were unique content and stay. Album-level
  duplicates (different masters/encodings) remain: do not bulk-queue the
  graveyard until they are grouped.
- P3 import: 309 tagged `messy/Bandcamp` albums (48G) + old top-level
  `downloads` via `homelab-wrtag-import` in batches; wrtag moves sources
  out of `/music`, so no Navidrome duplicates. Keep `dumpsterfire` out.
- DONE 2026-12-25: Navidrome retired (`nvdr.malice.biz` and service removed);
  playlists are backed up. `clean` is the single source of truth for curated
  music; duplicate Bandcamp tracks were quarantined and `dumpsterfire` is
  excluded from Jellyfin scan paths.
- DONE 2026-11-20: live `/opt/stacks/media/docker-compose.yml` (newer
  images, `homelab-edge`, security opts, no admin ports, `Album` mode) is
  reconciled into git and deployed (commit `6d9430a`). No drift remains.
- Verify: `make check`, importer `--dry-run`, hash/size unchanged,
  Navidrome full album, `needs_review` drops, `du` after P2.

### P0 — access, secrets, and recovery

- DISK SWAP phase 1 (week of 2026-10-26, PLANNED): pull sdc (ata-3,
  ST2000DX002 Z4Z9F91S) + sda (ata-1, WD10TPVT WD-WX71C62N3636); keep sdb
  so the weekly-vault vzdump target stays live. sdc fully superseded
  (verified 2026-10-26: takeover tree newer on every live path; 116
  sdc-only files = jars/logs/cache/old tachibk, ~153M, to salvage to
  /mnt/pool/.diskmove). Remote prep: `cp -a` /mnt/backup/restic+dump to
  /mnt/pool/.diskmove/backup, verify (`restic snapshots` + byte match).
  On-site: shutdown VMs, drop NFS export, unmount sdc binds +
  /mnt/primary + /mnt/backup, bind staging over /mnt/backup, fstab edits,
  `qm set 101 --delete virtiofs0`, poweroff, pull, boot, verify
  mounts/VMs/public-check + one manual `homelab-backup`. sd letters will
  shift — harmless (UUIDs/paths everywhere). Shelf old drives un-wiped.
  Phase 2: new disks -> /mnt/primary + /mnt/backup, copy staging back,
  decide takeover-vs-reverse-restore, re-add NFS export.
- sdc TAKEOVER ACTIVE (2026-10-16, reboot-proofed 2026-10-19): `/mnt/data`
  is a bind of `/mnt/pool/takeover-primary/r1/mnt/data` (sole fstab entry;
  see RUNBOOK incidents 2026-10-14/19). sdc REVIVED-UNTRUSTED (verified
  2026-11-02): mounted `rw` at `/mnt/primary`, NFS-exported rw to
  debian-01, `virtiofs0: pve1-primary` still on VM 101; SMART PASSED with
  zero errors since the Oct 23 `ICRC ABRT`/`critical medium error` burst —
  quiet is not trustworthy. Decide on-site: keep pool layout vs new 2TB
  disk + reverse-restore. (Oct 14/15 partials already pruned via retention.)
- IPv4 RELAY TEMPORARY (2026-10-19): chill-01 default via malice
  (`/etc/netplan/99-homelab-relay.yaml`) + host MASQUERADE, because router
  ARP for .28 is stuck on ghost MAC `6e:44:04:45:5b:3d`. On-site: reboot
  router/clear ARP, verify direct .1 ping, remove relay files. See RUNBOOK.

- Guard `bootstrap.sh` `ensure_virtiofs` against `/mnt/data` takeover bind:
  `ensure_virtiofs pve1-primary /mnt/data` currently checks only for tag
  `pve1-primary` in `/etc/fstab`, so running `make host` will re-append dead
  `pve1-primary /mnt/data` and `mount -a` over the takeover bind. Check target
  mountpoint (`grep -Eq "[[:space:]]$target[[:space:]]" /etc/fstab`) too.
- Clean up revived-untrusted `sdc` on `malice` (mounted `rw` at
  `/mnt/primary` and ro-bound to `/mnt/bulk/media/music`, NFS-exported rw
  to debian-01, `virtiofs0: pve1-primary` still on VM 101; last errors
  Oct 23 `ICRC ABRT` + `critical medium error`, silent since; `/etc/fstab`
  `pass=2` keeps fsck-risk on host reboot despite `nofail`):
  copy what debian-01 needs from the takeover tree + repoint its NFS,
  drop the export, then unmount `/mnt/bulk/media/music` + `/mnt/primary`,
  comment both in `malice:/etc/fstab`, `qm set 101 --delete virtiofs0`,
  and offline kernel device (`echo 1 > /sys/block/sdc/device/delete`).
- Restore live VPS BBR — DONE 2026-10-21 via `make vps`
  (`net.ipv4.tcp_congestion_control=bbr`, `fq` qdisc live; verified new
  sockets negotiate bbr). requests/mg/jellyfin slowness was cubic + ~2-4%
  client-leg loss, not the backend.
- Lock down unauthenticated/admin services exposed on `wg0` (`10.44.0.2`) and
  VPS forward path:
  - `slskd` (`10.44.0.2:5030`, `authentication: disabled: true`, rw `/mnt/data`),
    `wrtag` (`10.44.0.2:7373`, `WRTAG_WEB_AUTH: "disabled"`, rw `/mnt/data`),
    and `flaresolverr` (`10.44.0.2:8191`, no auth) are reachable from the VPS
    and any peer routed to `10.44.0.0/24`.
  - Remove `10.44.0.2:8191:8191` publish from `gluetun` (`prowlarr` shares
    `service:gluetun` netns and uses `localhost:8191`).
  - Move private-only admin ports (`8085, 8070, 8090, 8701, 9696, 5030, 7878,
    8989, 6767, 7373`) off `10.44.0.2` (bind `127.0.0.1` + proxy via
    `host.docker.internal`, or shared internal edge network), and restrict
    `beszel-agent` (`*:45876` host net) to `LISTEN=127.0.0.1:45876` / Docker
    gateway.
  - On `vps-ingress`, retire remaining `wg0` (`10.30.0.1/24` `:51820`) peers
    (`malice` `.3`, external `.2` `109.0.200.185`, `.5`–`.7`; keep only
    `gluetun` `.4` if still used for P2P egress) and remove unconditional
    `ip daddr 10.44.0.0/24 accept` + `iifname "wg0" ip daddr 10.44.0.0/24
    accept` from `/etc/nftables.conf` `chain forward`.
- Rotate app passwords/tokens without printing them. Do `.env`-backed
  secrets first (stack `.env`, `host/homelab.env`, deploy/restart), then
  app-internal users/API keys, then the Screego users file. Record rotation
  dates only, never values.
- Tailnet is intentional and clean (owner confirmed 2026-10-31): offline
  phones/laptops stay registered on purpose. Do not revoke devices without
  asking. Use `HOST=chill-01`; `deploy@10.44.0.2` is not the people/admin
  path.
- Filebrowser admin passwords rotated 2026-09-28 (quantum, family, upload,
  LOGIN_OK).
- Run one `make restore-test` drill to a temp path, record the result in
  `RUNBOOK.md`, and repeat quarterly.
- Add app/ingress HTTP healthchecks after live endpoint confirmation: private
  Caddy, Immich, Paperless, Jellyfin, Gotify, and Beszel.

### P1 — hardening, validation, and monitoring

- ~~When `chill-01` is reachable, deploy the repo and verify slskd's default
  image can run `/app/scripts/autotag.sh --self-check`; verify
  `cockpit.h.malice.biz` works and Cockpit is blocked from the VPS/WireGuard
  side.~~ Verified 2026-10-30: `autotag self-check ok`, `cockpit.h.malice.biz`
  returns 200 over Tailscale, UFW denies 9090 on `wg0`. Also confirmed
  Jellyfin transcodes on `renderD128` via VAAPI.
- FIXED 2026-10-30: Beszel had zero alert rules and had been blind since the
  10-23 reboot (UFW allowed `45876` only over IPv6). Added the
  `172.16.0.0/12 -> 45876` rule (live + `bootstrap.sh`), created the Gotify
  app `beszel`, set the webhook and `meta.appURL`, and added `Disk >85% for
  5m`. Delivery proven by a real Gotify message before the threshold was
  raised.
- malice has 27 pending package upgrades including kernel `7.0.14-26` and
  `pve-manager 9.2.24`; needs a window (vzdump first, then reboot), no
  `/var/run/reboot-required` yet.
- Verify `homelab-backup-watchdog`, latest cloud + local snapshots,
  `homelab-docker-prune.timer`, and the Beszel >85% disk Gotify alert.
  - Done 2026-10-30: timers active, cloud snapshot 2026-10-30 04:17Z, local
    04:18Z, public-check green, 0 OOM kills in 7d (mem limits holding).
  - Done 2026-10-30: the Beszel disk alert now exists and delivers to Gotify
    (test fire landed as Gotify message id 3).
- Verify Jellyfin HLS/cache on `/mnt/fast/jellyfin-cache`; delete old empty
  cache dirs only after confirming no active references.
- ~~Tighten `chill-01` UFW from broad active `wg0`/`10.44` allow to exact
  inbound ports needed from the VPS.~~ Done 2026-10-30: `wg0` now allows only
  `from 10.44.0.1` (v4+v6). Tailscale stays broad; tailnet ACLs are the gate.- Add cheap hardening to public/privileged containers first:
  `no-new-privileges`, explicit non-root `user` where supported, `cap_drop:
  [ALL]`, and read-only mounts where they do not break stateful apps.
- ~~Compare live VPS input/forward rules against `vps/README.md` and fix
  drift.~~ Done 2026-10-30: dead `25565 -> 10.30.0.3` and duplicate `6881`
  rules removed, P2P `6881`/`50300` moved into git `vps/nftables.conf`, VPS
  `wg0` peers trimmed to gluetun + three dead `10.30.0.5-7` entries.
  - Done 2026-10-30: deleted the dead `10.30.0.5/6/7` peers and the duplicate
    `eth0` DNATs in `inet firewall` (homelab_nat owns all DNAT now).
  - Open: the 2 TB `/mnt/primary` disk (sdc) threw unreadable-sector errors on
    2026-10-23 at boot. Long SMART scan started 2026-10-30; action depends on
    the result.

- FIXED 2026-10-31: `shellcheck` added to `bootstrap.sh` + Makefile falls back
  to the container image, so `make check` passes everywhere; public check now
  every 15 min; `notify@.service` logs delivery failures; prune keeps images of
  stopped containers; backup's VPS pull is atomic; Stirling is private-only
  (`stirling.h.malice.biz`), public vhost removed.
- Storage 2026-11-02 (SUPERSEDES the Oct-31 pve1-primary move): sdc retired
  (kernel-offlined, pull pending); guest 101 `/mnt/data` re-cut to the
  takeover bind `/mnt/pool/takeover-primary/r1/mnt/data` (fstab, reboot-tested
  Nov 2). Takeover is the live tree; see RUNBOOK maintenance 2026-11-02.
- Open: the Livebox still maps `192.168.1.28` to a dead phone MAC
  (`da:f6:59:14:fb:40`) even after deleting that device record and rebooting;
  `.28` sits inside the DHCP pool (`.10-.150`), so do not put a lab host back
  there. One more router reboot may clear it. chill-01 moved to
  `192.168.1.200` (outside the pool, so no DHCP reservation needed), the relay
  was removed, and Jellyfin rebinds to `192.168.1.200:8096` (update TV
  bookmarks). See RUNBOOK incident 2026-11-02.
- Open: secrets rotation (needs your values), malice host upgrade + kernel
  reboot, container hardening beyond what is documented.
- Bind Minecraft RCON to localhost (`RCON_HOST: 127.0.0.1` / `rcon.ip=127.0.0.1`
  in `stacks/games/docker-compose.yml`) instead of `0.0.0.0:25575` on the
  container bridge.
- DONE 2026-11-02: `mem_limit: 1536m` on qbittorrent, `swappiness=10` on
  malice, sata→scsi both guests (`virtio-scsi-single`, boot-tested).
- Evaluate moving latency-sensitive app state (`/mnt/data/apps/minecraft`,
  `/mnt/data/apps/suwayomi`) off the 4TB spinning pool HDD (`sdd`) to
  `/mnt/fast` (458G SSD, 99% free) or a replacement primary SSD/disk to avoid
  torrent/media HDD IOPS contention.

### P2 — policy and drift control

- Consider digest pinning only for public or privileged containers if Renovate
  tag updates are not enough.
- Removed `stirling.malice.biz` from `vps/sites/chill.caddy` 2026-10-21;
  Stirling `:8091` kept private-only (`stirling.h.malice.biz`).
- Staggered `Automatic-Reboot-Time` 2026-10-21: `vps-ingress` `01:30`,
  `chill-01` `04:30` (git; live on next `make vps` / `make host`).
- `debian-01` (VM 103) 2026-10-21: user-managed personal homelab,
  document-and-keep, no action.

## audit 2026-10-25 (read-only; evidence: audit-{repo,chill,malice,vps,external,upgrades}.md)

Repo state at audit: HEAD 5 commits ahead of origin, all undeployed
(`4af8d7c`..`17963ae`); all 37 containers run exact git pins. Deploy order:
fix P0 #4's footgun first, then push + `make deploy` / `make host` / `make vps`
in a quiet window. Watch for restart loops from new `cap_drop: [ALL]` (neko
supervisord, mumble, jellyseerr, gotify, beszel); add back SETUID/SETGID/CHOWN
if needed. (`REPO-4`, `CHILL-4`)

### P0 — fix now

- DONE 2026-11-03: Neko lateral blocked. `DOCKER-USER` drops (pre-DNAT
  host IPs + post-DNAT cross-bridge, 70 rules, edge exempt) via
  `bootstrap.sh`; 9090 narrowed to pinned `172.18.0.0/16`; qbit whitelist
  emptied + password rotated + arr creds updated (auth logs `succeeded`).
  Verified: Neko→:9090/:5030/:7373/:8191/:8096 all timeout (000/7s);
  cockpit.h + 5 edge routes + 3 public vhosts 200/302. (`CHILL-2`)
- sdc: SUPERSEDED 2026-11-02 — retired (kernel-offlined, pull pending);
  guest 101 on takeover bind. See RUNBOOK maintenance 2026-11-02. (`PVE-1`)
- "Retired" `wg0` 10.30 tunnel is FULLY LIVE both ends (fresh handshakes):
  VPS routes `192.168.1.0/24` → malice, malice FORWARD ACCEPT + blanket
  `oifname vmbr0 masquerade`, malice admin ports (`8006/22/2049/111/3128`) on
  `*`. VPS can reach the whole home LAN masqueraded as `.2`. Contradicts
  AGENTS.md. (`PVE-2`, `VPS-5`)
  - `disable --now wg-quick@wg0` on malice; delete nft `nat` table + stale
    iptables rules; on VPS remove peers `.2,.3,.5,.6,.7` + LAN routes.
  - KEEP `.4`/6881 — gluetun P2P egress is live (219 GiB transferred).
- DONE 2026-11-03: slskd→401 (auth + `SLSKD_USERNAME/PASSWORD/JWT_KEY`
  in live `.env`), wrtag→401 (`basic-auth-from-api-key` — `enabled` is
  not a valid value, README-corrected), `:8191` unpublished, Prowlarr→
  `localhost:8191` still 200. (`CHILL-1`, `REPO-1`)

### P1 — important

- DONE 2026-11-03: `make vps` ran (stirling already private live via
  Oct-31 deploy; reboot now `01:30` verified; log redaction shipped).
  (`VPS-2`, `EXT-1`)
- VPS sshd on public `:4522`: password + root login allowed, root has a
  password. Only rate-limit + obscurity protect it. Unexplained user `cool`
  with key `elon@cachyos-x8664` (added May, never used — owner to confirm).
  (`VPS-4`, `EXT-2`)
  - `sshd_config.d`: `PasswordAuthentication no`, `PermitRootLogin
    prohibit-password`, `AllowUsers`; codify in `vps/bootstrap.sh`; `passwd -l
    root` after verifying key + provider console. Remove/confirm `cool` key.
- DONE 2026-11-03: `format filter` redaction live (`p/t/s/api_key/
  ApiKey/token` → REDACTED + 4 header deletes; probe `api_key=PROBE`
  logged as `api_key=REDACTED`); old `access-*.log.gz` deleted;
  goaccess timer/service disabled + `traffic.html` removed. OPEN:
  rotate Navidrome/Jellyfin creds (leaked into deleted logs).
  (`VPS-3/11`, `REPO-7`)
- DONE 2026-11-03: `AuthenticationRequired=Enabled` all three (stop-edit-
  start, API keys still 200 via `X-Api-Key`, no-auth 401); Bazarr forms
  auth (`admin` + random, `type: form`) + `1.5.6→1.6.2`. OPEN: move
  6767/7878/8989/9696/8701 off 10.44.0.2 (shared edge network). (`CHILL-3`)
- Beszel monitoring DARK since Oct 23: hub→agent `:45876` blocked by UFW
  (6539 BLOCKs; v4 rule likely deleted positionally Oct 19, never in git).
  Host metrics + >85% disk alert dead. NB: TODO's `LISTEN=127.0.0.1` fix
  would ALSO break it (hub connects via 172.17.0.1). (`CHILL-5`, `REPO-25`)
  - Codify in `bootstrap.sh`: `allow from <observability subnet> to 172.17.0.1
    port 45876`; agent `LISTEN=172.17.0.1:45876`; delete stale v6 bridge
    rule; test-alert the disk rule. Never positional `ufw delete N`.
- Unclean crash/power-loss Oct 23 ~20:49 UTC (host + both guests, no shutdown
  sequence), 6 "crash" boot endings since Sep 20, no UPS. Takeover bind + all
  37 containers survived — good proof, but unrecorded. (`PVE-4`, `CHILL-6`)
  - RUNBOOK incident entry; on-site: power strip/PSU + BIOS "power on after
    AC loss"; budget small UPS + `nut-client`.
- Backups half-proven: no scheduled `restic check`; one failed `pg_dump`
  aborts the WHOLE run (`set -e`); Jellyfin/Navidrome/*arr/Jellyseerr/wrtag/
  slskd/Mumble/Suwayomi/Minecraft copied raw while running (only 2 PG + 3
  SQLite dumped); restore drill overdue (last Sep 29); retention forks per
  path-group (48 cloud vs 12 local). (`REPO-8/9`, `CHILL-11/12`)
  - Weekly `restic check --read-data-subset=5%` timer both repos; pg_dump
    alert-and-continue (exit non-zero at end); extend sqlite `.backup` loop +
    Suwayomi stop-copy + MC `save-off/save-all flush`; `forget`
    nightly/`prune` weekly; `restic forget --group-by host` + clean legacy
    groups (KEEP Sep 27 `8513e3b4`/`c8ae4cbd` per RUNBOOK); `make
    restore-test` extended to local repo; exclude live PG data dirs +
    `state/immich/model-cache` from restic.
- `Automatic-Reboot-Time 04:30` (git, undeployed) lands inside the 04:15+30m
  backup window. (`REPO-6`, `CHILL-9`) Move reboot to `02:30` (VPS stays
  01:30) BEFORE `make host`.
- No boot guard: Docker starts without `RequiresMountsFor`; takeover bind is
  `nofail`. The Oct 18 failure mode (apps + skeleton dirs on root disk) can
  recur silently. (`CHILL-8`, `REPO-17`)
  - Git-owned `docker.service.d` drop-in `RequiresMountsFor=/mnt/data /mnt/pool
    /mnt/fast` + `ExecStartPre` takeover-source assert, via `bootstrap.sh`;
    same assert at top of `make deploy`.
- Public check runs DAILY, ON the monitored host, alerting via Gotify ON the
  same host — the Oct 18–19 outage sat 36h. (`REPO-10`)
  - 5–15 min cadence + external probe (VPS timer or free uptime pinger) +
    heartbeat/dead-man on backup + check; add negative test for retired
    names (e.g. `stirling.malice.biz` must not 2xx/401).
- Nothing leaves malice: `/etc/aliases.db` missing, root `.forward` →
  duck.com:25 (blocked), no PVE notification target; vzdump mail queued.
  vzdump/smartd/apt failures alert nobody. (`PVE-6`)
  - `newaliases`; PVE Gotify webhook target + matcher ≥warning; flush stale
    queue once verified.
- Transit loss (RUNBOOK 2026-10-22) STILL reproduces: ~27% SYN retransmits,
  485 KB in 7–40s public vs 0.4s tailnet. (`EXT-5`)
  - Test from 2nd vantage (4G + cloud VM), ticket provider
    (`moula-world-llc`/`nl104.servers.guru`) with evidence; keep tailnet `*.h`
    as documented bypass; consider edge-VPS move if it persists.
- VPS `forward` accepts ANYTHING → 10.44.0.0/24 (any interface, masqueraded
  as .1) + dead wg-easy/`br-*` rules; CrowdSec hooked on `input` ONLY so DNAT
  ports bypass bans; firewall is 337 KB live-only with frozen Sep-18 ban
  snapshot + inline stub + stale `25565→10.30.0.3` shadowed only by hook
  order. (`VPS-6/7/9/10`, `REPO-11`)
  - Git-own it: `vps/firewall.nft` (`inet homelab_filter`, explicit DNAT-only
    forwards, icmp/v6 essentials) installed by bootstrap; bouncer forward
    hook (separate base chain or bouncer ≥0.0.28); delete stub/duplicates/
    dead rules; remove `.bak`s; reboot-test. Never flush.
- chill-01 root → VPS ROOT ssh key unrestricted (`/root/.ssh/vps-backup`);
  stray copy of the chill0 PRIVATE key at `/root/chill0-priv` on the VPS.
  Host compromise = VPS root. (`CHILL-20`, `VPS-4/17`)
  - `restrict,from=,command=` wrapper for the backup key (or pull-only user +
    sudoers `cat`); extend the pull to `/etc/caddy/sites`,
    `/etc/nftables.d`, `/etc/crowdsec` (excluding credential yamls);
    `shred -u /root/chill0-priv`.
- sdd 4TB is now the ONLY copy of all primary data + media. Young and
  healthy — but zero long self-tests ever, no smartd schedule. (`PVE-5`)
  - Long self-test off-hours + smartd schedule
    `(S/../.././02|L/../../7/03)`; decide the layout TODO (new 2TB vs pool)
    with urgency — photos/family share a torrent spindle.

### Upgrades with security content (P1, by exposure)

- DONE 2026-11-03: Immich server+ML `v3.2.0→v3.3.5` (healthy). (`UPG-1`)
- DONE 2026-11-03: Filebrowser ×3 `1.5.6→2.0.2-stable` (config migrated
  `server.port/baseURL`→`http.*`, DBs backed to `/root/*.bak-nov3`,
  all healthy; old `/share/` links may break — unverified). (`UPG-2`)
- DONE 2026-11-03: Jellyfin `10.11→12.3` (healthy; config backed to
  `/root/jellyfin-config-nov3.tar.gz` 3.6G; full rescan pending user
  check; no patch tags exist — `12.3`, not `12.3.0`). (`UPG-3`)
- DONE 2026-11-03: Jellyseerr→Seerr `v3.5.1` (`init: true`,
  `chown 1000:1000`, state preserved, 307 healthy). (`UPG-4`)
- DONE 2026-11-03: Neko `3.1.5→3.2.0` (healthy). (`UPG-5`)
- Immich Postgres 14 → 17/18, plan before EOL **2026-11-12**: dump+restore
  window. Verify no `vectors` extension (`\dx`) before picking an image;
  prefer waiting for Immich's official bump if it lands. Not breakage on EOL
  day — plan only. (`UPG-12`)

### P2 — hygiene, drift, hardening

- chill-01: Docker 29.8.2→29.9.2 + containerd 2.4.2 + Tailscale 1.104.2;
  extend unattended-upgrades origins (Docker/Tailscale/`trixie-updates`) or
  document manual cadence; `live-restore: true`; LLMNR off; X11Forwarding
  off. (`UPG-15/17`, `CHILL-10/17`, `REPO-21`)
- Relay cleanup: HOST SIDE DONE 2026-11-02 (malice `arr-routing` emptied,
  all post-up rules deleted live, relay `.28` lines never loaded). Guest
  `99-homelab-relay.yaml` removal still open (`CHILL-7`). (`PVE-3`)
- malice: ALL DONE 2026-11-02 (see RUNBOOK maintenance 2026-11-02) —
  sdc fully retired (NFS dropped, debian-01 automount stopped +
  mountpoint removed, fstab commented, `virtiofs0` deleted from 101,
  device offlined; reappears each boot until physically pulled);
  guest 101 cut to takeover bind (fstab rewritten, generator-verified,
  reboot-tested); nft `ip nat` flushed; stale `.48/.79/.118` + `10.30`
  iptables + tailnet DNAT deleted; `arr-routing` emptied;
  `iptables-restore.service` disabled; nfs/rpcbind(+socket) + HA lrm/crm
  disabled; `PermitRootLogin prohibit-password`; 6.17.2 purged; orphan
  snapshot config removed; failing crons deleted; `hermes` fully
  removed; `firewall=1` dropped; OpenTofu tokens +90d expiry (unused
  90d — delete if idle); `swappiness=10`; sdd self-test + smartd
  schedule; `newaliases`; `malice-restic-backup` git-owned + deployed
  with working `OnFailure` (tailnet Gotify, POST 200);
  `/etc/homelab.env` on malice (0600, `gotify.h` URL); non-final dumps
  + ISO + skeletons removed; takeover music ro-bound over pool/bulk;
  sata→scsi both guests (`virtio-scsi-single`, iothread, boot-tested);
  `full-upgrade` → pve-manager 9.2.25 / kernel 7.0.14-26 / qemu 9.2.14
  + clean reboot (75s, public-check green after warmup); TOTP enrolled
  for root@pam 2026-11-02 (verified `tfa.cfg` live).
  STILL OPEN: physical pull of sdc+sda on-site; PVE Gotify notification
  target (mail path still duck.com:25).
  (`PVE-7/8/9/10/11/12/14/15/16/17/18/19`)
- VPS: feed Caddy access.log to CrowdSec (`acquis.d/caddy.yaml` + caddy
  collection; drop dead nginx/apache/syslog acquis); upgrade CrowdSec
  1.4.6→1.8.x + bouncer ≥0.0.28 via packagecloud; fix whitelist (stale
  `109.0.x.x` home IP); disable idle Docker; `vps/bootstrap.sh` must add the
  Cloudsmith Caddy repo (rebuild otherwise gets Caddy **2.6.2**), validate
  Caddy in staging before replacing live sites, cover CrowdSec; add
  `trixie-updates`+Caddy to unattended origins; decide HTTP/3 (allow udp/443
  or disable `h3` — currently advertises and black-holes); document
  IPv4-only or add icmpv6; `apt autoremove` old kernels; delete `.bak`
  clutter + stale certs. (`VPS-8/12/13/14/15/16/17`, `UPG-18`, `EXT-7`)
- Compose/Caddy: shared internal `edge` network + proxy-by-name, then
  unpublish all admin ports from 10.44.0.2 (incl. **Stirling 8091**, missing
  from the old TODO list); pin floating tags (`jellyfin`, `gotenberg:8.38.1`,
  `beszel:0.21.1` both, `postgres:16.15-alpine`, `redis:7.4.11-alpine`);
  Gotify `2.5.0→3.1.1` (breaking v3), Paperless `3.1.3→3.3.4`, edge Caddy
  `2.11.4→2.11.7` (compose AND Makefile), routine P3 batch (*arr, qbit,
  gluetun 3.41.3, flaresolverr 3.5.2 — one advisory UNFIXABLE upstream, slskd,
  wrtag, suwayomi, tika, mumble, MC image; Stirling 3.x after reading notes);
  narrow rw `/mnt/data` to needed subtrees; fix jellyfin UFW comment (wrong —
  published ports bypass UFW); gluetun dependents → `service_healthy`.
  (`REPO-3/8/15/16/23`, `UPG-7/8/9/10/11/13/14`)
- Renovate: NEVER RAN (repo is on Codeberg, zero PRs/issues ever;
  `config:recommended` alone won't track floating tags or Makefile refs).
  Either run self-hosted Renovate (`RENOVATE_PLATFORM=gitea`) with
  dashboard+grouping+customManagers, or delete the file and stop assuming
  updates. (`UPG-19`, `REPO-15`)
- SSH aliases / Makefile: `HOST ?= chill-01` points at a DENIED alias;
  working path is `chill-deploy` (LAN via malice). Set `HOST ?=
  chill-deploy` or fix the alias; fix README/AGENTS/TODO "over Tailscale"
  wording; make `deploy vps host` depend on `check`; strengthen `check`
  (host_ip allowlist via compose JSON, pin `caddy:2.11.7`, `nft -c`).
  (`REPO-13/14`)
- Docs to rewrite: AGENTS (add `games` stack; access matrix — LAN works,
  Tailscale @100.92.173.71 denied from workstation; storage takeover row;
  backup excludes; VPS alias); RUNBOOK (Oct 23 incident; excludes;
  `flush_interval -1` is INVERTED — it disables buffering, use
  `response_buffers`; snapshot map; `/tmp/*.bak` refs gone with tmpfs);
  edge/comms compose comments; `vps/README` (51820/6881, 8088). Record
  `malice-restic-backup`. (`REPO-18`, `PVE-11/13/20`, `CHILL-19`, `VPS-13`)
- Tailnet: identify/remove `fedora`, reconnect/remove `pixel-8` (35d),
  disable key expiry for chill-01/malice (die Mar 2027). (`EXT-12`, `CHILL-16`)
- DECIDE: P2P egress rides the VPS PUBLIC IP (gluetun .4) — a DMCA/abuse
  complaint can suspend the account hosting the entire edge. Accept, move P2P
  egress, or separate VPS. (new)
- Small: MC whitelist in git (`ENABLE_WHITELIST`, default MOTD invites
  griefers) + `RCON_HOST` is a no-op (accept unpublished-only or
  `ENABLE_RCON: false`); HSTS+baseline headers snippet; null MX + CAA +
  DNSSEC; remove dead `transfers.global` from `slskd.yml` (0.26 ignores it —
  tune via API), rotate Prowlarr key (leaks into Sonarr logs); clear stale
  `dockge.db` + old jellyfin-cache dir; Sonarr/Prowlarr indexer noise (eztvx
  451, category 400s). (`EXT-4/8/9/11`, `REPO-5`, `CHILL-13/14/15/18`)

### Reconciliation — old "next" items above that are now stale

- `ensure_virtiofs` guard: DONE in git (`bootstrap.sh:42-50`) — remove item.
- wrtag/8191/qbit `mem_limit`: COMMITTED, not deployed — reword to "deploy".
- Reboot stagger + stirling removal: COMMITTED, not deployed — reword.
- Prune Oct 14/15/18/19 snapshots: already gone via retention — remove.
- IPv4 relay: inert, cleanup only (see P2 above) — rewrite.
- sdc emergency_ro / 0xE5-every-30m / "confirmed DEAD": REWRITTEN 2026-11-02
  (revived-untrusted, rw, NFS+virtiofs live, errors last Oct 23).
- macbook/hermes-01 tailnet lines: not in tailnet; `towa` is the workstation
  — replace with fedora/pixel-8/key-expiry actions.
- slskd self-check / cockpit-blocked-from-VPS / VAAPI flip / Jellyfin cache
  path: VERIFIED done — remove.
- Renovate assumption ("if Renovate tag updates are not enough"): never ran
  — see P2 Renovate item.
- `6881→.4` "stale": LIVE, do not delete — correct the VPS nftables item.
- Beszel `LISTEN=127.0.0.1`: would break the hub — use `172.17.0.1`.
- UFW allowlist approach: cannot filter Docker-published ports — needs
  `DOCKER-USER`/loopback binds; add 8091 to the port list.
- swappiness rationale: misreads virtiofsd RSS (shared guest RAM) — fix text.
