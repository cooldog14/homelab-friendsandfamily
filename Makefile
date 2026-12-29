# Tailscale is the admin path (never the WG tunnel, which is VPS-only).
HOST ?= chill-01
# Bare `chill-01` needs an ssh alias (HostName 100.92.173.71, User deploy).
# VPS via the vps-ingress SSH alias (port 4522 + key in ~/.ssh/config); 22 is closed.
VPS_SSH ?= ssh vps-ingress
MALICE_SSH ?= ssh malice
STACKS = apps docs edge media observability personal photos
# bootstrap.sh installs shellcheck on the host; a dev box without it falls back
# to the container so `make check` works everywhere.
SHELLCHECK ?= $(shell command -v shellcheck 2>/dev/null || printf "docker run --rm -v %s:/mnt -w /mnt koalaman/shellcheck:stable" "$(CURDIR)")

.DEFAULT_GOAL := plan
export HOST VPS_SSH MALICE_SSH UNIT SCOPE

# Pin writes to the reviewed SHA; bare make is always read-only.
export APPROVE
plan:
	python3 deploy/run.py plan

deploy:
	python3 deploy/run.py apply apps

verify:
	python3 deploy/run.py verify apps

host:
	python3 deploy/run.py apply host

vps:
	python3 deploy/run.py apply vps
malice:
	python3 deploy/run.py apply malice

rollback:
	python3 deploy/run.py rollback

# Smoke test only. A complete recovery also requires an isolated application restore.
restore-test:
	ssh $(HOST) 'sudo sh -s' < host/restore-test.sh

restore-immich:
	ssh $(HOST) 'sudo bash -s' < host/restore-immich.sh

check:
	set -e; for s in $(STACKS); do \
	  (cd stacks/$$s; set -a; [ ! -f .env.example ] || . ./.env.example; set +a; \
	   docker compose config --format json | python3 -c 'import json,sys; cfg=json.load(sys.stdin); bad=[f"{name}: {port}" for name,svc in (cfg.get("services") or {}).items() for port in (svc.get("ports") or []) if port.get("host_ip") in (None,"","0.0.0.0","::")]; sys.exit("Undocumented wide port bind(s): " + ", ".join(bad)) if bad else None'); \
	done
	# Edge uses adapt, not validate: the cloudflare DNS plugin rejects any
	# non-real API token during provisioning, and the real token never leaves hosts.
	docker run --rm -v "$(CURDIR)/stacks/edge/Caddyfile:/etc/caddy/Caddyfile:ro" ghcr.io/caddybuilds/caddy-cloudflare:2.11.9-alpine caddy adapt --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null
	docker run --rm -v "$(CURDIR)/vps/Caddyfile:/etc/caddy/Caddyfile:ro" -v "$(CURDIR)/vps/sites:/etc/caddy/sites:ro" caddy:2 caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
	PUBLIC_CADDY_SITES_DIR=vps/sites PRIVATE_CADDYFILE=stacks/edge/Caddyfile host/public-check.sh --config-lint
	host_net=$$(grep -RInE '^[[:space:]]*network_mode:[[:space:]]*host' stacks/*/docker-compose.yml | grep -Ev 'stacks/(observability|personal)/docker-compose.yml' || true); test -z "$$host_net" || { echo "Undocumented host network service(s):" >&2; echo "$$host_net" >&2; exit 1; }
	$(SHELLCHECK) bootstrap.sh stacks/prepare-dirs.sh host/backup.sh host/restore-test.sh host/restore-immich.sh host/backup-watchdog.sh host/public-check.sh host/homelab-firewall-neko host/homelab-metrics host/homelab-restic-check host/homelab-alert-check host/homelab-pipeline-check host/homelab-lego-renew host/malice-smartd-config host/smartd-notify vps/bootstrap.sh vps/homelab-traffic-report
	python3 -c 'import ast,sys; [ast.parse(open(f, encoding="utf-8").read(), f) for f in sys.argv[1:]]' host/homelab-backup-stats host/homelab-restic-retention host/homelab-audit host/homelab-download-payloads host/homelab-dashboard-containers host/homelab-music-dedupe host/homelab-music-organize stacks/observability/dashboard/*.py
	python3 host/check-alert-rules.py
	docker run --rm -v "$(CURDIR)/stacks/observability/prometheus/rules:/rules:ro" --entrypoint /bin/promtool prom/prometheus:v3.16.0 test rules /rules/detection.test.yml
	cd stacks/observability/dashboard && python3 -m unittest discover -s tests
	python3 -m unittest discover -s host/tests
	python3 host/homelab-gelato-import --self-check
	python3 host/homelab-music-dedupe --self-check
	python3 host/homelab-music-organize --self-check
	sh host/backup.sh --self-check

	python3 -m unittest discover -s deploy/tests
	node --test cloudflare/heartbeat.test.mjs
	$(SHELLCHECK) deploy/host.sh deploy/malice.sh deploy/vps.sh

.PHONY: plan deploy verify host vps malice rollback restore-test restore-immich check
