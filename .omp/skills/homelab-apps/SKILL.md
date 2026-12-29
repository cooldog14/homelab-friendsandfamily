---
name: homelab-apps
description: Use when working on Filebrowser, Immich uploads, Stirling PDF, Suwayomi, Vaultwarden, FreshRSS or Syncthing.
---

## Scope and inventory

| Stack | Compose services and declared access |
|---|---|
| [apps](../../../stacks/apps/docker-compose.yml) | `filebrowser`: private `fi.1x8.me`, `/mnt/data` as `/srv`, with `/mnt/pool/downloads`, `/mnt/pool/media/movies` and `/mnt/pool/media/tv` mounted under `/srv/downloads` and `/srv/media/`. See [Filebrowser config](../../../stacks/apps/config/filebrowser/config.yaml). `stt`: private `stt.1x8.me` (`/health` probe); OpenAI-compatible Whisper-style API (`POST /v1/audio/transcriptions`, `GET /v1/models`) backed by `moondream/parakeet-ultra` via transformers/`ParakeetForTDT` float32 on the GTX 1080 (~2.4 GiB VRAM; generation config/processor from `nvidia/parakeet-tdt-0.6b-v3`), ffmpeg decode of wav/mp3/webm/ogg via `imageio-ffmpeg`, serialized requests. Venv and HF cache at `/mnt/fast/stt-cache`; API key in host `.env` (`STT_API_KEY`, required as `Authorization: Bearer <key>` on `/v1/*`, `/health` public). Tailnet-only. |
| [photos](../../../stacks/photos/docker-compose.yml) | `immich-server`: `photos.malice.biz` and private `im.1x8.me`; bind `/mnt/data/photos:/data` with `UPLOAD_LOCATION=/data`. `immich-db`, `immich-redis`: internal. |
| [docs](../../../stacks/docs/docker-compose.yml) | `stirling-pdf`: private `pdf.1x8.me`; persists under `/mnt/data/apps/stirling`. |
| [media](../../../stacks/media/docker-compose.yml) | `suwayomi`: `mg.malice.biz` and private `sw.1x8.me`; Tachidesk state in `/mnt/data/apps/suwayomi`. |
| [personal](../../../stacks/personal/docker-compose.yml) | `vaultwarden`: private `v.1x8.me`; `freshrss`: private `r.1x8.me`; `syncthing`: host network, GUI `172.17.0.1:8384` behind private `s.1x8.me`, sync 22000 (tailnet only; UFW allows `tailscale0`, no LAN rule), user 1000. Data under `/mnt/data/apps/{vaultwarden,freshrss,syncthing}`; SQLite dumps and path in chill `host/backup.sh`. |

## Before changing

- Follow [storage hard rules](../homelab-storage/SKILL.md#hard-rule-data-placement): user app data only under `/mnt/data/apps/<app>/`, never `/opt/<app>/state`; add SQLite dumps in `host/backup.sh`.
- Check the server's actual `/data` mount is a bind, not an anonymous volume. Stop uploads on mismatch. Preserve both trees until a restored original matches the DB and file hash; `/api/server/ping` alone proves neither.
- Suwayomi requires `/opt/stacks/media/suwayomi-auth-password` to be a nonempty regular file readable by UID 1000 (mode 0600), never a Docker-created directory. Verify anonymous `/api/v1/settings/about` returns 401 after recreation. Never print the password.

- Preserve `/opt/stacks/<stack>/state` and host-managed `.env` files; Filebrowser state is `apps/state/filebrowser-quantum`. Immich PostgreSQL is under photos `state/immich/db`. Stirling persists under `/mnt/data/apps/stirling`. STT builds its venv (torch cu124 + transformers + fastapi/uvicorn) and downloads the Parakeet Ultra backbone/processor into `/mnt/fast/stt-cache` on first start; it loads onto CUDA at startup and keeps ~2.4 GiB VRAM resident. Share the 8 GiB VRAM with Jellyfin NVENC (~2.4 GiB resident leaves ~5.5 GiB for transcodes). Model files are the Apache/CC-BY Parakeet Ultra TDT; generation config and processor come from `nvidia/parakeet-tdt-0.6b-v3` because the Ultra vault ships weights only. `notes` (private `nt.1x8.me`) lives in its own repo `github.com/cooldog14/notes`, deployed at `/opt/notes` as Compose project `notes` (image `cooldog14/notes:local`, joined to `homelab-edge` as alias `notes`, state `/mnt/data/apps/notes/notes.db` on the pool bind, host-only `/opt/notes/.env` `STT_API_KEY`). This infra repo keeps the Caddy route, Prometheus probe, dashboard tile, `/mnt/data/apps/notes` provisioning in `prepare-dirs.sh`, and the `notes.db` SQLite dump in `host/backup.sh`. Update notes by pulling/building in `/opt/notes` (`docker compose up -d --build`), not via the homelab deploy.
- Load [edge](../homelab-edge/SKILL.md) when changing a route; use [storage](../homelab-storage/SKILL.md) for a mount or restore. The upload inbox feeds [music](../homelab-music/SKILL.md); an Immich guest path does not identify a physical disk.
- For a regression use [deploy rollback](../../../RUNBOOK.md#deploy-rollback); restore only when confirmed necessary.

## Verify

From the affected stack directory, use the [`make check`](../../../Makefile) example-env pattern: `(set -e; set -a; [ ! -f .env.example ] || . ./.env.example; set +a; docker compose config -q)`. After an authorized live change, verify the affected route/protocol and the feature itself (e.g. actual upload, PDF edit or Syncthing sync), not just an HTTP status or running container.

 For STT check `https://stt.1x8.me/health` reports `model_loaded: true`, a keyless `/v1/models` returns 401, and an authenticated `POST /v1/audio/transcriptions` with a short WAV/MP3 returns the expected transcript while `nvidia-smi` shows the STT python process resident (~2.4 GiB VRAM). For Notes check `https://nt.1x8.me/health`, create/edit/delete through `/api/notes`, and POST a short WAV to `/api/transcribe` returning text (which exercises the STT proxy). Notes is an installable PWA: `/manifest.webmanifest`, `/sw.js`, `/icon-{192,512}.png`; offline edits live in `localStorage` (`notes-cache-v2`, dirty/deleted sets with client UUIDs) and sync on reconnect via PUT/DELETE; browser install uses Chrome "Install app" over HTTPS.
