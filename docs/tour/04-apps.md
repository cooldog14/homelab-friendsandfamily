# 4. Apps and stacks

Compose files live in `stacks/` and deploy to `/opt/stacks` on `chill-01`.
State and `.env` files stay on the host and are never shipped from git.

- `apps`: Filebrowser at private `files.1x8.me`; `/mnt/data` is mounted as
  `/srv`, with pool downloads and movies/TV mounted under it.
- `photos`: Immich at `photos.malice.biz` and private `immich.1x8.me`; uploads
  bind `/mnt/data/photos` at `/data`.
- `docs`: Stirling PDF at private `stirling.1x8.me`.
- `media`: Jellyfin and the movie/TV pipeline (Jellyseerr, Radarr, Sonarr,
  Bazarr, Prowlarr, FlareSolverr, qBittorrent, AIOStreams), the music tools
  (slskd, Codetta, AudioMuse at private `audiomuse.1x8.me`, Jellyfin libraries)
  and Suwayomi at `mg.malice.biz` and
  private `suwayomi.1x8.me`. P2P apps share gluetun's network and egress via the
  VPS.
- `personal`: Vaultwarden at `v.1x8.me`, FreshRSS at `r.1x8.me`, Syncthing at
  `s.1x8.me`. Data is under `/mnt/data/apps/`.
- `edge`: private Caddy serving `*.1x8.me` on `chill-01`'s Tailscale address
  only.
- `observability`: Home with its `/ops` page, Prometheus, Alertmanager,
  Gotify, node-exporter, cAdvisor, blackbox exporter and the public status API.

JellyFiesta runs outside Compose as a separate private project on the media
network. The external Musicbot project is also outside this repository.

Go deeper: [apps guide](../../.omp/skills/homelab-apps/SKILL.md),
[Jellyfin guide](../../.omp/skills/homelab-jellyfin/SKILL.md),
[music guide](../../.omp/skills/homelab-music/SKILL.md),
[stacks/README.md](../../stacks/README.md).
Next: [Network and edge](05-network.md).
