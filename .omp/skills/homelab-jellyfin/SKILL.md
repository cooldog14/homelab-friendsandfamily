---
name: homelab-jellyfin
description: Use when working on Jellyfin, hardware transcodes, subtitles or the movie and TV acquisition pipeline through Jellyseerr, Radarr, Sonarr, qBittorrent, Prowlarr, FlareSolverr or Bazarr.
---

## Scope and inventory

[Media Compose](../../../stacks/media/docker-compose.yml) declares the pipeline:

| Service | Role |
|---|---|
| `jellyseerr` | `requests.malice.biz`; sends movie/TV requests to Radarr/Sonarr. |
| `suggestarr` | Private `suggestarr.1x8.me`; reads Jellyfin history and requests similar titles through Seerr/Radarr/Sonarr. State in `state/suggestarr`. |
| `radarr`, `sonarr` | Organize movies/TV; import from `/mnt/pool/downloads` into `/mnt/pool/media/movies` and `/mnt/pool/media/tv`. |
| `prowlarr`, `flaresolverr` | Indexer management and challenge handling. FlareSolverr has a 2.5 GiB memory cap. |
| `qbittorrent` | Acquisition into the shared downloads path. Normal global upload cap: **30,500 KiB/s (~250 Mbps)**, leaving uplink headroom for remote Jellyfin. |
| `bazarr` | Writes subtitles alongside library media. |
| `aiostreams` | Gelato source configuration via SSH tunnel to host loopback `:8300`; runtime data under `stacks/media/state/aiostreams`. Jellyfin uses `http://aiostreams:3000` on the media network. |
| `jellyfin` | Playback from read-only `/pool/movies`, `/pool/tv` and `/data/media/music`; libraries are Movies, Shows, and split music libraries Music: Clean (`/clean`), Music: Bandcamp (`/messy/Bandcamp`) and Music: Messy (`/messy/Recovered archive` + `/messy/dumpsterfire`, excludes Bandcamp and inbox); `/dev/dri` provides the passed-through UHD 630 and the Compose NVIDIA device reservation provides the passed-through GTX 1080 for NVENC (with `nvidia-container-toolkit`); `/mnt/fast/jellyfin-cache` maps to `/cache`. Gelato stages in `/downloads/gelato` (host `/mnt/pool/downloads/gelato`, Arr `/pool/downloads/gelato`). |

Jellyfin binds `10.44.0.2:8096` for `jellyfin.malice.biz` and `192.168.1.200:8096` for direct LAN TV playback. `jellyfin.1x8.me` uses the private Caddy bridge. Known proxies: `10.44.0.1` and `172.26.0.250` only. Local networks: LAN `192.168.1.0/24`, tailnet `100.64.0.0/10`, media and edge `172.21.0.0/16`, `172.26.0.0/16`, loopback `127.0.0.0/8`. Radarr, Sonarr, Bazarr, qBittorrent, Prowlarr and Suggestarr have private management routes. FlareSolverr is an internal dependency.

Gelato `PlaybackFailover` retries failed default starts, not manual versions or mid-stream disconnects. Preserve a compact 1080p option among eight links when available. Compare playback negotiation with and without `MaxStreamingBitrate`; remote user limits override the server remote limit. A limit below every source still needs transcoding. Check FFmpeg filters for actual burn-in before changing subtitle settings.

Prefer `https://jellyfin.1x8.me` for Tailscale clients (the dashboard's
media link), `http://192.168.1.200:8096` for trusted LAN TVs, and the public
hostname only for external clients. Saved client addresses must be changed
on the device; do not globally advertise the LAN IP to remote users.

Keep Gelato mixed mode off so local files skip remote source lookup. The
one-hour stream TTL suppresses repeat syncs per user and title. **Purge
streams** deletes alternate versions and invalidates warm results. Set its
Jellyfin scheduled task to weekly Wednesday 01:10 Europe/Paris, not the
default rolling seven-day interval. Do not purge to benchmark a warm open.

Keep the Web/TV home useful for new users: My Media tiles, Continue Watching,
Next Up, Latest Media (recently added movies/series/music) and Continue
Listening. Both users' `DisplayPreferences/usersettings?client=emby` CustomPrefs
set `homesection0=smalllibrarytiles`, `homesection1=resume`,
`homesection2=nextup`, `homesection3=latestmedia`, `homesection4=resumeaudio`
and `homesection5..9=none`. `UserConfiguration.LatestItemsExcludes` hides only
Streaming Movies and Streaming Shows from latest-media sections on clients that
ignore the Web home layout. `UserConfiguration.OrderedViews` orders tiles as
Movies, Shows, Music: Clean, Music: Bandcamp, Music: Messy, Streaming Movies,
Streaming Shows. Keep `MyMediaExcludes` empty so every library tile and header
remains available. Server Branding `CustomCss` sets
`.homeSectionsContainer .verticalSection { content-visibility: auto;
contain-intrinsic-size: auto 350px; }` for offscreen lazy rendering; keep this
CSS-only so it does not depend on the third-party JavaScript Injector plugin.
Jellyfin Web persists React Query data in IndexedDB for 60 seconds, so reload
(or wait a minute) before judging a home-preference change.

Gelato search returns library results first, then at most 6 AIOStreams titles
(`SearchOnlineLimit`, default 6; 0 asks the addon for no results). Jellyfin
Web's large unpaged global search (limit above 200, normally 800) is capped to
`SearchResultCap` 120 with room kept inside the cap for the online titles;
small paged client requests keep their page size. Filtered AIOStreams search
metas are cached for 5 minutes per user, normalized query, requested types and
search folders in the addon cache region (single-flight, cleared on a config
save). Both settings are on Gelato's Search tab and implemented in the local
Gelato fork's `SearchActionFilter`; preserve them when updating that build.
JellyFiesta's `MusicSearchActionFilter` still appends its own remote music
hits after the Gelato response, so a broad Web search can return more than the
120-result Gelato cap.

## Before changing

- Radarr and Sonarr mount the pool at `/pool` with non-library children masked by empty read-only tmpfs (`dump`, `lost+found`, `private`, `takeover-primary`, `media/music`, and the other Arr's library). Their libraries are `/pool/media/movies` and `/pool/media/tv`; Bazarr binds only those two library paths. qBittorrent keeps only `/pool/downloads`, never all of `/mnt/data`. Check roots, queues and saved paths before narrowing further.
- Manage indexers in Prowlarr and sync both apps. Knaben covers both, showRSS feeds Sonarr, and TorrentsCSV is search-only in Prowlarr unless categories match. Test through the actual VPN path, not from a laptop. Check both Arr health APIs after sync.

- qBittorrent saves the cap in its persistent `state/qbittorrent` config, not in Compose. If rebuilding without that state, set **Settings → Speed → Global Rate Limits → Upload** to `30500` KiB/s (not the alternative limit). With alternative mode off, verify that `/api/v2/transfer/uploadLimit` returns `31232000` bytes/s.

- Before starting AIOStreams on a new host, create `state/aiostreams/instance.env` with mode `0600` and a locally generated `SECRET_KEY` (32 random bytes, hex encoded). Never put the key, provider credentials or the configured manifest URL in Git. Forward localhost with `ssh -N -L 8300:127.0.0.1:8300 chill-01`, open `http://localhost:8300/stremio/configure`, and copy the saved manifest URL into Gelato with `http://aiostreams:3000` in place of `http://localhost:8300`. Keep AIOStreams playback proxying off so Gelato gets upstream media URLs directly.

 - Preserve the read-only library, fast-disk cache and device mapping. Check the actual transcode method and render device; a configured device mapping alone does not prove hardware transcoding. See the [disk-full/cache recovery](../../../RUNBOOK.md#incident-2026-09-20-jellyfin-disk-full-then-green-glitch).
- Jellyfin uses NVENC on the passed-through GTX 1080 (`hostpci1 01:00` on malice, vfio-pci bound; `nvidia-driver` installed in chill-01; `nvidia-container-toolkit` runtime). Verify with `nvidia-smi` in chill-01 and an `h264_nvenc` ffmpeg test inside `media-jellyfin-1`; the UHD 630 `/dev/dri` remains mapped as QSV/VAAPI fallback. The 8 GiB card is shared with the resident `qwen3:1.7b` Ollama model (~1.8 GiB) and future STT inference; GeForce 550 driver caps NVENC at 8 concurrent sessions, and capacity drops when another model occupies VRAM.
- Keep AIOStreams **Filters → Results → Limit** set to Independent with **Global Limit 35** and **Resolution Limit 7**. Gelato 0.26.31.1 creates one Jellyfin alternate-version row per stream AIOStreams returns; unbounded results (1622 for Endgame on 2026-12-23) OOM the Jellyfin container on startup tasks. After any AIOStreams config change, DB restore or plugin update, verify `/stremio/<uuid>/<token>/stream/movie/tt4154796.json` returns ≤35 streams and check for runaway `BaseItems` version rows. Keep `preferredLanguages` French then English with `language` and `subtitle` sort criteria after `library`, and keep the `opensubtitles` (OpenSubtitles v3) preset enabled: Gelato's `SubtitleProvider` queries AIOStreams `/subtitles`, so without a subtitle addon streaming titles auto-download 0 subtitles.
- For shared gluetun namespace/bindings or private/public route changes, load [edge](../homelab-edge/SKILL.md). For underlying mounts, load [storage](../homelab-storage/SKILL.md). For acquisition failures see the [path and subnet incident](../../../RUNBOOK.md#incident-2026-10-14-requests-failed-stale-arr-paths--qbit-subnet-drift).

## JellyFiesta music

JellyFiesta 0.2.0.0 runs alongside Gelato in `state/jellyfin-config/plugins/JellyFiesta_0.2.0.0`.
Use the [music guide](../homelab-music/SKILL.md#jellyfiesta) for its private engine
`http://jellyfiesta:8077`. Build with `make -C plugin/source package` in the matching
JellyFiesta checkout; extract the ZIP into the versioned folder, not alongside another
Music Discovery plugin. Check for active playback before restarting only Jellyfin.
Verify `/mdiscover/health` reports version 0.2.0, local-first album results, cloud badges
and playback; confirm an owned library file streams from disk without Deezer or YouTube
acquisition. To roll back, move that plugin folder outside `plugins` and restart Jellyfin.

## Gelato staging and import

The local Gelato build ([cooldog14/Gelato](https://github.com/cooldog14/Gelato),
a fork of `lostb1t/Gelato`, not the upstream release ZIP)
also limits each user's sync to eight distinct links after
validating sources. Cached links rank above unknown and uncached links.
Keep the upstream AIOStreams limit of 35 as a separate guard. Verify the
Jellyfin version count per user; other users' versions may coexist. Preserve
both the staging and version-selection changes when updating the plugin.

Gelato queues the played original after 50% actual viewing in one session by any authenticated user. Seeks, pauses and idle gaps do not count. One background transfer runs at up to 80 Mbps, with a 128 GiB file limit and at least 50 GiB free after staging. Keep staging directories writable by Jellyfin (the staging root owner).
Streaming libraries `Streaming Movies` (`/tmp/gelato/streaming-movies`) and `Streaming Shows` (`/tmp/gelato/streaming-shows`) auto-download `eng` and `fra` subtitles (Jellyfin's primary French code; `fre` is an alias) with `SkipSubtitlesIfAudioTrackMatches=false`; the `opensubtitles` preset in AIOStreams supplies them (verify `/stremio/<uuid>/<token>/subtitles/movie/tt1756855.json` returns `fra` and `eng` entries after a config change). `francis` uses default audio track with blank audio preference and English subtitle preference. Original audio is the release's marked track; if a release defaults to a dub, pick the original-audio version explicitly. Jellyfin applies one subtitle preference language at a time, so French is available to select when present rather than an automatic English-to-French fallback.
Gelato stages movies under `Movies/Title (YYYY)/` and episodes under
`TV/Series/Season NN/`. Missing metadata stays flat for review. The daily
`homelab-gelato-import.timer` (06:30 Europe/Paris) organizes recognizable
flat files and moves only files with an accepted Arr proposal, a unique
tracked title at or above 80% similarity (canonical, original or alternate
title), matching year or episode coordinates, and no existing library file.
Radarr/Sonarr alone write to the final libraries and the importer never triggers
searches.
With `--add-missing` (enabled in the systemd service), the importer first adds
an untracked movie or TV series when the Arr TMDB/TVDB lookup returns exactly one
candidate not already in the library with an exact staged title (or alias).
Movies also require a matching year and use the majority quality profile,
`/pool/media/movies`, `monitored=false` and `searchForMovie=false`; series match by
exact unique title because staged episode names carry no year, and use the
majority quality/language profile, series type and season-folder setting,
`/pool/media/tv`, `monitor=none` and no searches. New automatic adds get the
`gelato-auto` tag; existing titles are not mutated. Ambiguous or inexact lookups
stay in review. Per-file Arr errors are reported and skipped; when a ManualImport
submission or command state is uncertain, the importer skips that app's remaining
files to avoid duplicate imports.

Preview with `sudo /usr/local/bin/homelab-gelato-import --dry-run --add-missing`;
run manually with `sudo systemctl start homelab-gelato-import.service`. Review
decisions with `sudo journalctl -u homelab-gelato-import.service` or inspect
staged files in Radarr/Sonarr Manual Import.

## Capacity and benchmark limits

The GTX 1080 (8 GiB, NVENC/NVDEC) was added 2026-12-27 for transcoding plus light LLM inference; the 2026-12-24 UHD 630 ceiling below predates it and has not been re-benchmarked with NVENC.

`chill-01` has 6 vCPU and 22 GiB RAM (static, balloon disabled); Jellyfin's Compose limit is 6 GiB (3 GiB on 2026-12-24, raised to 4 GiB then 6 GiB on 2026-12-27 for NVENC/4K concurrency headroom; GPU capacity, not RAM, remains the transcode ceiling).
On 2026-12-24 a LAN benchmark at `http://192.168.1.200:8096` with four concurrent
1080p 10-bit HEVC sources forced through VAAPI H.264 at ~11.6 Mbps plus four
music streams and 700 MB Gelato staging saturated the UHD 630 `vcs0` engine
(99.6%) with 2.18 GiB container peak, no OOM, 8.1 s cold video startup, 0
playback failures, and 53 Mbps steady LAN TX. Four FHD hardware transcodes is
the measured ceiling; estimate at most 1–2 concurrent 4K hardware transcodes and
prefer 4K direct play. Do not add vCPU/RAM instead of GPU capacity. Sample GPU
engine use on chill-01 with `sudo timeout 5 intel_gpu_top -d sys:/sys/devices/pci0000:00/0000:00:10.0 -J -s 1000`
(installed by bootstrap; the Intel card is `card1`, not the default virtual VGA).
Full numbers are in the [RUNBOOK benchmark entry](../../../RUNBOOK.md#maintenance-2026-12-24-jellyfin-capacity-benchmark-and-vm-resize).

## Verify

After an authorized playback change, play representative media from the affected route, enable a subtitle for subtitle changes, and confirm the actual hardware transcode in session/log output when relevant. After acquisition changes, trace a request through queue, download, import and Jellyfin visibility; a green container alone does not prove import.
