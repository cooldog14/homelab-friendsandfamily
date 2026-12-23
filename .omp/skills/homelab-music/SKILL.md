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

slskd and Codetta are private. The user upload inbox is `/mnt/data/media/music/inbox/user` via `filebrowser-upload` ([apps](../homelab-apps/SKILL.md)). Load [edge](../homelab-edge/SKILL.md) for Gluetun or exposure changes.

## Before changing

- Restore Codetta's listening and MusicBrainz refresh SQLite dumps with the music files. Do not restart legacy wrtag hooks.
- Never force-confirm or bulk-queue partial releases. Check live Navidrome library selections before bulk import; overlapping roots can index tracks twice. See the [partial-album incident](../../../RUNBOOK.md#maintenance-2026-11-20-music-pipeline-stops-re-importing-partial-albums).

## Verify

Run `python3 host/homelab-music-dedupe --self-check` as in `make check`. Start dedupe without `--apply`. Check a pre-existing track's SHA-256 before and after gap-fill, the added tracks and the review outcome.
