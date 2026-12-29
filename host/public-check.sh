#!/usr/bin/env bash
# Black-box public check: a green container is not proof the URL serves.
# Curl each public vhost over the internet (hairpin); any non-2xx/3xx fails
# the unit (=> notify@). No Uptime Kuma container by design.
set -euo pipefail

PUBLIC_CADDY_SITES_DIR=${PUBLIC_CADDY_SITES_DIR:-vps/sites}
PUBLIC_TARGETS=${PUBLIC_TARGETS:-/opt/stacks/observability/prometheus/public.json}
FAIL=0

list_public_hosts() {
  find "$PUBLIC_CADDY_SITES_DIR" -type f -name '*.caddy' -exec awk '
    /^[[:space:]]*#/ { next }
    /^[[:space:]]*[[:alnum:]-]+(\.[[:alnum:]-]+)+[[:space:]]*\{/ { print $1 }
  ' {} + | sort -u
}

list_private_hosts() {
  awk '
    /^[[:space:]]*@[^[:space:]]+[[:space:]]+host[[:space:]]+/ {
      for (i = 3; i <= NF; i++) print $i
    }
  ' "$PRIVATE_CADDYFILE" | sort -u
}

if [[ ${1:-} == "--config-lint" ]]; then
  PRIVATE_CADDYFILE=${PRIVATE_CADDYFILE:-/opt/stacks/edge/Caddyfile}
  PROMETHEUS_CONFIG=${PROMETHEUS_CONFIG:-stacks/observability/prometheus/prometheus.yml}
  [[ -f $PRIVATE_CADDYFILE ]] || { echo "FAIL private Caddyfile missing: $PRIVATE_CADDYFILE" >&2; exit 1; }
  [[ -d $PUBLIC_CADDY_SITES_DIR ]] || { echo "FAIL public Caddy sites dir missing: $PUBLIC_CADDY_SITES_DIR" >&2; exit 1; }
  [[ -f $PROMETHEUS_CONFIG ]] || { echo "FAIL Prometheus config missing: $PROMETHEUS_CONFIG" >&2; exit 1; }
  hosts=$(list_public_hosts)
  [[ -n $hosts ]] || { echo "FAIL no public hosts found in $PUBLIC_CADDY_SITES_DIR" >&2; exit 1; }
  dupes=$(comm -12 <(printf '%s\n' "$hosts") <(list_private_hosts))
  if [[ -n $dupes ]]; then
    echo "FAIL public host duplicated in private Caddy:" >&2
    echo "$dupes" >&2
    exit 1
  fi
  list_private_hosts | python3 -c '
import sys, yaml
hosts = set(sys.stdin.read().split())
with open(sys.argv[1], encoding="utf-8") as stream:
    config = yaml.safe_load(stream)
job = next((row for row in config.get("scrape_configs", []) if row.get("job_name") == "blackbox-private"), None)
targets = set()
for group in (job or {}).get("static_configs", []):
    for target in group.get("targets", []):
        targets.add(target.split("://", 1)[-1].split("/", 1)[0])
missing = sorted(hosts - targets)
extra = sorted(targets - hosts)
if missing or extra:
    sys.exit("FAIL blackbox-private probes out of sync: missing=%s extra=%s" % (missing, extra))
print("private probe coverage ok (%d hosts)" % len(hosts))
' "$PROMETHEUS_CONFIG"
  echo "public-check config-lint ok"
  exit 0
fi

if [[ ${1:-} == "--targets" ]]; then
  list_public_hosts | python3 -c '
import json, sys
hosts = sys.stdin.read().split()
if "health.malice.biz" not in hosts or len(hosts) < 2:
    sys.exit("Missing health or application routes")
print(json.dumps([{"targets": ["https://" + h + ("/live" if h == "health.malice.biz" else "") for h in hosts]}]))
'
  exit 0
fi

urls=$(python3 -c 'import json, sys; print("\n".join(json.load(sys.stdin)[0]["targets"]))' < "$PUBLIC_TARGETS")
[[ -n $urls ]] || { echo "FAIL empty public inventory" >&2; exit 1; }

check_http() {
  local url=$1 code
  code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 20 "$url" 2>/dev/null || true)
  case "$code" in
    2*|3*|401) echo "ok $code $url" ;;
    *) echo "FAIL $code $url" >&2; return 1 ;;
  esac
}

results=$(mktemp -d)
trap 'rm -rf "$results"' EXIT
pids=()
i=0
while IFS= read -r url; do
  check_http "$url" > "$results/$i.out" 2> "$results/$i.err" &
  pids+=("$!")
  i=$((i + 1))
done <<< "$urls"
for idx in "${!pids[@]}"; do
  if ! wait "${pids[$idx]}"; then FAIL=1; fi
  cat "$results/$idx.out"
  cat "$results/$idx.err" >&2
done
exit "$FAIL"
