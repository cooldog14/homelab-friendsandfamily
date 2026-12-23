#!/bin/sh
# Never let Docker create missing bind sources on an unmounted guest disk.
set -eu
for mount in /mnt/data /mnt/fast /mnt/pool; do mountpoint -q "$mount"; done
[ /mnt/data -ef /mnt/pool/takeover-primary/r1/mnt/data ] || exit 1
cd /opt/stacks
for path in apps/state/filebrowser-quantum apps/state/filebrowser-upload apps/state/filebrowser-family \
  comms/state/screego media/state media/state/gluetun media/state/jellyfin-config \
  media/state/qbittorrent media/state/prowlarr media/state/radarr media/state/sonarr \
  media/state/bazarr media/state/jellyseerr media/state/navidrome media/state/octo-fiesta \
  media/state/slskd /mnt/fast/jellyfin-cache /mnt/fast/scratch /mnt/fast/imports \
  /mnt/data/family /mnt/data/photos /mnt/data/apps/minecraft /mnt/data/apps/paperless \
  /mnt/data/apps/paperless/data /mnt/data/apps/paperless/media /mnt/data/apps/paperless/export \
  /mnt/data/apps/paperless/consume /mnt/data/apps/stirling /mnt/data/apps/stirling/tessdata \
  /mnt/data/apps/stirling/config /mnt/data/apps/stirling/logs /mnt/data/apps/stirling/customFiles \
  /mnt/data/apps/stirling/pipeline /mnt/data/apps/suwayomi /mnt/data/media/music/inbox \
  /mnt/data/media/music/inbox/user /mnt/data/media/music/inbox/octo-fiesta \
  /mnt/data/media/music/inbox/slskd/complete /mnt/data/media/music/inbox/slskd/incomplete; do
  [ -d "$path" ] || install -d -o 1000 -g 1000 "$path"
done
install -d -m 0700 /mnt/fast/dumps
