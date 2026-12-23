# Tailscale is the admin path (never the WG tunnel, which is VPS-only).
HOST ?= chill-01
# Bare `chill-01` needs an ssh alias (HostName 100.92.173.71, User deploy).
# VPS via the vps-ingress SSH alias (port 4522 + key in ~/.ssh/config); 22 is closed.
VPS_SSH ?= ssh vps-ingress
STACKS = apps comms docs edge games media observability photos
# bootstrap.sh installs shellcheck on the host; a dev box without it falls back
# to the container so `make check` works everywhere.
SHELLCHECK ?= $(shell command -v shellcheck 2>/dev/null || printf "docker run --rm -v %s:/mnt -w /mnt koalaman/shellcheck:stable" "$(CURDIR)")

ifneq ($(filter deploy host vps,$(or $(MAKECMDGOALS),deploy)),)
$(error Deployment frozen: reconcile the deployed configuration and recovery policy first)
endif

# git is the source of truth.
# Ship the local working tree (commit + push first). No git pull on the host,
# so no deploy-key scoping issue when splitting repos.
deploy:
	rsync -a --delete --exclude .env --exclude state/ --exclude __pycache__/ --exclude docs/config/stirling/ --exclude media/suwayomi-auth-password stacks/ $(HOST):/tmp/chill-stacks/
	ssh $(HOST) 'set -e; \
		for m in /mnt/data /mnt/fast /mnt/pool; do mountpoint -q "$$m"; done; \
		test /mnt/data -ef /mnt/pool/takeover-primary/r1/mnt/data; \
		test -f /opt/music-bot/compose.yaml; \
		sudo rsync -a --exclude .env --exclude state/ --exclude docs/config/stirling/ --exclude media/suwayomi-auth-password /tmp/chill-stacks/ /opt/stacks/; \
		for s in $(STACKS); do (cd /opt/stacks/$$s && sudo docker compose -p $$s config -q); done; \
		cd /opt/stacks/observability; sudo docker compose build dashboard; \
		sudo sh /opt/stacks/prepare-dirs.sh; \
		for s in $(STACKS); do (cd /opt/stacks/$$s && sudo docker compose -p $$s up -d --pull missing --wait); done'

host:
	rsync -a bootstrap.sh $(HOST):/tmp/chill/
	rsync -a --delete host/ $(HOST):/tmp/chill/host/
	rsync -a --delete vps/sites/ $(HOST):/tmp/chill/public-sites/
	ssh $(HOST) 'cd /tmp/chill && sudo sh bootstrap.sh'

vps:
	# Git owns all public Caddy sites now; bootstrap.sh validates + reloads Caddy.
	# NOTE: no rsync on the VPS — ship via tar over ssh.
	tar -c -C vps . | $(VPS_SSH) 'rm -rf /tmp/chill-vps && mkdir -p /tmp/chill-vps && tar -x -C /tmp/chill-vps'
	$(VPS_SSH) 'cd /tmp/chill-vps && sh bootstrap.sh'

# Smoke test only. A complete recovery also requires an isolated application restore.
restore-test:
	ssh $(HOST) 'sudo sh -s' < host/restore-test.sh

check:
	set -e; for s in $(STACKS); do (cd stacks/$$s; set -a; [ ! -f .env.example ] || . ./.env.example; set +a; docker compose config >/dev/null); done
	# Edge uses adapt, not validate: the cloudflare DNS plugin rejects any
	# non-real API token during provisioning, and the real token never leaves hosts.
	docker run --rm -v "$(CURDIR)/stacks/edge/Caddyfile:/etc/caddy/Caddyfile:ro" ghcr.io/caddybuilds/caddy-cloudflare:2.11.9-alpine caddy adapt --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null
	docker run --rm -v "$(CURDIR)/vps/Caddyfile:/etc/caddy/Caddyfile:ro" -v "$(CURDIR)/vps/sites:/etc/caddy/sites:ro" caddy:2 caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
	PUBLIC_CADDY_SITES_DIR=vps/sites PRIVATE_CADDYFILE=stacks/edge/Caddyfile host/public-check.sh --config-lint
	wide_binds=$$(grep -RInE '^[[:space:]]*-[[:space:]]*"?(:|0\.0\.0\.0:)' stacks/*/docker-compose.yml || true); test -z "$$wide_binds" || { echo "Undocumented wide port bind(s):" >&2; echo "$$wide_binds" >&2; exit 1; }
	host_net=$$(grep -RInE '^[[:space:]]*network_mode:[[:space:]]*host' stacks/*/docker-compose.yml | grep -Ev 'stacks/(comms|observability)/docker-compose.yml' || true); test -z "$$host_net" || { echo "Undocumented host network service(s):" >&2; echo "$$host_net" >&2; exit 1; }
	$(SHELLCHECK) bootstrap.sh stacks/prepare-dirs.sh host/backup.sh host/restore-test.sh host/backup-watchdog.sh host/public-check.sh host/homelab-firewall-neko host/homelab-metrics host/homelab-restic-check host/homelab-alert-check host/homelab-pipeline-check host/malice-smartd-config vps/bootstrap.sh vps/homelab-traffic-report
	python3 -c 'import ast,sys; [ast.parse(open(f, encoding="utf-8").read(), f) for f in sys.argv[1:]]' host/homelab-backup-stats host/homelab-restic-retention host/homelab-audit host/homelab-download-payloads host/homelab-dashboard-containers host/homelab-music-dedupe stacks/observability/dashboard/*.py
	cd stacks/observability/dashboard && python3 -m unittest discover -s tests
	python3 host/homelab-gelato-import --self-check
	python3 host/homelab-music-dedupe --self-check

.PHONY: deploy host vps restore-test check
