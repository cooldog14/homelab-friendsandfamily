---
name: homelab-apps
description: Use when working on Filebrowser, Immich uploads, Stirling PDF, Suwayomi, Vaultwarden, FreshRSS or Syncthing.
---

## Scope and inventory

| Stack | Compose services and declared access |
|---|---|
| [apps](../../../stacks/apps/docker-compose.yml) | `filebrowser`: private `files.1x8.me`, `/mnt/data` as `/srv`, with `/mnt/pool/downloads`, `/mnt/pool/media/movies` and `/mnt/pool/media/tv` mounted under `/srv/downloads` and `/srv/media/`. See [Filebrowser config](../../../stacks/apps/config/filebrowser/config.yaml). `jeffy`: private `jeffy.1x8.me` (`/health` probe); CPU-only Jeffy text classifier (`jeffy-classify` 0.1.0a22, `POST /v1/predict`, playground at `/`), no GPU/VRAM. Venv and Hugging Face encoders (bge-large-en + multilingual MiniLM) persist in `/mnt/fast/jeffy-cache`; state in `apps/state/jeffy`. Tailnet-only, no API key. |
| [photos](../../../stacks/photos/docker-compose.yml) | `immich-server`: `photos.malice.biz` and private `immich.1x8.me`; bind `/mnt/data/photos:/data` with `UPLOAD_LOCATION=/data`. `immich-db`, `immich-redis`: internal. |
| [docs](../../../stacks/docs/docker-compose.yml) | `stirling-pdf`: private `stirling.1x8.me`; persists under `/mnt/data/apps/stirling`. |
| [media](../../../stacks/media/docker-compose.yml) | `suwayomi`: `mg.malice.biz` and private `suwayomi.1x8.me`; Tachidesk state in `/mnt/data/apps/suwayomi`. |
| [personal](../../../stacks/personal/docker-compose.yml) | `vaultwarden`: private `v.1x8.me`; `freshrss`: private `r.1x8.me`; `syncthing`: host network, GUI `172.17.0.1:8384` behind private `s.1x8.me`, sync 22000, user 1000. Data under `/mnt/data/apps/{vaultwarden,freshrss,syncthing}`; SQLite dumps and path in chill `host/backup.sh`. |

## Before changing

- Check the server's actual `/data` mount is a bind, not an anonymous volume. Stop uploads on mismatch. Preserve both trees until a restored original matches the DB and file hash; `/api/server/ping` alone proves neither.
- Suwayomi requires `/opt/stacks/media/suwayomi-auth-password` to be a nonempty regular file readable by UID 1000 (mode 0600), never a Docker-created directory. Verify anonymous `/api/v1/settings/about` returns 401 after recreation. Never print the password.

- Preserve `/opt/stacks/<stack>/state` and host-managed `.env` files; Filebrowser state is `apps/state/filebrowser-quantum`. Immich PostgreSQL is under photos `state/immich/db`. Stirling persists under `/mnt/data/apps/stirling`. Jeffy builds its Python venv and downloads the CPU encoders (bge-large-en-v1.5 + paraphrase-multilingual-MiniLM-L12-v2) into `/mnt/fast/jeffy-cache` on first start, loading them at startup (~2-3 GiB RAM, no GPU). Training endpoints are disabled by default.
- Load [edge](../homelab-edge/SKILL.md) when changing a route; use [storage](../homelab-storage/SKILL.md) for a mount or restore. The upload inbox feeds [music](../homelab-music/SKILL.md); an Immich guest path does not identify a physical disk.
- For a regression use [deploy rollback](../../../RUNBOOK.md#deploy-rollback); restore only when confirmed necessary.

## Verify

From the affected stack directory, use the [`make check`](../../../Makefile) example-env pattern: `(set -e; set -a; [ ! -f .env.example ] || . ./.env.example; set +a; docker compose config -q)`. After an authorized live change, verify the affected route/protocol and the feature itself (e.g. actual upload, PDF edit or Syncthing sync), not just an HTTP status or running container.

For Jeffy check `https://jeffy.1x8.me/health` reports `status: ready`, `/v1/capabilities` lists the classifiers, and `POST /v1/predict` returns the expected label for a sample task (e.g. `sms_spam`).
