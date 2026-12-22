---
name: homelab-music
description: Use when working on music acquisition, tagging, review, dedupe, library or playback through slskd, Codetta, Octo-Fiesta, wrtag, Navidrome or Feishin.
---

## Scope and inventory

[Media Compose](../../../stacks/media/docker-compose.yml) owns these declarations:

| Service | Role |
|---|---|
| `slskd` | Soulseek client (2 GiB memory cap); [config](../../../stacks/media/config/slskd/slskd.yml) and completion hook feed the inbox under `/mnt/data/media/music/inbox/slskd/complete`. |
| `codetta` | Music management; mounts the music tree and slskd completion inbox. |
| `octo-fiesta` | Downloads missing tracks in album mode into `/mnt/data/media/downloads/octo-fiesta`, not the library. Public `fiesta.malice.biz`. |
| `wrtag` | Reviews and tags releases; curated output under `clean/<artist>/(<year>) <album>`, with track/disc numbering. |
| `navidrome` | Reads `/mnt/data/media/music` as `/music:ro`; public `nvdr.malice.biz`. The mount does not establish which roots the live server indexes. |
| `feishin` | Public `player.malice.biz`; plays through Octo-Fiesta. |

`slskd`, `codetta`, and `wrtag` have private routes only. slskd has web auth; its completion hook uses a wrtag API key. wrtag UI has no standalone auth by design; private Caddy/Tailscale is the boundary, and `/op/` requires a key. The user upload inbox is `/mnt/data/media/music/inbox/user` via `filebrowser-upload` ([apps](../homelab-apps/SKILL.md)). Load [edge](../homelab-edge/SKILL.md) for gluetun or exposure changes.

## Before changing

- [Music import](../../../host/homelab-music-import) and its [06:15 timer](../../../host/homelab-music-import.timer) classify staging: merge missing tracks without overwriting existing ones, quarantine exact duplicates, hold incomplete new albums, and queue complete releases. [wrtag import](../../../host/homelab-wrtag-import) queues reviewed directories; [music dedupe](../../../host/homelab-music-dedupe) hash-dedupes the review tree.
- Never force-confirm or bulk-queue partial releases. Check live Navidrome library selections before bulk import; overlapping roots can index tracks twice. See the [partial-album incident](../../../RUNBOOK.md#maintenance-2026-11-20-music-pipeline-stops-re-importing-partial-albums).

## Verify

From the root, run `python3 host/homelab-music-import --self-check` and `python3 host/homelab-music-dedupe --self-check` as in `make check`. For an authorized live operation start with import `--dry-run`, dedupe without `--apply`, or read-only inspection if the affected command offers no non-writing mode. After gap-fill, compare a pre-existing track's SHA-256 before and after; check the added tracks and expected queue/review outcome.
