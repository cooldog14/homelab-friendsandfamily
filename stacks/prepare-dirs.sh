#!/bin/sh
# Never let Docker create missing bind sources on an unmounted guest disk.
set -eu
for mount in /mnt/data /mnt/fast /mnt/pool; do mountpoint -q "$mount"; done
[ /mnt/data -ef /mnt/pool/takeover-primary/r1/mnt/data ] || exit 1
cd /opt/stacks
for path in apps/state/filebrowser-quantum \
  media/state media/state/gluetun media/state/jellyfin-config \
  media/state/qbittorrent media/state/prowlarr media/state/radarr media/state/sonarr \
  media/state/bazarr media/state/jellyseerr media/state/suggestarr \
  media/state/slskd media/state/audiomuse media/state/audiomuse/postgres \
  media/state/audiomuse/plugins-flask media/state/audiomuse/plugins-worker \
  /mnt/fast/jellyfin-cache /mnt/fast/stt-cache /mnt/fast/scratch /mnt/fast/imports \
  /mnt/fast/audiomuse-cache /mnt/fast/audiomuse-cache/temp-flask \
  /mnt/fast/audiomuse-cache/temp-worker \
  /mnt/data/photos \
  /mnt/data/apps/stirling /mnt/data/apps/stirling/tessdata \
  /mnt/data/apps/stirling/config /mnt/data/apps/stirling/logs /mnt/data/apps/stirling/customFiles \
  /mnt/data/apps/stirling/pipeline /mnt/data/apps/suwayomi /mnt/data/media/music/inbox \
  /mnt/data/media/music/inbox/user \
  /mnt/data/media/music/inbox/slskd/complete /mnt/data/media/music/inbox/slskd/incomplete; do
  [ -d "$path" ] || install -d -o 1000 -g 1000 "$path"
done
install -d -m 0700 -o root -g root /mnt/data/apps/vaultwarden
install -d -m 0775 -o root -g 33 /mnt/data/apps/freshrss
install -d -m 0755 -o 1000 -g 1000 /mnt/data/apps/syncthing \
  /mnt/data/apps/syncthing/sync
install -d -m 0700 -o 1000 -g 1000 /mnt/data/apps/notes
install -d -m 0700 -o 1000 -g 1000 /mnt/data/apps/syncthing/config
install -d -m 0700 /mnt/fast/dumps
