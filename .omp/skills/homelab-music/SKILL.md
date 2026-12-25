---
name: homelab-music
description: Use when working on music acquisition, tagging, review, dedupe, library or playback through slskd, Codetta, Navidrome, JellyFiesta or Jellyfin.
---

## Scope and inventory

[Media Compose](../../../stacks/media/docker-compose.yml) manages slskd, Codetta and Navidrome. [JellyFiesta](#jellyfiesta) deploys separately.

| Service | Role |
|---|---|
| `slskd` | Soulseek client. [Config](../../../stacks/media/config/slskd/slskd.yml) shares the music, movies and TV trees read-only (music inbox excluded); only `inbox/slskd` is writable. No personal trees are mounted. |
| `codetta` | Music management, review and tagging. Mounts `/mnt/data/media/music` as `/music`. Replaces wrtag and the old import timer. |
| `navidrome` | Reads `/mnt/data/media/music` as `/music:ro`; public `nvdr.malice.biz`. The mount does not establish which roots the live server indexes. |
| `jellyfiesta` | Separate private Compose project on `media_default`. Self-contained v2 engine: local Jellyfin/inbox lookup, direct Deezer FLAC/MP3 acquisition and album download, and temporary YouTube fallback. No Octo-Fiesta or Subsonic dependency. |

slskd and Codetta are private. The user upload inbox is `/mnt/data/media/music/inbox/user` via `filebrowser-upload` ([apps](../homelab-apps/SKILL.md)). Load [edge](../homelab-edge/SKILL.md) for Gluetun or exposure changes.

## Before changing

- Restore Codetta's listening and MusicBrainz refresh SQLite dumps with the music files. Do not restart legacy wrtag hooks.
- Never force-confirm or bulk-queue partial releases. Check live Navidrome library selections before bulk import; overlapping roots can index tracks twice. See the [partial-album incident](../../../RUNBOOK.md#maintenance-2026-11-20-music-pipeline-stops-re-importing-partial-albums).

## JellyFiesta

The public fork is `github.com/cooldog14/jellyfiesta` (fork of
`DrGitStone/JellyMusicDiscovery`, branch `jellyfiesta-v2`). The private deploy
source is `chill-01:/opt/jellyfiesta/repo.git`; deploy branch
`jellyfiesta-v2` at `/opt/jellyfiesta/source` (Compose project `jellyfiesta`) using
`compose.v2.yaml` plus the [host overlay](../../../stacks/media/config/jellyfiesta/compose.override.yaml).
The root-owned `/opt/jellyfiesta/.env` supplies the dedicated `JellyFiesta` Jellyfin API key,
`DEEZER_ARL`, `MEDIA_NETWORK=media_default`, `MUSIC_ROOT=/mnt/data/media/music`,
`INBOX_HOST=/mnt/data/media/music/inbox/jellyfiesta`, `STATE_HOST=/mnt/fast/jellyfiesta/state`,
`YOUTUBE_CACHE_HOST=/mnt/fast/jellyfiesta/youtube` and `DEEZER_QUALITY=FLAC`.
Never publish companion ports. Keep `/mnt/fast/jellyfiesta/youtube` and its
[cache expiry](../../../stacks/media/config/jellyfiesta/jellyfiesta.conf) under `/etc/tmpfiles.d/`.

The v2 engine resolves owned files first through Jellyfin and its inbox catalog, streams
the local file with the right audio MIME type and Range 206, acquires missing Deezer
tracks directly as FLAC using Deezer's `BF_CBC_STRIPE` Blowfish decryption,
and falls back to temporary YouTube only when no provider matches. Album acquisition
writes `{artist}/{album}/{track} - {title}.flac` under
`/mnt/data/media/music/inbox/jellyfiesta`, skips cached or owned tracks, and tags files.
Playing any JellyFiesta track with an album id schedules one background backfill of the
album's missing tracks, including cached inbox tracks; playback resolves immediately.
`JELLYFIESTA_ALBUM_DELAY` seconds (default 2) are waited before the job and between
missing tracks. Local Jellyfin files never trigger downloads.
The retired Octo-Fiesta downloads remain under `/mnt/data/media/music/inbox/octo-fiesta`
as library content; JellyFiesta uses its own inbox directory.

The private HTTP API exposes `GET /search/albums` for album search,
`GET /albums/{id}` for album details, `POST /jobs/acquire-album` to start
album acquisition, and `GET /jobs/{id}` to inspect job status. Codetta connects
to `http://jellyfiesta:8077` with `CODETTA_JELLYFIESTA=on` and
`CODETTA_JELLYFIESTA_URL=http://jellyfiesta:8077`; set
`CODETTA_JELLYFIESTA_INBOX_DIR=/jellyfiesta-inbox` and mount host
`/mnt/data/media/music/inbox/jellyfiesta` there. Keep Codetta's existing
`/inbox` bind and set `CODETTA_INBOX_DIR=/inbox` for its `@inbox` folder.

Check `/health` for `provider: filesystem+deezer` and `local_library_configured: true`;
verify a known owned track streams byte-identically to disk, album acquisition produces
FLAC files, and a second album request skips them without downloading.
Redeploy with the media and JellyFiesta env files and `compose.v2.yaml` plus the overlay.

### Next-track preparation

JellyFiesta uses authenticated play reports with `NowPlayingQueue` and progress at 70% to warm one successor. It reads up to 128 KiB of owned audio or calls the private engine `POST /prepare` for a two-minute metadata/owned-file lookup. No acquisition or play history for skipped tracks. Clients that omit the queue cannot use this optimization.

### Search latency

JellyFiesta waits up to 200 ms for external music matches when local results
exist, 1.5 s otherwise. Artist album/video enrichment gets 250 ms when the
page already has results. A slow provider can populate a later search.
Compare cold and repeated `/Search/Hints` requests and verify owned hits
still precede remote tracks. Only public metadata is shared across requests.

## Verify

Run `python3 host/homelab-music-dedupe --self-check` as in `make check`. Start dedupe without `--apply`. Check a pre-existing track's SHA-256 before and after gap-fill, the added tracks and the review outcome. `host/homelab-music-organize` (dry-run by default, `--apply` to rename) normalizes `clean` album folders to `Artist/Album (Year)` from tags and skips destination conflicts.
