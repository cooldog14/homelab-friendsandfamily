#!/usr/bin/env python3
"""Send only the selected Git tree, never a developer's working directory."""
import os
import re
import shlex
import subprocess as sp
import sys

PAYLOAD = {'apps': ('deploy/apps.py', 'stacks', 'host/public-check.sh', 'vps/sites'),
           'host': ('deploy/host.sh', 'host', 'stacks/observability/dashboard/parsers.py', 'host/homelab-dashboard.conf'),
           'malice': ('deploy/malice.sh', 'host/homelab-metrics', 'host/homelab-backup-stats',
                      'host/smartd-notify', 'host/malice-backup-stats-env.conf',
                      'host/malice-smartd-config', 'host/malice-nut'),
           'vps': ('deploy/vps.sh', 'vps/Caddyfile', 'vps/sites',
                   'vps/nftables.conf', 'vps/nftables-firewall.conf')}


def git(*args):
    return sp.check_output(['git', *args], stderr=sp.DEVNULL).decode().strip()


def main(action, scope=None):
    if action == 'rollback' and not os.getenv('SCOPE'):
        sys.exit('Specify SCOPE=apps, host or vps for rollback')
    scope = scope or os.getenv('SCOPE') or 'apps'
    unit = os.getenv('UNIT', '')
    if scope not in PAYLOAD or action not in ('plan', 'apply', 'rollback', 'verify'):
        sys.exit('Choose SCOPE=apps, host, malice or vps and plan, apply or rollback')
    if action == 'verify' and scope != 'apps':
        sys.exit('Only application releases have a verification marker')
    if unit and (scope != 'host' or not re.fullmatch(r'[a-z0-9@-]+', unit)):
        sys.exit('UNIT is only for a named host unit family')
    if scope == 'host' and action != 'plan' and not unit:
        sys.exit('Specify UNIT, e.g. UNIT=homelab-metrics')
    sha = git('rev-parse', 'HEAD')
    if action != 'rollback':
        if git('status', '--porcelain', '--untracked-files=all', '--', 'Makefile', 'deploy', 'host', 'stacks', 'vps', 'bootstrap.sh'):
            sys.exit('Deployment inputs are dirty. Review and commit them first.')
        if action in ('apply', 'verify'):
            approval = os.getenv('APPROVE', '')
            pattern = sha + (r':[0-9a-f]{24}' if action == 'apply' and scope == 'apps' else '')
            if not re.fullmatch(pattern, approval):
                sys.exit('Review make plan and pass its approval value for this revision')
            if git('ls-remote', '--exit-code', 'origin', 'refs/heads/main').split()[0] != sha:
                sys.exit('HEAD is not the published origin/main release')
    print(f'{scope} {action} {sha}', flush=True)
    script, *paths = PAYLOAD[scope]
    command = ['python3', script, action, sha] if scope == 'apps' else ['sh', script, action]
    if unit:
        command.append(unit)
    if action == 'apply' and scope == 'apps':
        command.append(approval.split(':')[1])
        if os.getenv('PROVISION'):
            command = ['env', f'PROVISION={os.environ["PROVISION"]}', *command]
    if scope == 'vps':
        ssh = shlex.split(os.environ['VPS_SSH'])
    elif scope == 'malice':
        ssh = shlex.split(os.environ.get('MALICE_SSH', 'ssh malice'))
    else:
        ssh = ['ssh', os.environ['HOST']]
    data = sp.check_output(['git', 'archive', '--format=tar', sha, '--', script, *paths])
    # No user-writable staging directory between extraction and privileged use.
    stage = '''set -eu
umask 077
tmp=$(mktemp -d /var/tmp/homelab.XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
cd "$tmp"
tar --no-same-owner -xpf -
umask 022
''' + shlex.join(command)
    remote = ('' if scope in ('vps', 'malice') else 'sudo -n ') + 'sh -c ' + shlex.quote(stage)
    sp.run([ssh[0], '-oBatchMode=yes', '-oStrictHostKeyChecking=yes', '-oUpdateHostKeys=no',
            *ssh[1:], remote], input=data, check=True)


if __name__ == '__main__':
    try:
        main(*sys.argv[1:])
    except sp.CalledProcessError as exc:
        sys.exit(f'{exc.cmd[0]} failed (exit {exc.returncode})')
