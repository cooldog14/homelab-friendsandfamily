# Homelab Audit Fixes Plan

## Context

Fix the audit findings requested from the repository review across `stacks/`, `host/`, `vps/`, `bootstrap.sh`, `Makefile`, `AGENTS.md`, and `renovate.json`: restore `slskd` → `wrtag` auto-tagging authentication, redact Subsonic query credentials on `fiesta.malice.biz`, move unattended reboots out of the backup window and guard Docker startup on required mounts, make nightly database dumps fault-tolerant while covering all live SQLite databases and VPS config directories, move the 11 private-only admin ports off the VPS WireGuard IP (`10.44.0.2`), make `DOCKER-USER` container isolation survive bridge recreation and fresh installs, add a negative retired-vhost check to `public-check.sh`, delete dead `renovate.json` and `slskd.yml` `transfers.global` config, and align `AGENTS.md` and `stacks/edge/home/index.html` with the deployed stack state.

## Approach

All steps below are independent at the file level except Step 5 and Step 6 (which both touch `stacks/media/docker-compose.yml`) and Step 3 and Step 7 (which both touch `bootstrap.sh`). Apply them in order so `make check` passes after the full batch.

### 1. Restore `slskd` → `wrtag` auto-tag API key wiring (`stacks/media/docker-compose.yml`)

- In `stacks/media/docker-compose.yml` under `services.slskd.environment` (lines 294–303), add `SLSKD_WRTAG_API_KEY: ${WRTAG_WEB_API_KEY}` after `SLSKD_API_KEY: ${SLSKD_API_KEY}`:
  ```yaml
      SLSKD_API_KEY: ${SLSKD_API_KEY}
      SLSKD_WRTAG_API_KEY: ${WRTAG_WEB_API_KEY}
      SLSKD_USERNAME: ${SLSKD_USERNAME:?set SLSKD_USERNAME in media .env}
  ```
- Reuses `WRTAG_WEB_API_KEY` already defined in `stacks/media/.env.example:27` and `services.wrtag.environment` (`stacks/media/docker-compose.yml:204`), matching `WRTAG_API_KEY="${SLSKD_WRTAG_API_KEY:-}"` in `stacks/media/config/slskd/autotag.sh:4`.

### 2. Redact Subsonic credentials in `fiesta.malice.biz` access logs (`vps/sites/media.caddy`)

- In `vps/sites/media.caddy` inside the `fiesta.malice.biz` block (lines 28–34), replace the inlined unredacted `log { ... format json }` block:
  ```caddy
	log {
		output file /var/log/caddy/access.log {
			roll_size 50mb
			roll_keep 5
		}
		format json
	}
  ```
  with a single snippet import reusing `(log_redacted)` from `vps/Caddyfile:15-36` (same pattern as `screego.malice.biz` in `vps/sites/chill.caddy:24`):
  ```caddy
	import log_redacted
  ```

### 3. Move automatic reboot out of the backup window and guard Docker on shared mounts (`bootstrap.sh`)

- In `bootstrap.sh:39`, change `Unattended-Upgrade::Automatic-Reboot-Time` from `"04:30"` to `"02:30"`:
  ```sh
  printf 'Unattended-Upgrade::Automatic-Reboot "true";\nUnattended-Upgrade::Automatic-Reboot-Time "02:30";\n' > /etc/apt/apt.conf.d/51homelab
  ```
- In `bootstrap.sh` immediately after installing systemd units (after line 35), create `/etc/systemd/system/docker.service.d/homelab.conf` so `docker.service` refuses to start if `/mnt/data`, `/mnt/pool`, or `/mnt/fast` failed to mount:
  ```sh
  install -d -m 0755 /etc/systemd/system/docker.service.d
  printf '[Unit]\nRequiresMountsFor=/mnt/data /mnt/pool /mnt/fast\n' > /etc/systemd/system/docker.service.d/homelab.conf
  ```

### 4. Make nightly database dumps fault-tolerant, cover all live SQLite DBs, and pull full VPS config (`host/backup.sh`, `Makefile`)

- In `host/backup.sh:28-49` (VPS config pull):
  - Extend the `scp` pull so `/etc/caddy/sites` and `/etc/nftables.d` are pulled alongside `/etc/wireguard`, `/etc/caddy/Caddyfile`, and `/etc/nftables.conf`:
    ```sh
    if $VPS_SSH "sudo cat /etc/caddy/Caddyfile" > "$VPS_TMP/Caddyfile" 2>/dev/null \
    && $VPS_SSH "sudo cat /etc/nftables.conf" > "$VPS_TMP/nftables.conf" 2>/dev/null \
    && scp -i /root/.ssh/vps-backup -P 4522 -o BatchMode=yes -o ConnectTimeout=15 -r \
      "root@194.58.47.21:/etc/wireguard" \
      "root@194.58.47.21:/etc/caddy/sites" \
      "root@194.58.47.21:/etc/nftables.d" \
      "$VPS_TMP/" 2>/dev/null; then
      chmod 700 "$VPS_BAK" "$VPS_TMP"
      chmod 600 "$VPS_TMP/Caddyfile" "$VPS_TMP/nftables.conf" 2>/dev/null
      chmod 700 "$VPS_TMP/wireguard" "$VPS_TMP/sites" "$VPS_TMP/nftables.d" 2>/dev/null
      chmod 600 "$VPS_TMP/wireguard/"* "$VPS_TMP/sites/"* "$VPS_TMP/nftables.d/"* 2>/dev/null || true
      rm -rf "$VPS_BAK/wireguard" "$VPS_BAK/sites" "$VPS_BAK/nftables.d"
      mv "$VPS_TMP/Caddyfile" "$VPS_TMP/nftables.conf" "$VPS_BAK"/
      mv "$VPS_TMP/wireguard" "$VPS_BAK/wireguard"
      mv "$VPS_TMP/sites" "$VPS_BAK/sites"
      mv "$VPS_TMP/nftables.d" "$VPS_BAK/nftables.d"
      rmdir "$VPS_TMP"
      log "vps pull ok"
    ```
- In `host/backup.sh:51-62` (Postgres dumps):
  - Track failures in `PG_FAILED=` instead of aborting the script via `set -e` before `restic backup` runs. Validate that `$out.new` is non-empty and contains `"PostgreSQL database dump"`:
    ```sh
    PG_FAILED=
    pg_dump_container() {
      container=$1
      out=$2
      if ! docker exec "$container" sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > "$out.new" \
        || [ ! -s "$out.new" ] \
        || ! grep -q "PostgreSQL database dump" "$out.new"; then
        rm -f "$out.new"
        log "postgres dump FAILED (continuing): $container"
        PG_FAILED="${PG_FAILED}${PG_FAILED:+, }$container"
        return 0
      fi
      mv "$out.new" "$out"
      log "postgres dump ok: $out"
    }
    pg_dump_container photos-immich-db-1 "$DUMP_DIR/immich.sql"
    pg_dump_container docs-paperless-db-1 "$DUMP_DIR/paperless.sql"
    ```
- In `host/backup.sh:65-84` (SQLite `.backup` dumps):
  - Write to `$2.new`, verify `sqlite3 "$2.new" "PRAGMA quick_check;" | grep -qx ok`, then `mv "$2.new" "$2"` so a failed dump never overwrites the previous good dump.
  - Expand `sql_backup` calls from the existing 3 databases (`kavita.db`, `gotify.db`, `beszel.db`) to also cover all live SQLite databases across stacks:
    ```sh
    sql_backup /opt/stacks/apps/state/filebrowser-quantum/database.sqlite "$DUMP_DIR/filebrowser-quantum.sqlite"
    sql_backup /opt/stacks/apps/state/filebrowser-family/database.sqlite "$DUMP_DIR/filebrowser-family.sqlite"
    sql_backup /opt/stacks/apps/state/filebrowser-upload/database.sqlite "$DUMP_DIR/filebrowser-upload.sqlite"
    sql_backup /opt/stacks/docs/state/kavita/kavita.db "$DUMP_DIR/kavita.db"
    sql_backup /opt/stacks/comms/state/mumble/mumble-server.sqlite "$DUMP_DIR/mumble.sqlite"
    sql_backup /opt/stacks/media/state/navidrome/navidrome.db "$DUMP_DIR/navidrome.db"
    sql_backup /opt/stacks/media/state/prowlarr/prowlarr.db "$DUMP_DIR/prowlarr.db"
    sql_backup /opt/stacks/media/state/radarr/radarr.db "$DUMP_DIR/radarr.db"
    sql_backup /opt/stacks/media/state/sonarr/sonarr.db "$DUMP_DIR/sonarr.db"
    sql_backup /opt/stacks/media/state/bazarr/db/bazarr.db "$DUMP_DIR/bazarr.db"
    sql_backup /opt/stacks/media/state/jellyseerr/db/db.sqlite3 "$DUMP_DIR/jellyseerr.sqlite"
    sql_backup /opt/stacks/media/state/slskd/data/transfers.db "$DUMP_DIR/slskd-transfers.db"
    sql_backup /opt/stacks/media/state/slskd/data/events.db "$DUMP_DIR/slskd-events.db"
    sql_backup /opt/stacks/media/state/slskd/data/messaging.db "$DUMP_DIR/slskd-messaging.db"
    sql_backup /opt/stacks/media/state/slskd/data/search.db "$DUMP_DIR/slskd-search.db"
    sql_backup /opt/stacks/media/state/wrtag/wrtag.db "$DUMP_DIR/wrtag.db"
    sql_backup /opt/stacks/media/state/jellyfin-config/data/jellyfin.db "$DUMP_DIR/jellyfin.db"
    sql_backup /opt/stacks/media/state/jellyfin-config/data/library.db "$DUMP_DIR/jellyfin-library.db"
    sql_backup /opt/stacks/observability/state/gotify/gotify.db "$DUMP_DIR/gotify.db"
    sql_backup /opt/stacks/observability/state/beszel/data.db "$DUMP_DIR/beszel.db"
    ```
  - After both `backup_and_prune` runs finish (before writing `/var/lib/homelab-backup.last-ok`), if `[ -n "$PG_FAILED" ] || [ -n "$SQLITE_FAILED" ]`, send an alert and `exit 1` so `OnFailure=notify@` fires while keeping the completed restic snapshots.
- In `Makefile:33-34` (`restore-test`):
  - Before `echo "restore-test ok"`, append a local-repository restore check against `/mnt/backup/restic`:
    ```makefile
    restic -r /mnt/backup/restic restore latest --target "$$rt/local" --include /etc/homelab.env --include /mnt/fast/dumps/immich.sql; test -s "$$rt/local/etc/homelab.env"; test -s "$$rt/local/mnt/fast/dumps/immich.sql";
    ```

### 5. Move 11 private-only admin ports off `10.44.0.2` to `172.17.0.1` (`host.docker.internal`) (`stacks/*/docker-compose.yml`, `stacks/edge/Caddyfile`)

On Linux Docker, `edge` Caddy runs inside a container (`edge_default`, `172.18.0.0/16`) with `extra_hosts: ["host.docker.internal:host-gateway"]` (`stacks/edge/docker-compose.yml:13`), where `host-gateway` resolves to `172.17.0.1` (`docker0`), not host loopback `127.0.0.1` (which is unreachable from inside a container network namespace). Binding the 11 private-only ports to `172.17.0.1:<port>:<port>` removes them from `10.44.0.2` (`wg0`), keeps them reachable from `edge` Caddy via `host.docker.internal:<port>`, and blocks non-`edge` containers via `DOCKER-USER`.

- Update port bindings from `10.44.0.2` to `172.17.0.1` in:
  - `stacks/apps/docker-compose.yml:10` (`filebrowser`): `"172.17.0.1:8085:80"` (keep `filebrowser-upload` `:8087` and `filebrowser-family` `:8086` on `10.44.0.2` because they are public via VPS Caddy).
  - `stacks/docs/docker-compose.yml:9` (`stirling-pdf`): `"172.17.0.1:8091:8080"` (keep `paperless` `:8092` and `kavita` `:8094` on `10.44.0.2`).
  - `stacks/observability/docker-compose.yml:10` (`gotify`): `"172.17.0.1:8070:80"` and line 26 (`beszel`): `"172.17.0.1:8090:8090"`.
  - `stacks/media/docker-compose.yml`:
    - lines 43–45 (`gluetun`): `"172.17.0.1:8701:8701"`, `"172.17.0.1:9696:9696"`, `"172.17.0.1:5030:5030"`
    - line 114 (`radarr`): `"172.17.0.1:7878:7878"`
    - line 129 (`sonarr`): `"172.17.0.1:8989:8989"`
    - line 144 (`bazarr`): `"172.17.0.1:6767:6767"`
    - line 201 (`wrtag`): `"172.17.0.1:7373:7373"`
    - (Keep public backends `jellyfin` `:8096`, `jellyseerr` `:5055`, `navidrome` `:4533`, `octo-fiesta` `:5274`, `feishin` `:9180`, `suwayomi` `:4567` on `10.44.0.2`.)
- In `stacks/edge/Caddyfile:44-60`, point those 11 private routes to `host.docker.internal:<port>`:
  ```caddy
		reverse_proxy @files host.docker.internal:8085
		reverse_proxy @stirling host.docker.internal:8091
		reverse_proxy @gotify host.docker.internal:8070
		reverse_proxy @beszel host.docker.internal:8090
		reverse_proxy @cockpit https://host.docker.internal:9090 {
			transport http {
				tls_insecure_skip_verify
			}
		}
		reverse_proxy @immich 10.44.0.2:2283
		reverse_proxy @qbittorrent host.docker.internal:8701
		reverse_proxy @prowlarr host.docker.internal:9696
		reverse_proxy @radarr host.docker.internal:7878
		reverse_proxy @sonarr host.docker.internal:8989
		reverse_proxy @bazarr host.docker.internal:6767
		reverse_proxy @slskd host.docker.internal:5030
		reverse_proxy @wrtag host.docker.internal:7373
		reverse_proxy @suwayomi 10.44.0.2:4567
		# No websocket config needed: Jellyfin WS is same-origin /socket on 8096,
		# Caddy proxies Upgrade transparently.
		reverse_proxy @jellyfin 10.44.0.2:8096
  ```

### 6. Make `DOCKER-USER` isolation bridge-agnostic and remove duplicate Beszel UFW rules (`bootstrap.sh`)

- In `bootstrap.sh:101-132`, replace the `edge_br` lookup and nested `for br in $(ls /sys/class/net/ | grep '^br-')` loops (which skip on fresh hosts before `edge_default` exists and break when any bridge is recreated) with interface-wildcard (`br-+`) and pinned-subnet (`172.18.0.0/16` from `stacks/edge/docker-compose.yml:35`) rules:
  ```sh
  if command -v iptables >/dev/null 2>&1; then
    iptables -N DOCKER-USER 2>/dev/null || true
    while iptables -S DOCKER-USER 2>/dev/null | grep -q 'homelab-neko-block'; do
      rule=$(iptables -S DOCKER-USER 2>/dev/null | grep 'homelab-neko-block' | head -1 | sed 's/^-A/-D/')
      # shellcheck disable=SC2086
      iptables $rule 2>/dev/null || break
    done
    # Insert in reverse order so final rule order at top of DOCKER-USER is:
    # 1. RELATED,ESTABLISHED return (allows replies to LAN Jellyfin and edge Caddy)
    # 2. 172.18.0.0/16 return (pinned edge_default Caddy subnet)
    # 3. br-+ -> br-+ drop (blocks post-DNAT cross-bridge lateral movement)
    # 4. br-+ -> host/private IPs drop (blocks pre-DNAT host services, LAN, tailnet)
    iptables -I DOCKER-USER -i br-+ -o br-+ -m comment --comment homelab-neko-block -j DROP
    for dst in 10.44.0.2 172.17.0.1 192.168.1.0/24 100.64.0.0/10; do
      iptables -I DOCKER-USER -i br-+ -d "$dst" -m comment --comment homelab-neko-block -j DROP
    done
    iptables -I DOCKER-USER -s 172.18.0.0/16 -m comment --comment homelab-neko-block -j RETURN
    iptables -I DOCKER-USER -m conntrack --ctstate RELATED,ESTABLISHED -m comment --comment homelab-neko-block -j RETURN
    # Persist across reboot (iptables-restore service reads this on chill-01).
    mkdir -p /etc/iptables && iptables-save > /etc/iptables/rules.v4 2>/dev/null || true
  fi
  ```
- Delete the duplicate/conflicting Beszel UFW block at `bootstrap.sh:145-149` (`ufw delete allow 45876/tcp` and `ufw allow from 172.20.0.0/16 to 172.17.0.1 port 45876 proto tcp`), keeping the `/12` rule at `bootstrap.sh:92`.

### 7. Add retired-public-host negative check in `host/public-check.sh` and remove dead config (`renovate.json`, `stacks/media/config/slskd/slskd.yml`)

- In `host/public-check.sh` after `check_http` (around line 56), add a negative check helper `check_http_retired` ensuring retired public hostnames (`stirling.malice.biz`) do not answer `2xx` or `401` on the public edge:
  ```bash
  check_http_retired() {
    local host=$1 code url
    url="https://$host"
    code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 20 "$url" 2>/dev/null || true)
    case "$code" in
      2*|3*|401) echo "FAIL retired public host still active: $code $url" >&2; FAIL=1 ;;
      *) echo "ok retired $code $url" ;;
    esac
  }
  ```
  and call `check_http_retired stirling.malice.biz` after the `check_http` loop (line 73).
- Delete `renovate.json` entirely.
- In `stacks/media/config/slskd/slskd.yml`, delete lines 27–34 (the dead `transfers.global` block ignored by `slskd` 0.26).

### 8. Align `AGENTS.md` and `stacks/edge/home/index.html` with deployed auth and services

- In `AGENTS.md:72-77`, update the `media` bullet to state that `slskd` (`:5030`) and `wrtag` (`:7373`) run with authentication enabled (`SLSKD_USERNAME`/`SLSKD_PASSWORD` and `WRTAG_WEB_AUTH: "basic-auth-from-api-key"`) and are bound to `172.17.0.1` behind private Caddy (`slskd.h` / `wrtag.h`), and add the `games` stack bullet (`- games: Minecraft Paper 26.2 (:25565/tcp, public mc.malice.biz via VPS DNAT).`).
- In `stacks/edge/home/index.html`:
  - Under `<h2>Admin</h2>`, add `<a href="https://cockpit.h.malice.biz">Cockpit</a>` and move `<a href="https://stirling.h.malice.biz">Stirling PDF</a>` out of `<h2>Public</h2>` into `<h2>Admin</h2>`.
  - Under `<h2>Media</h2>`, add `<a href="https://jellyfin.h.malice.biz">Jellyfin (private)</a>`, `<a href="https://suwayomi.h.malice.biz">Suwayomi (private)</a>`, and `<a href="https://immich.h.malice.biz">Immich (private)</a>`.
  - Under `<h2>Public</h2>`, add `<a href="https://mg.malice.biz">Manga (Suwayomi)</a>`.

## Critical files & anchors

- `bootstrap.sh:35-39,89-149` — systemd `docker.service.d` mount guard, `02:30` reboot time, `DOCKER-USER` wildcard isolation rules, and removal of duplicate `:45876` UFW lines.
- `host/backup.sh:28-121` — VPS `/etc/caddy/sites` + `/etc/nftables.d` pull, non-aborting `pg_dump_container` with `PG_FAILED`, expanded `sql_backup` list, and post-backup failure exit.
- `stacks/media/docker-compose.yml:42-46,113-145,200-202,294-303` — `172.17.0.1` private port binds and `SLSKD_WRTAG_API_KEY` environment variable on `slskd`.
- `stacks/edge/Caddyfile:43-65` — `host.docker.internal:<port>` upstreams for the 11 private-only admin services.
- `vps/sites/media.caddy:27-37` — replace unredacted inline `log` block on `fiesta.malice.biz` with `import log_redacted`.

## Verification

Run from workspace root `/home/francis/Documents/git/homelab-friendsandfamily`:

1. **Full repo lint & config validation (`make check`):**
   ```sh
   make check
   ```
   Must exit `0` (validates all 8 `docker-compose.yml` files with `.env.example`, validates `stacks/edge/Caddyfile` with `caddy adapt`, validates `vps/Caddyfile` + `vps/sites/*.caddy` with `caddy validate`, runs `host/public-check.sh --config-lint`, checks for undocumented wide binds and `network_mode: host`, and runs `shellcheck` on `bootstrap.sh`, `host/backup.sh`, `host/backup-watchdog.sh`, `host/public-check.sh`, `vps/bootstrap.sh`, `stacks/media/config/slskd/autotag.sh`).
2. **Verify `SLSKD_WRTAG_API_KEY` propagation in resolved compose config:**
   ```sh
   (cd stacks/media && set -a && . ./.env.example && set +a && docker compose config) | grep -F "SLSKD_WRTAG_API_KEY: change-me"
   ```
   Must print `SLSKD_WRTAG_API_KEY: change-me`.
3. **Verify zero private-only admin ports remain bound to `10.44.0.2`:**
   ```sh
   grep -RInE '10\.44\.0\.2:(8085|8091|8070|8090|8701|9696|5030|7878|8989|6767|7373)' stacks/
   ```
   Must return no matches (exit `1`).
4. **Verify `fiesta.malice.biz` redaction import:**
   ```sh
   grep -n "format json" vps/sites/*.caddy
   ```
   Must return no matches (exit `1`), confirming all site blocks use `log_redacted`.
