---
name: homelab-apps
description: Use when working on Filebrowser, Immich uploads, Paperless, Stirling PDF, Mumble, Neko, Screego, Minecraft or Suwayomi.
---

## Scope and inventory

| Stack | Compose services and declared access |
|---|---|
| [apps](../../../stacks/apps/docker-compose.yml) | `filebrowser`: private `files.1x8.me` (`files.h.malice.biz` fallback), `/mnt/data` as `/srv`, `/mnt/pool` as `/srv/pool`; `filebrowser-family`: public `files.malice.biz`, `/mnt/data/family`; `filebrowser-upload`: public `upload.malice.biz`, `/mnt/data/media/music/inbox/user`. See [Filebrowser config](../../../stacks/apps/config/filebrowser/config.yaml). |
| [photos](../../../stacks/photos/docker-compose.yml) | `immich-server`: `photos.malice.biz` and private `immich.1x8.me` (`immich.h.malice.biz` fallback); bind `/mnt/data/photos:/data` with `UPLOAD_LOCATION=/data`. `immich-machine-learning`, `immich-db`, `immich-redis`: internal. |
| [docs](../../../stacks/docs/docker-compose.yml) | `paperless`: `paperless.malice.biz`; `paperless-db`, `paperless-redis`, `gotenberg`, `tika`: internal. `stirling-pdf`: private `stirling.1x8.me` (`stirling.h.malice.biz` fallback). |
| [comms](../../../stacks/comms/docker-compose.yml) | `mumble`: `mumble.malice.biz:64738` TCP/UDP with ACME cert; `neko`: `neko.malice.biz` plus WebRTC TCP/UDP 52000; `screego`: `screego.malice.biz`, TURN TCP/UDP 3478 and UDP 52100–52200; documented host networking exception. See [comms README](../../../stacks/comms/README.md). |
| [games](../../../stacks/games/docker-compose.yml) | `mc`: Minecraft Paper TCP `mc.malice.biz:25565`. World and config in `/mnt/data/apps/minecraft`. Starts on the latest Paper release; [restarts Tuesdays at 03:00 Europe/Paris](../../../host/homelab-minecraft-restart.timer). |
| [media](../../../stacks/media/docker-compose.yml) | `suwayomi`: `mg.malice.biz` and private `suwayomi.1x8.me` (`suwayomi.h.malice.biz` fallback); Tachidesk state in `/mnt/data/apps/suwayomi`. |
| [personal](../../../stacks/personal/docker-compose.yml) | `vaultwarden`: private `v.1x8.me`; `freshrss`: private `r.1x8.me`; `syncthing`: host network, GUI `172.17.0.1:8384` behind private `s.1x8.me`, sync 22000, user 1000. Data under `/mnt/fast/personal/{state,media/sync}` (moved from debian-01 2026-12-25); SQLite dumps and path in chill `host/backup.sh`. |

## Before changing

- Check the server's actual `/data` mount is a bind, not an anonymous volume. Stop uploads on mismatch. Preserve both trees until a restored original matches the DB and file hash; `/api/server/ping` alone proves neither.
- Suwayomi requires `/opt/stacks/media/suwayomi-auth-password` to be a nonempty regular file readable by UID 1000 (mode 0600), never a Docker-created directory. Verify anonymous `/api/v1/settings/about` returns 401 after recreation. Never print the password.

- Preserve `/opt/stacks/<stack>/state` and host-managed `.env` files; Filebrowser instances have separate DB directories (`filebrowser-quantum`, `filebrowser-family`, `filebrowser-upload`). Immich PostgreSQL is under photos `state/immich/db`; Paperless PostgreSQL is under docs `state/paperless-db`, separate from `/mnt/data/apps/paperless`. Stirling persists under `/mnt/data/apps/stirling`. Mumble, Neko Firefox and Screego have separate comms state directories.
- Load [edge](../homelab-edge/SKILL.md) when changing a route; use [storage](../homelab-storage/SKILL.md) for a mount or restore. The upload inbox feeds [music](../homelab-music/SKILL.md); an Immich guest path does not identify a physical disk.
- For a regression use [deploy rollback](../../../RUNBOOK.md#deploy-rollback); restore only when confirmed necessary.

## Verify

From the affected stack directory, use the [`make check`](../../../Makefile) example-env pattern: `(set -e; set -a; [ ! -f .env.example ] || . ./.env.example; set +a; docker compose config -q)`. After an authorized live change, verify the affected route/protocol and the feature itself (e.g. actual upload, document ingest or game join), not just an HTTP status or running container.
