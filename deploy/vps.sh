#!/bin/sh
set -eu
ROOT=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
ETC=${VPS_ETC:-/etc}
STATE=${VPS_STATE:-/var/lib/homelab-deploy/vps}
LOCK=${VPS_LOCK:-/run/lock/homelab-deploy-vps.lock}
MODE=${1:-}
[ "$#" -ge 1 ] && [ "$#" -le 2 ] || { echo "usage: $0 plan|apply|rollback [unit]" >&2; exit 2; }
case "$MODE" in plan|apply|rollback) ;; *) echo "usage: $0 plan|apply|rollback [unit]" >&2; exit 2;; esac
[ "$#" -eq 1 ] || { echo 'unit selection is not supported' >&2; exit 2; }

copy_sources() {
    src=$1 dest=$2
    mkdir -p "$dest/sites"
    cp "$src/Caddyfile" "$dest/Caddyfile"
    for f in "$src"/sites/*.caddy; do [ -f "$f" ] && cp "$f" "$dest/sites/"; done
    cp "$src/nftables.conf" "$dest/nftables.conf"
    cp "$src/nftables-firewall.conf" "$dest/nftables-firewall.conf"
}
validate_caddy() {
    candidate_dir=$1
    mkdir -p "$candidate_dir/log"
    sed -e "s#/etc/caddy/sites#$candidate_dir/sites#g" -e "s#/var/log/caddy#$candidate_dir/log#g" "$candidate_dir/Caddyfile" > "$candidate_dir/Caddyfile.candidate"
    caddy validate --config "$candidate_dir/Caddyfile.candidate" --adapter caddyfile >/dev/null 2>&1 ||
        { echo 'Caddy candidate failed validation' >&2; return 1; }
}

# Comments in the host copies can differ. They never justify a live table replacement.
same_rules() {
    [ -f "$2" ] || return 1
    sed '/^[[:space:]]*#/d; /^[[:space:]]*$/d' "$1" > "$stage/candidate.rules"
    sed '/^[[:space:]]*#/d; /^[[:space:]]*$/d' "$2" > "$stage/active.rules"
    cmp -s "$stage/candidate.rules" "$stage/active.rules"
}

# Compare all managed files and refuse site removals rather than deleting live sites.
compare_live() {
    src=$1
    caddy_changed=0 nat_changed=0 firewall_changed=0
    for f in "$src"/sites/*.caddy; do
        [ -f "$f" ] || continue
        name=${f##*/}
        if ! cmp -s "$f" "$ETC/caddy/sites/$name"; then
            printf 'changed: sites/%s\n' "$name"
            caddy_changed=1
        fi
    done
    for f in "$ETC"/caddy/sites/*.caddy; do
        [ -f "$f" ] || continue
        if [ ! -f "$src/sites/${f##*/}" ]; then
            [ "${2:-}" = allow-removal ] || { echo "refusing to remove live site ${f##*/}" >&2; return 1; }
            caddy_changed=1
        fi
    done
    if ! cmp -s "$src/Caddyfile" "$ETC/caddy/Caddyfile"; then echo 'changed: Caddyfile'; caddy_changed=1; fi
    if ! same_rules "$src/nftables.conf" "$ETC/nftables.d/homelab_nat.conf"; then echo 'changed: nftables.conf'; nat_changed=1; fi
    if ! same_rules "$src/nftables-firewall.conf" "$ETC/nftables.d/homelab_firewall.conf"; then echo 'changed: nftables-firewall.conf'; firewall_changed=1; fi
}

snapshot_live() {
    mkdir -p "$STATE"
    chmod 700 "$STATE"
    gen="$STATE/snapshot.$(date +%s).$$"
    mkdir -m 700 "$gen" "$gen/sites"
    cp "$ETC/caddy/Caddyfile" "$gen/Caddyfile"
    for f in "$ETC"/caddy/sites/*.caddy; do [ -f "$f" ] && cp "$f" "$gen/sites/"; done
    cp "$ETC/nftables.d/homelab_nat.conf" "$gen/nftables.conf"
    cp "$ETC/nftables.d/homelab_firewall.conf" "$gen/nftables-firewall.conf"
    chmod 600 "$gen/Caddyfile" "$gen/sites/"*.caddy "$gen/nftables.conf" "$gen/nftables-firewall.conf"
    old=$(readlink "$STATE/previous" 2>/dev/null || true)
    ln -s "${gen##*/}" "$STATE/previous.new"
    mv -Tf "$STATE/previous.new" "$STATE/previous"
    case "$old" in snapshot.*) rm -rf -- "${STATE:?}/${old##*/}" ;; esac
}

deploy() {
    src=$1 caddy_changed=$2 nat_changed=$3 firewall_changed=$4 save=$5 remove_sites=$6
    [ "$caddy_changed$nat_changed$firewall_changed" != 000 ] || { echo 'VPS configuration already matches.'; return 0; }
    [ "$save" -eq 0 ] || snapshot_live
    # Apply and reload Caddy first so a reload failure leaves firewall/NAT untouched.
    if [ "$caddy_changed" -eq 1 ]; then
        backup=$(mktemp -d "$stage/vps-backup.XXXXXX")
        mkdir -p "$backup/sites"
        if [ -f "$ETC/caddy/Caddyfile" ]; then cp -p "$ETC/caddy/Caddyfile" "$backup/Caddyfile"; fi
        for f in "$ETC"/caddy/sites/*.caddy; do if [ -f "$f" ]; then cp -p "$f" "$backup/sites/"; fi; done
        install -d -m 755 "$ETC/caddy/sites"
        install -m 644 "$src/Caddyfile" "$ETC/caddy/Caddyfile"
        for f in "$src"/sites/*.caddy; do if [ -f "$f" ]; then install -m 644 "$f" "$ETC/caddy/sites/${f##*/}"; fi; done
        if [ "$remove_sites" -eq 1 ]; then
            for f in "$ETC"/caddy/sites/*.caddy; do [ -f "$src/sites/${f##*/}" ] || rm -f "$f"; done
        fi
        if ! systemctl reload caddy || ! systemctl is-active --quiet caddy; then
            echo 'Caddy reload failed; restoring previous configuration' >&2
            if [ -f "$backup/Caddyfile" ]; then install -m 644 "$backup/Caddyfile" "$ETC/caddy/Caddyfile"; else rm -f "$ETC/caddy/Caddyfile"; fi
            rm -f "$ETC"/caddy/sites/*.caddy
            for f in "$backup"/sites/*.caddy; do if [ -f "$f" ]; then install -m 644 "$f" "$ETC/caddy/sites/${f##*/}"; fi; done
            systemctl reload caddy >/dev/null 2>&1 || true
            return 1
        fi
    fi
    if [ "$nat_changed" -eq 1 ]; then nft -f "$src/nftables.conf"; fi
    if [ "$firewall_changed" -eq 1 ]; then nft -f "$src/nftables-firewall.conf"; fi
    if [ "$nat_changed$firewall_changed" != 00 ]; then
        install -d -m 755 "$ETC/nftables.d"
        if [ "$nat_changed" -eq 1 ]; then install -m 644 "$src/nftables.conf" "$ETC/nftables.d/homelab_nat.conf"; fi
        if [ "$firewall_changed" -eq 1 ]; then install -m 644 "$src/nftables-firewall.conf" "$ETC/nftables.d/homelab_firewall.conf"; fi
    fi
}

if [ "$MODE" != plan ]; then
    exec 9>"$LOCK"
    flock -n 9
fi
srcroot="$ROOT/vps"
if [ "$MODE" = rollback ]; then
    [ -L "$STATE/previous" ] || { echo 'No saved VPS configuration to roll back.' >&2; exit 1; }
    srcroot="$STATE/$(readlink "$STATE/previous")"
fi
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT HUP INT TERM
copy_sources "$srcroot" "$stage/input"
src="$stage/input"

if [ "$MODE" = rollback ]; then compare_live "$src" allow-removal; else compare_live "$src"; fi
validate_caddy "$src"
for file in "$src/nftables.conf" "$src/nftables-firewall.conf"; do
    if sed 's/#.*//' "$file" | grep -Eq '(^|[;[:space:]])flush[[:space:]]+ruleset'; then
        echo 'Refusing ruleset flush' >&2
        exit 1
    fi
    nft -c -f "$file"
done
if [ "$MODE" = plan ]; then
    [ "$caddy_changed$nat_changed$firewall_changed" != 000 ] || echo 'VPS configuration already matches.'
    exit 0
fi

save=1 remove_sites=0
if [ "$MODE" = rollback ]; then save=0 remove_sites=1; fi
deploy "$src" "$caddy_changed" "$nat_changed" "$firewall_changed" "$save" "$remove_sites"
systemctl is-active --quiet caddy
nft list table ip homelab_nat >/dev/null
nft list table inet firewall >/dev/null
echo 'VPS Caddy and managed tables active.'
