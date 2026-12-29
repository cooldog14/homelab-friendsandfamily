#!/bin/sh
# Deploy malice host scripts, SMART helper and backup-stats override;
# render and validate /etc/smartd.conf.
set -eu
usage() { echo 'usage: sh deploy/malice.sh plan | apply' >&2; exit 2; }
[ "$#" -eq 1 ] || usage
action=$1
case $action in plan|apply) ;; *) usage ;; esac
root=${MALICE_ROOT:-}
lock=${MALICE_LOCK:-/run/lock/homelab-deploy-malice.lock}
[ -d host ] || { echo 'run from repository root (host/ is missing)' >&2; exit 1; }
[ -z "$root" ] || [ "$action" = plan ] || { echo 'MALICE_ROOT is permitted only for read-only plans' >&2; exit 2; }

# source:target:mode
entries='
host/homelab-metrics:/usr/local/bin/homelab-metrics:0755
host/homelab-backup-stats:/usr/local/bin/homelab-backup-stats:0755
host/smartd-notify:/usr/local/bin/smartd-notify:0755
host/malice-backup-stats-env.conf:/etc/systemd/system/homelab-backup-stats.service.d/env.conf:0644
'

validate() {
  file=$1
  shebang=$(head -n 1 "$file")
  case "$shebang" in
    *python*) python3 -c 'import ast,sys; ast.parse(open(sys.argv[1], encoding="utf-8").read())' "$file";;
    *sh) sh -n "$file";;
  esac
}

changed=''
for spec in $entries; do
  source=${spec%%:*}; rest=${spec#*:}; target=${rest%%:*}
  [ -f "$source" ] || { echo "missing source: $source" >&2; exit 1; }
  if [ ! -f "$root$target" ] || ! cmp -s "$source" "$root$target"; then
    changed="$changed $spec"
  fi
done

candidate=$(mktemp)
trap 'rm -f "$candidate"' EXIT HUP INT TERM
sh host/malice-smartd-config > "$candidate"
smartd -q showtests -c "$candidate" >/dev/null
smartd_changed=0
if [ ! -f "$root/etc/smartd.conf" ] || ! cmp -s "$candidate" "$root/etc/smartd.conf"; then
  smartd_changed=1
  changed="$changed smartd:/etc/smartd.conf"
fi

if [ "$action" = plan ]; then
  if [ -z "$changed" ]; then echo "no changes for malice"; exit 0; fi
  echo "malice deployment plan:"
  for spec in $changed; do
    case $spec in
      smartd:*) printf '  smartd:/etc/smartd.conf\n';;
      *) source=${spec%%:*}; rest=${spec#*:}; target=${rest%%:*}
         printf '  %s -> %s\n' "$source" "$target"
         validate "$source";;
    esac
  done
  echo 'no service reload, timer or data-job execution'
  exit 0
fi

[ "$(id -u)" -eq 0 ] || { echo 'apply requires root' >&2; exit 1; }
command -v flock >/dev/null 2>&1 || { echo 'flock is required' >&2; exit 1; }
mkdir -p "$(dirname "$lock")"
exec 9>"$lock"
flock -n 9 || { echo 'another malice deployment is in progress' >&2; exit 1; }
[ -n "$changed" ] || { echo "no changes for malice"; exit 0; }
for spec in $entries; do
  validate "${spec%%:*}"
done
for spec in $entries; do
  source=${spec%%:*}; rest=${spec#*:}; target=${rest%%:*}; mode=${rest##*:}
  install -D -m "$mode" "$source" "$target"
done
if [ "$smartd_changed" = 1 ]; then
  install -m 0644 "$candidate" /etc/smartd.conf
  systemctl reload smartmontools
fi
case " $changed " in
  *" host/malice-backup-stats-env.conf:"*) systemctl daemon-reload ;;
esac
echo "installed malice host scripts; timers were not restarted"
