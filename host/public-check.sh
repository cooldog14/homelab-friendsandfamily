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
  [[ -f $PRIVATE_CADDYFILE ]] || { echo "FAIL private Caddyfile missing: $PRIVATE_CADDYFILE" >&2; exit 1; }
  [[ -d $PUBLIC_CADDY_SITES_DIR ]] || { echo "FAIL public Caddy sites dir missing: $PUBLIC_CADDY_SITES_DIR" >&2; exit 1; }
  hosts=$(list_public_hosts)
  [[ -n $hosts ]] || { echo "FAIL no public hosts found in $PUBLIC_CADDY_SITES_DIR" >&2; exit 1; }
  dupes=$(comm -12 <(printf '%s\n' "$hosts") <(list_private_hosts))
  if [[ -n $dupes ]]; then
    echo "FAIL public host duplicated in private Caddy:" >&2
    echo "$dupes" >&2
    exit 1
  fi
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
    *) echo "FAIL $code $url" >&2; FAIL=1 ;;
  esac
}

check_tcp() {
  local host=$1 port=$2
  if timeout 5 bash -c ":</dev/tcp/$host/$port" 2>/dev/null; then
    echo "ok tcp $host:$port"
  else
    echo "FAIL tcp $host:$port" >&2
    FAIL=1
  fi
}

while IFS= read -r url; do
  check_http "$url"
done <<< "$urls"
IFS=/ read -r _ _ first_host _ <<< "$urls"

# UDP forwards exist too, but there is no cheap connect-only UDP smoke.
for port in 64738 52000 3478 25565; do
  check_tcp "$first_host" "$port"
done
exit "$FAIL"
