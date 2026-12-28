---
name: homelab-music
description: Use when working on music acquisition, tagging, review, dedupe, library or playback through slskd, Codetta, JellyFiesta or Jellyfin.
---

## Scope and inventory

[Media Compose](../../../stacks/media/docker-compose.yml) manages slskd, Codetta and AudioMuse-AI. [JellyFiesta](#jellyfiesta) deploys separately.

| Service | Role |
|---|---|
| `slskd` | Soulseek client. [Config](../../../stacks/media/config/slskd/slskd.yml) shares the music, movies and TV trees read-only (music inbox excluded); only `inbox/slskd` is writable. No personal trees are mounted. |
| `codetta` | Music management, review and tagging. Mounts `/mnt/data/media/music` as `/music`. |
| `audiomuse-postgres`, `audiomuse-flask`, `audiomuse-worker` | AudioMuse-AI 3.9.0 sonic analysis for Jellyfin music. Private `audiomuse.1x8.me`; no published ports (Jellyfin uses `http://audiomuse-flask:8000` on the media network). PostgreSQL state in `state/audiomuse/postgres`, plugin caches in `state/audiomuse/plugins-*`, temp audio in `/mnt/fast/audiomuse-cache/`. |
| `jellyfiesta` | Separate private Compose project on `media_default`. Self-contained v2 engine: local Jellyfin/inbox lookup, direct Deezer FLAC/MP3 acquisition and album download, and temporary YouTube fallback. |

Jellyfin music libraries:

- `Music: Clean` (`/mnt/data/media/music/clean`, `Artist/Album (Year)`) is the curated source of truth. `host/homelab-music-organize` normalizes its folder names from tags (dry-run by default).
- `Music: Bandcamp` (`/mnt/data/media/music/messy/Bandcamp` raw dump). Tracks already present in `clean` are removed from Bandcamp rather than the other way round.
- `Music: Messy` (`/mnt/data/media/music/messy/Recovered archive` only). `messy/dumpsterfire` is not a library path so scans skip its corrupt files, but its previously indexed items stay visible in Jellyfin until manually cleaned.
- MusicBrainz metadata fetching is disabled on music libraries to avoid scan timeouts; TheAudioDB stays enabled for art. Local tags and `cover.*` files are primary; clean album folders have local cover files backfilled from Jellyfin art.

slskd and Codetta are private. The user upload inbox is `/mnt/data/media/music/inbox/user`, reachable through the private Filebrowser at `files.1x8.me` ([apps](../homelab-apps/SKILL.md)). Load [edge](../homelab-edge/SKILL.md) for Gluetun or exposure changes.

## Before changing

- Restore Codetta's listening and MusicBrainz refresh SQLite dumps with the music files.
- Never force-confirm or bulk-queue partial releases. See the [partial-album incident](../../../RUNBOOK.md#maintenance-2026-11-20-music-pipeline-stops-re-importing-partial-albums).

## AudioMuse-AI

AudioMuse-AI provides sonic similarity for Jellyfin music (Instant Mix, similar-songs
playlists, clustering, mood/text search, Finamp Radio mode). It is CPU-only on chill-01:
the published `-nvidia` image needs CUDA 13 (driver >= 580), the GTX 1080 host driver is
550 and stays with Jellyfin NVENC. The worker is capped at 8 GiB / 4 CPUs so two vCPUs
remain for playback transcodes.

- The Jellyfin plugin lives at `state/jellyfin-config/plugins/AudioMuseAI_12.2.0.0/`
  (release `audiomuse-ai_12.2.0.0.zip`, targetAbi `12.0.0.0`, compatible with 12.4).
  Its configuration endpoint is `http://audiomuse-flask:8000` with an API token.
  Restart Jellyfin after changing the plugin configuration: scheduled-task instances
  construct their HTTP client with the BackendUrl they saw at instantiation (the
  default `http://192.168.3.14:8000` hangs the analysis task otherwise).
- In AudioMuse's Setup Wizard add the Jellyfin server with the internal URL
  `http://jellyfin:8096`, a dedicated API key, and set the **library filter** to
  `Music: Clean` so Bandcamp/Messy are never analyzed. The first analysis covers ~8.6k
  tracks (726 clean albums) and runs in the background; later runs are incremental
  (Jellyfin schedules the AudioMuse AI analysis/clustering tasks). AudioMuse UI login
  (`admin`) and the API token are in `state/audiomuse/credentials.json` (0600).
- Also installed for Jellyfin 12.4: Playback Reporting 19.0.0.0 and LrcLib Lyrics
  5.0.0.0. `Music: Clean` uses AudioMuse AI as similar-items provider (+ ListenBrainz
  for artists) and LrcLib Lyrics as lyric fetcher; lyrics stay in Jellyfin metadata
  because the music bind is read-only (`SaveLyricsWithMedia` false).
- Volume/password: `AUDIOMUSE_POSTGRES_PASSWORD` in media `.env` (never git). Postgres
  live data is excluded from restic; restore from the nightly `audiomuse.sql` dump.
- Verify `https://audiomuse.1x8.me/api/health` returns 200 through the blackbox probe,
  the plugin appears active in Jellyfin, and clustered/Instant Mix results return songs
  from `Music: Clean` only. Watch `docker stats` for worker memory and `/mnt/fast`
  free space during the first pass.

## JellyFiesta

The public fork is `github.com/cooldog14/jellyfiesta` (fork of
`DrGitStone/JellyMusicDiscovery`, branch `jellyfiesta-v2`). The private deploy
source is `chill-01:/opt/jellyfiesta/repo.git`; deploy branch
`jellyfiesta-v2` at `/opt/jellyfiesta/source` (Compose project `jellyfiesta`) using
`compose.v2.yaml` plus the [host overlay](../../../stacks/media/config/jellyfiesta/compose.override.yaml).
The root-owned `/opt/jellyfiesta/.env` supplies the dedicated `JellyFiesta` Jellyfin API key,
`DEEZER_ARL`, `MEDIA_NETWORK=media_default`, `MUSIC_ROOT=/mnt/data/media/music`,
`INBOX_HOST=/mnt/data/media/music/inbox/jellyfiesta`, `STATE_HOST=/mnt/fast/jellyfiesta/state`,
`YOUTUBE_CACHE_HOST=/mnt/fast/jellyfiesta/youtube`, `DEEZER_QUALITY=FLAC` and optionally
`QOBUZ_USER_AUTH_TOKEN`, `QOBUZ_USER_ID`, `QOBUZ_QUALITY` (plus `QOBUZ_APP_ID` and
`QOBUZ_APP_SECRET` for non-web-app tokens).
Never publish companion ports. Keep `/mnt/fast/jellyfiesta/youtube` and its
[cache expiry](../../../stacks/media/config/jellyfiesta/jellyfiesta.conf) under `/etc/tmpfiles.d/`.

The v2 engine resolves owned files first through Jellyfin and its inbox catalog, streams
the local file with the right audio MIME type and Range 206, acquires missing tracks
from Qobuz (when configured, before Deezer) or directly from Deezer as FLAC using
`BF_CBC_STRIPE` Blowfish decryption, and falls back to temporary YouTube only when
no provider matches. Album acquisition
writes `{artist}/{album}/{track} - {title}.flac` under
`/mnt/data/media/music/inbox/jellyfiesta`, skips cached or owned tracks, and tags files.
Playing any JellyFiesta track with an album id schedules one background backfill of the
album's missing tracks, including cached inbox tracks; playback resolves immediately.
`JELLYFIESTA_ALBUM_DELAY` seconds (default 2) are waited before the job and between
missing tracks. Local Jellyfin files never trigger downloads.
Octo-Fiesta downloads live under `/mnt/data/media/music/inbox/octo-fiesta`
as library content; JellyFiesta uses its own inbox directory.

The private HTTP API exposes `GET /search/albums` for album search,
`GET /albums/{id}` for album details, `POST /jobs/acquire-album` to start
album acquisition, and `GET /jobs/{id}` to inspect job status. Codetta connects
to `http://jellyfiesta:8077` with `CODETTA_JELLYFIESTA=on` and
`CODETTA_JELLYFIESTA_URL=http://jellyfiesta:8077`; set
`CODETTA_JELLYFIESTA_INBOX_DIR=/jellyfiesta-inbox` and mount host
`/mnt/data/media/music/inbox/jellyfiesta` there. Keep Codetta's existing
`/inbox` bind and set `CODETTA_INBOX_DIR=/inbox` for its `@inbox` folder.

Check `/health` for the configured provider list (for example `provider: filesystem+qobuz+deezer`)
and `local_library_configured: true`;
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
