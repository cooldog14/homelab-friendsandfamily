#!/bin/sh
# Run from the repository root copied to the private deployment directory.
# shellcheck disable=SC2086 # These are whitespace-delimited entries built only from validated unit basenames.
set -eu
usage() { echo 'usage: sh deploy/host.sh plan [unit] | apply unit | rollback unit' >&2; exit 2; }
[ "$#" -ge 1 ] && [ "$#" -le 2 ] || usage
action=$1
unit=${2-}
case $action in plan|apply|rollback) ;; *) usage ;; esac
[ "$action" = plan ] || [ -n "$unit" ] || usage
[ -z "$unit" ] || case $unit in *[!A-Za-z0-9_.@-]*|.*|*-|*.) usage ;; esac
case $unit in malice-*) echo 'malice host units are outside the chill-01 scope' >&2; exit 2;; esac
[ "$unit" != all ] || { [ "$action" = plan ] || usage; }

src=host
plan_root=${HOST_PLAN_ROOT:-}
[ -z "$plan_root" ] || [ "$action" = plan ] || { echo 'HOST_PLAN_ROOT is permitted only for read-only plans' >&2; exit 2; }
unit_dir=${plan_root}/etc/systemd/system
bin_dir=${plan_root}/usr/local/bin
state_root=/var/lib/homelab-deploy/host
lock=/run/lock/homelab-deploy-host.lock
[ -d "$src" ] || { echo 'run from repository root (host/ is missing)' >&2; exit 1; }

# `all` is read-only planning; a named family is resolved from its exact unit files.
units=''
if [ "$unit" = all ] || [ -z "$unit" ]; then
  for f in "$src"/homelab-*.service "$src"/homelab-*.timer "$src"/homelab-*.socket; do
    [ -f "$f" ] && units="$units unit:${f##*/}"
  done
  [ ! -f "$src/notify@.service" ] || units="$units unit:notify@.service"
else
  case $unit in
    notify@) f=$src/notify@.service; [ -f "$f" ] && units=" unit:notify@.service" ;;
    *)
      for suffix in service timer socket; do
        f=$src/$unit.$suffix
        [ ! -f "$f" ] || units="$units unit:${f##*/}"
      done
      ;;
  esac
fi
# These bootstrap-installed programs have no systemd unit family.
case $unit in
  homelab-restic-retention|homelab-music-dedupe|homelab-music-organize|homelab-bulk-import)
    [ -f "$src/$unit" ] || { echo "missing source: $src/$unit" >&2; exit 1; }
    entries=" bin:$unit"
    units=''
    ;;
  *)
    [ -n "$units" ] || { echo "unknown host unit family: $unit" >&2; exit 2; }
    entries=$units
    ;;
esac

# Programs installed by bootstrap and invoked by the matching service family.
program_for() {
  case $1 in
    homelab-backup) printf backup.sh;;
    homelab-backup-watchdog) printf backup-watchdog.sh;;
    homelab-public-check) printf public-check.sh;;
    homelab-backup-stats|homelab-ddns-update|homelab-firewall-neko|homelab-lego-renew|homelab-metrics|homelab-restic-check|homelab-restic-retention|homelab-alert-check|homelab-audit|homelab-dashboard-containers|homelab-download-payloads|homelab-gelato-import|homelab-pipeline-check) printf '%s' "$1";;
  esac
}
if [ -z "$unit" ]; then
  for f in "$src"/homelab-*.service; do
    [ -f "$f" ] || continue
    stem=${f##*/}; stem=${stem%.service}
    program=$(program_for "$stem")
    [ -n "$program" ] || continue
    case "$entries" in *" bin:$program"*) continue;; esac
    [ -f "$src/$program" ] || { echo "missing source: $src/$program" >&2; exit 1; }
    entries="$entries bin:$program"
  done
  for program in homelab-restic-retention homelab-music-dedupe homelab-music-organize homelab-bulk-import; do
    [ ! -f "$src/$program" ] || entries="$entries bin:$program"
  done
else
  program=$(program_for "$unit")
  if [ -n "$program" ]; then
    [ -f "$src/$program" ] || { echo "missing source: $src/$program" >&2; exit 1; }
    entries="$entries bin:$program"
  fi
fi

path_for() {
  case $1 in
    unit:*) printf '%s/%s' "$unit_dir" "${1#unit:}";;
    bin:backup.sh) printf '%s/homelab-backup' "$bin_dir";;
    bin:backup-watchdog.sh) printf '%s/homelab-backup-watchdog' "$bin_dir";;
    bin:dashboard.conf) printf '/etc/tmpfiles.d/homelab-dashboard.conf';;
    bin:public-check.sh) printf '%s/homelab-public-check' "$bin_dir";;
    bin:*) printf '%s/%s' "$bin_dir" "${1#bin:}";;
  esac
}
case " $entries " in
  *" bin:homelab-dashboard-containers "*) entries="bin:homelab_dashboard_parsers.py bin:dashboard.conf $entries";;
esac
source_for() {
  case $1 in
    bin:homelab_dashboard_parsers.py) printf '%s' stacks/observability/dashboard/parsers.py;;
    bin:dashboard.conf) printf '%s' host/homelab-dashboard.conf;;
    *) printf '%s/%s' "$src" "${1#*:}";;
  esac
}
validate() {
  entry=$1
  file=$2
  case $entry in
    unit:*) systemd-analyze verify "$file";;
    bin:*)
      shebang=$(head -n 1 "$file")
      case $shebang in
        *'"""Pure parsers'*) python3 -c 'import ast, yaml, sys; ast.parse(open(sys.argv[1], encoding="utf-8").read())' "$file";;
        *'d /run/homelab-dashboard'*) systemd-tmpfiles --root="${HOST_PLAN_ROOT:-/}" --cat-config "$file" >/dev/null 2>&1;;
        *python*) python3 -c 'import ast,sys; ast.parse(open(sys.argv[1], encoding="utf-8").read())' "$file";;
        *bash*) bash -n "$file";;
        *sh*) sh -n "$file";;
      esac
      ;;
  esac
}
changed_entries=''
for entry in $entries; do
  source=$(source_for "$entry")
  target=$(path_for "$entry")
  [ -f "$source" ] || { echo "missing source: $source" >&2; exit 1; }
  if [ ! -f "$target" ] || ! cmp -s "$source" "$target"; then changed_entries="$changed_entries $entry"; fi
done

if [ "$action" = plan ]; then
  if [ -z "$changed_entries" ]; then echo "no changes for ${unit:-host unit scope}"; exit 0; fi
  echo "host deployment plan (${unit:-all known chill-01 unit families}):"
  for entry in $changed_entries; do
    printf '  %s\n' "$entry"
    validate "$entry" "$(source_for "$entry")"
  done
  echo 'no enable/start/restart, bootstrap, firewall, or data-job execution'
  exit 0
fi

[ "$(id -u)" -eq 0 ] || { echo 'apply and rollback require root' >&2; exit 1; }
command -v flock >/dev/null 2>&1 || { echo 'flock is required' >&2; exit 1; }
mkdir -p "$(dirname "$lock")"
exec 9>"$lock"
flock -n 9 || { echo 'another host deployment is in progress' >&2; exit 1; }
umask 077
mkdir -p "$state_root/$unit"
chmod 0700 /var/lib/homelab-deploy "$state_root" "$state_root/$unit"
backup=$state_root/$unit
if [ "$unit" = homelab-dashboard-containers ] && ! getent group 54001 >/dev/null; then
  groupadd --system --gid 54001 homelab-dashboard
fi

if [ "$action" = rollback ]; then
  [ -f "$backup/current/manifest" ] || { echo "no saved deployment for $unit" >&2; exit 1; }
  while IFS=' ' read -r entry existed; do
    target=$(path_for "$entry")
    if [ "$existed" = yes ]; then install -D -m "$(cat "$backup/current/$entry.mode")" "$backup/current/$entry" "$target"; else rm -f "$target"; fi
  done < "$backup/current/manifest"
  systemctl daemon-reload
  while IFS=' ' read -r entry existed; do
    if [ "$existed" = yes ]; then case $entry in unit:*) systemd-analyze verify "$(path_for "$entry")";; esac; fi
  done < "$backup/current/manifest"
  echo "rolled back $unit; prior enablement and active state were not changed"
  exit 0
fi
[ -n "$changed_entries" ] || { echo "no changes for $unit"; exit 0; }
for entry in $changed_entries; do validate "$entry" "$(source_for "$entry")"; done
rm -rf "$backup/next"
mkdir -m 0700 "$backup/next"
: > "$backup/next/manifest"
for entry in $entries; do
  target=$(path_for "$entry")
  if [ -f "$target" ]; then
    install -m 0600 "$target" "$backup/next/$entry"
    stat -c '%a' "$target" > "$backup/next/$entry.mode"
    printf '%s yes\n' "$entry" >> "$backup/next/manifest"
  else printf '%s no\n' "$entry" >> "$backup/next/manifest"; fi
done
rm -rf "$backup/previous"
[ ! -d "$backup/current" ] || mv "$backup/current" "$backup/previous"
mv "$backup/next" "$backup/current"
restore_on_error() {
  result=$?
  trap - 0
  if [ "$result" -ne 0 ] && [ -f "$backup/current/manifest" ]; then
    while IFS=' ' read -r entry existed; do
      target=$(path_for "$entry")
      if [ "$existed" = yes ]; then install -D -m "$(cat "$backup/current/$entry.mode")" "$backup/current/$entry" "$target"; else rm -f "$target"; fi
    done < "$backup/current/manifest"
    systemctl daemon-reload || :
  fi
  exit "$result"
}
trap restore_on_error 0
for entry in $changed_entries; do
  target=$(path_for "$entry")
  case $entry in
    bin:dashboard.conf) mode=0644;;
    unit:*) mode=0644;;
    bin:*) mode=0755;;
  esac
  install -D -m "$mode" "$(source_for "$entry")" "$target"
done
systemctl daemon-reload
for entry in $changed_entries; do validate "$entry" "$(path_for "$entry")"; done
trap - 0
echo "installed and verified $unit; units were not enabled, started, or restarted"
