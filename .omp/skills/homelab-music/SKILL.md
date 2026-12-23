---
name: homelab-music
description: Use when working on music acquisition, tagging, review, dedupe, library or playback through slskd, Codetta, Octo-Fiesta, Navidrome or Feishin.
---

## Scope and inventory

[Media Compose](../../../stacks/media/docker-compose.yml) owns these declarations:

| Service | Role |
|---|---|
| `slskd` | Soulseek client. [Config](../../../stacks/media/config/slskd/slskd.yml) shares the music tree read-only; only `inbox/slskd` is writable within it. |
| `codetta` | Music management, review and tagging. Mounts `/mnt/data/media/music` as `/music`. Replaces wrtag and the old import timer. |
| `octo-fiesta` | Downloads missing tracks in album mode into `/mnt/data/media/music/inbox/octo-fiesta`. Public `fiesta.malice.biz`. |
| `navidrome` | Reads `/mnt/data/media/music` as `/music:ro`; public `nvdr.malice.biz`. The mount does not establish which roots the live server indexes. |
| `feishin` | Public `player.malice.biz`; plays through Octo-Fiesta. |
| `jellyfiesta` | Separate private Compose project on `media_default`. Jellyfin streams through `fiesta-cache` (Deezer, then YouTube fallback); favoriting a remote Deezer track uses `fiesta-stage` to save only that track under `/mnt/data/media/downloads/jellyfiesta`, outside the indexed music tree. No automatic import. |

slskd and Codetta are private. The user upload inbox is `/mnt/data/media/music/inbox/user` via `filebrowser-upload` ([apps](../homelab-apps/SKILL.md)). Load [edge](../homelab-edge/SKILL.md) for Gluetun or exposure changes.

## Before changing

- Restore Codetta's listening and MusicBrainz refresh SQLite dumps with the music files. Do not restart legacy wrtag hooks.
- Never force-confirm or bulk-queue partial releases. Check live Navidrome library selections before bulk import; overlapping roots can index tracks twice. See the [partial-album incident](../../../RUNBOOK.md#maintenance-2026-11-20-music-pipeline-stops-re-importing-partial-albums).

## JellyFiesta

The private source remote is `chill-01:/opt/jellyfiesta/repo.git`, branch `jellyfiesta`.
Release `1a2fcc9cf2` runs from `/opt/jellyfiesta/source` with the
[host overlay](../../../stacks/media/config/jellyfiesta/compose.override.yaml).
From there use `sudo docker compose -p jellyfiesta --env-file /opt/stacks/media/.env --env-file /opt/jellyfiesta/.env -f compose.yaml -f /opt/stacks/media/config/jellyfiesta/compose.override.yaml`.
The second env file holds the dedicated non-admin Navidrome login, `MEDIA_NETWORK=media_default`
and `STAGING_PATH=/mnt/data/media/downloads/jellyfiesta`. After a media ARL change,
dry-run then recreate `fiesta-cache fiesta-stage` too. Never publish companion ports.
Pre-create both cache directories under `/mnt/fast/jellyfiesta` and staging as `1000:1000`;
install [cache expiry](../../../stacks/media/config/jellyfiesta/jellyfiesta.conf) under `/etc/tmpfiles.d/`.
Check a known remote track for `audio/flac`, HTTP 206 and a matching staged checksum.

## Verify

Run `python3 host/homelab-music-dedupe --self-check` as in `make check`. Start dedupe without `--apply`. Check a pre-existing track's SHA-256 before and after gap-fill, the added tracks and the review outcome.
