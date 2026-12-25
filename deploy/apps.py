#!/usr/bin/env python3
"""Run from a private extracted Git archive on chill-01. Never store rendered Compose."""
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile

LIVE = Path('/opt/stacks')
SOURCE = Path.cwd() / 'stacks'
STATE = Path('/var/lib/homelab-deploy/apps')
PENDING = STATE / 'pending'
PREVIOUS = STATE / 'previous'
STACKS = ('apps', 'docs', 'edge', 'media', 'observability', 'personal', 'photos')
DASH = Path('observability/dashboard')
MARKERS = (Path('.deployed-meta'), Path('.deployed-commit'))


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def run(*args, label=None, combined=False):
    # Compose diagnostics can include interpolated secrets. Report the failed step only.
    result = sp.run(args, stdout=sp.PIPE, stderr=sp.STDOUT if combined else sp.PIPE, text=True)
    require(not result.returncode, f'{label or args[0]} failed (exit {result.returncode})')
    if result.stderr and 'variable is not set' in result.stderr:
        sys.exit(f'{label}: required environment variable missing')
    return result.stdout.strip()


def compose(root, stack, *args, combined=False):
    project = LIVE / stack
    return run('docker', 'compose', '--ansi', 'never', '--progress', 'plain', '-p', stack,
               '--project-directory', project, '--env-file', project / '.env',
               '-f', root / stack / 'docker-compose.yml', *args,
               label=f'{stack}: {args[0]}', combined=combined)


def files(root):
    for stack in STACKS:
        for path in (root / stack).rglob('*'):
            rel = path.relative_to(root)
            require(not path.is_symlink() and not {'state', '.env', 'suwayomi-auth-password'}
                    .intersection(rel.parts), f'Unsafe release input: {rel}')
            if path.is_file() and path.suffix not in ('.md', '.example'):
                yield rel


def changed(root, rel):
    target = LIVE / rel
    require(target.resolve() == target, f'Refusing symlink target: {rel}')
    return not target.is_file() or (root / rel).read_bytes() != target.read_bytes()


def consumers(services, changes):
    result = set()
    for name, service in services.items():
        for mount in service.get('volumes', []):
            if (mount['type'] == 'bind' and Path(mount['source']).is_relative_to(LIVE)
                    and any((LIVE / f).is_relative_to(mount['source']) for f in changes)):
                result.add(name)
    return result


def actions(output, stack):
    return set(re.findall(r'Container\s+' + re.escape(stack) + r'-(.+?)-\d+\s+(?:Recreate|Create|Starting)\b', output))


def inspect_stack(stack):
    ids = run('docker', 'ps', '-aq', '--filter', f'label=com.docker.compose.project={stack}').split()
    rows = json.loads(run('docker', 'inspect', *ids)) if ids else []
    return {row['Config']['Labels']['com.docker.compose.service']: row for row in rows}


def preflight():
    run('getent', 'group', '54001', label='dashboard inventory group')
    for name in ('pool', 'data', 'fast'):
        run('mountpoint', '-q', '/mnt/' + name, label=f'/mnt/{name} mount')
    require(Path('/mnt/data').samefile('/mnt/pool/takeover-primary/r1/mnt/data'), 'Wrong data mount')
    for path in ('/opt/music-bot/compose.yaml', 'media/state/aiostreams/instance.env', 'media/suwayomi-auth-password'):
        f = LIVE / path
        require(f.is_file() and f.stat().st_size, f'Missing input: {path}')
    for net in ('homelab-edge', 'homelab-dashboard'):
        run('docker', 'network', 'inspect', net, label=net)


def runtime_state(row):
    state = row['State']
    return (row['Id'], row['Image'], state['StartedAt'], state['Status'],
            state.get('Health', {}).get('Status', 'healthy'), row['HostConfig']['RestartPolicy']['Name'])


def approval_key(changes, plans, runtime):
    files_before = {str(p): hashlib.sha256((LIVE / p).read_bytes()).hexdigest()
                    if (LIVE / p).is_file() else None for p in changes}
    actions_before = {s: [sorted(todo), sorted(force)] for s, (_, todo, force) in plans.items()}
    plan = json.dumps([files_before, actions_before, runtime], sort_keys=True)
    return hashlib.sha256(plan.encode()).hexdigest()[:24]


def stable(stack, expected):
    actual = {name: runtime_state(row) for name, row in inspect_stack(stack).items()}
    require(actual == expected, f'{stack}: runtime changed; do not overwrite concurrent maintenance')


def preview(root):
    managed = set(files(root))
    for stack in STACKS:
        # Never traverse state, delete live files or let a stale build input override Git.
        for directory in ('config', 'dashboard', 'prometheus', 'alertmanager', 'blackbox'):
            for path in (LIVE / stack / directory).rglob('*'):
                if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.md':
                    require(path.relative_to(LIVE) in managed, f'Review unmanaged config: {path}')
    changes = sorted(p for p in managed if changed(root, p))
    for p in changes:
        print('config:', p)
    build = any(p.is_relative_to(DASH) for p in changes)
    if build:
        print('build: dashboard + pipeline-health')
    plans, images, runtime = {}, {}, {}
    for stack in STACKS:
        env = LIVE / stack / '.env'
        require(env.is_file(), f'{stack}: missing .env')
        cfg = json.loads(compose(root, stack, 'config', '--format', 'json'))['services']
        if stack == 'edge':
            require(all(p['host_ip'] != '127.0.0.1' for p in cfg['caddy']['ports']),
                    'edge: missing tailnet or WireGuard address')
        current = inspect_stack(stack)
        runtime[stack] = {name: runtime_state(row) for name, row in current.items()}
        orphans = current.keys() - cfg.keys()
        require(not orphans, f'{stack}: review orphan services {sorted(orphans)}; no automatic removal')
        force = consumers(cfg, changes)
        for name, service in cfg.items():
            for m in service.get('volumes', []):
                if m['type'] == 'bind':
                    src = Path(m['source'])
                    new_dir = src.is_relative_to(LIVE) and any((LIVE / f).is_relative_to(src) for f in changes)
                    require(src.exists() or new_dir, f'{stack}/{name}: missing bind {src}')
            if name in current:
                row = current[name]
                for m in service.get('volumes', []):
                    if m['type'] == 'bind' and Path(m['source']).is_relative_to(LIVE) and Path(m['source']).is_file():
                        mounted = Path(f'/proc/{row["State"]["Pid"]}/root') / m['target'].lstrip('/')
                        if not mounted.exists() or not mounted.samefile(m['source']):
                            force.add(name)
                old = row['Config']['Image']
                images[f'{stack}/{name}'] = [old, row['Image']]
                if old != service['image']:
                    print(f'image: {stack}/{name} {old} -> {service["image"]}')
            if 'build' in service and name != 'dashboard':
                sys.exit(f'{stack}/{name}: unsupported build; review before deploying')
        if build and stack == 'observability':
            force.update(('dashboard', 'pipeline-health'))
        dry = compose(root, stack, '--dry-run', 'up', '-d', '--no-build', '--pull', 'missing', combined=True)
        todo = actions(dry, stack) | force | (cfg.keys() - current.keys())
        require(todo <= cfg.keys(), f'{stack}: unexpected Compose action, review manually')
        if 'Pulling' in dry:
            print(f'{stack}: image download required')
        print(f'{stack}: {len(cfg)} services; compose={sorted(todo - force)}, refresh mounts/build={sorted(force)}')
        plans[stack] = (cfg, todo, force)
    return changes, plans, images, build, runtime


def validate(root, plans):
    obs = plans['observability'][0]
    for service, directory, entry, args in (
        ('prometheus', 'prometheus', '/bin/promtool', ['check', 'config', '/etc/prometheus/prometheus.yml']),
        ('alertmanager', 'alertmanager', '/bin/amtool', ['check-config', '/etc/alertmanager/alertmanager.yml']),
        ('blackbox-exporter', 'blackbox', '/bin/blackbox_exporter', ['--config.check', '--config.file=/etc/blackbox/blackbox.yml']),
    ):
        run('docker', 'run', '--rm', '--network', 'none', '--pull', 'never', '--entrypoint', entry,
            '-v', f'{root}/observability/{directory}:/etc/{directory}:ro', obs[service]['image'],
            *args, label=f'{service} candidate validation')
    run('docker', 'run', '--rm', '--network', 'none', '--pull', 'never', '-v',
        f'{root}/edge/Caddyfile:/etc/caddy/Caddyfile:ro', plans['edge'][0]['caddy']['image'],
        'caddy', 'adapt', '--config', '/etc/caddy/Caddyfile', label='Caddy candidate validation')


def install(target, data, mode=0o644):
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as out:
        path = Path(out.name)
        try:
            out.write(data)
            out.flush()
            if target.exists():
                info = target.stat()
                os.fchown(out.fileno(), info.st_uid, info.st_gid)
            os.fchmod(out.fileno(), mode)
            os.replace(path, target)
        finally:
            path.unlink(missing_ok=True)


def snapshot(changes, plans, images, runtime=None):
    temp = Path(tempfile.mkdtemp(dir=STATE))
    for p in [*files(SOURCE), *MARKERS]:
        if (LIVE / p).is_file():
            (temp / p).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(LIVE / p, temp / p)
    affected = {s: sorted(todo) for s, (_, todo, _) in plans.items() if todo}
    containers = {stack: sorted(row[0] for row in rows.values())
                  for stack, rows in (runtime or {}).items()}
    record = dict(changes=list(map(str, changes)), affected=affected, images=images,
                  generation=temp.name, containers=containers)
    (temp / 'inventory.json').write_text(json.dumps(record))
    # Keep replaced images reachable through the weekly dangling-image prune.
    for key, (_, image) in images.items():
        stack, name = key.split('/')
        if name in affected.get(stack, []):
            run('docker', 'image', 'tag', image, f'homelab-rollback/{stack}-{name}:{temp.name}')
    temp.rename(PENDING)


def retire(directory):
    if not directory.exists():
        return
    record = json.loads((directory / 'inventory.json').read_text())
    for stack, names in record['affected'].items():
        for name in names:
            ref = f'homelab-rollback/{stack}-{name}:{record["generation"]}'
            if run('docker', 'image', 'ls', '-q', ref):
                run('docker', 'image', 'rm', ref, label='retire previous rollback tag')
    shutil.rmtree(directory)


def activate(stack, services, force):
    args = ['up', '-d', '--no-build', '--pull', 'never', '--wait', '--wait-timeout', '360']
    if force:
        compose(LIVE, stack, *args, '--no-deps', '--force-recreate', *sorted(force))
    if services - force:
        compose(LIVE, stack, *args, '--no-deps', *sorted(services - force))


def verify():
    for stack in STACKS:
        expected = json.loads(compose(LIVE, stack, 'config', '--format', 'json'))['services']
        current = inspect_stack(stack)
        require(expected.keys() == current.keys(), f'{stack}: service inventory mismatch')
        for name, row in current.items():
            require(row['HostConfig']['RestartPolicy']['Name'] == expected[name].get('restart', 'no'),
                    f'{stack}/{name}: live restart policy differs from Compose')
            state = row['State']
            require(state['Status'] == 'running' and state.get('Health', {}).get('Status', 'healthy') == 'healthy',
                    f'{stack}/{name} is not healthy')
            for mount in expected[name].get('volumes', []):
                if mount['type'] != 'bind':
                    continue
                source = Path(mount['source'])
                if source.is_relative_to(LIVE) and 'state' not in source.parts and source.is_file():
                    inside = Path(f'/proc/{state["Pid"]}/root') / mount['target'].lstrip('/')
                    require(inside.samefile(source), f'{stack}/{name}: stale bind {source}')
        dry = compose(LIVE, stack, '--dry-run', 'up', '-d', '--no-build', '--pull', 'never', combined=True)
        require(not actions(dry, stack), f'{stack}: Compose still reports pending changes')
    for url in ('http://127.0.0.1:9091/-/ready', 'http://127.0.0.1:9093/-/ready',
                'https://home.1x8.me/', 'https://photos.malice.biz/api/server/ping'):
        run('curl', '-fsS', '--max-time', '8', '--retry', '4', '--retry-connrefused', url, label=url)
    ready = run('docker', 'exec', 'media-flaresolverr-1', 'curl', '-fsS', '--retry', '5', '--retry-connrefused',
                '--max-time', '5', 'http://127.0.0.1:8191/', label='FlareSolverr readiness')
    require('ready' in json.loads(ready)['msg'], 'FlareSolverr not ready')
    status = run('curl', '-sS', '--max-time', '8', '--retry', '5', '--retry-connrefused',
                 '-o', '/dev/null', '-w', '%{http_code}', 'http://10.44.0.2:4567/api/v1/settings/about')
    require(status == '401', 'Suwayomi did not reject anonymous access')
    if (LIVE / 'observability/prometheus/public.json').is_file():
        run('bash', 'host/public-check.sh', label='public route probes')
    else:
        run('/usr/local/bin/homelab-public-check', label='pre-inventory rollback probes')
    print('Verified Compose convergence, container health, monitoring and public routes.')


def restore_files(old, paths):
    for rel in paths:
        require(not Path(rel).is_absolute() and '..' not in Path(rel).parts
                and not {'state', '.env', 'suwayomi-auth-password'}.intersection(Path(rel).parts),
                'Invalid rollback path')
        target = LIVE / rel
        require(target.resolve() == target, f'Refusing symlink target: {rel}')
        if (old / rel).exists():
            install(target, (old / rel).read_bytes(), (old / rel).stat().st_mode & 0o777)
        else:
            target.unlink(missing_ok=True)


def remove_added_containers(stack, expected, existing_ids):
    for name, row in inspect_stack(stack).items():
        if name not in expected and row['Id'] not in existing_ids:
            run('docker', 'rm', '-f', row['Id'], label=f'{stack}/{name} rollback removal')


def rollback():
    old = PENDING if PENDING.exists() else PREVIOUS
    require(old.is_dir(), 'No application rollback saved')
    record = json.loads((old / 'inventory.json').read_text())
    for stack in STACKS:
        compose(old, stack, 'config', '-q')
    for key, (ref, image) in record['images'].items():
        stack, name = key.split('/')
        if name in record['affected'].get(stack, []):
            run('docker', 'image', 'tag', image, ref, label=f'{key} previous image')
    restore_files(old, record['changes'])
    existing = record.get('containers') or {}
    for stack, names in record['affected'].items():
        expected = set(json.loads(compose(LIVE, stack, 'config', '--format', 'json'))['services'])
        remove_added_containers(stack, expected, set(existing.get(stack, [])))
        restored = set(names) & expected
        if restored:
            activate(stack, restored, restored)
    verify()
    restore_files(old, MARKERS)
    retire(STATE / 'recovered')
    old.rename(STATE / 'recovered')
    print('Previous configuration restored; application data untouched.')


def record_revision(sha):
    stamp = datetime.now(timezone.utc).isoformat()
    install(LIVE / MARKERS[1], f'{sha}\n'.encode())
    install(LIVE / MARKERS[0], f'commit={sha}\nbranch=main\ndirty=0\ndeployed_at={stamp}\n'.encode())


def publish(sha):
    verify()
    record_revision(sha)
    if PENDING.exists():
        retire(PREVIOUS)
        PENDING.rename(PREVIOUS)
    print('Verified release', sha)


def main(action, sha, approval=None):
    preflight()
    if action != 'rollback':
        targets = run('bash', 'host/public-check.sh', '--targets')
        install(SOURCE / 'observability/prometheus/public.json', (targets + '\n').encode())
    if action == 'plan':
        changes, plans, _, _, runtime = preview(SOURCE)
        if PENDING.exists():
            print('Unverified deployment: verify the exact live release or review rollback.')
        else:
            print(f'APPROVE={sha}:{approval_key(changes, plans, runtime)}')
        return
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STATE / 'lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if action == 'rollback':
            return rollback()
        require(action in ('apply', 'verify') and re.fullmatch('[a-f0-9]{40}', sha), 'Invalid application release')
        changes, plans, images, build, runtime = preview(SOURCE)
        if action == 'verify':
            require(not changes and not any(todo for _, todo, _ in plans.values()),
                    'Candidate does not match running configuration; refusing to publish')
            return publish(sha)
        require(not PENDING.exists(), 'Unverified deployment; verify or review rollback first')
        require(approval == approval_key(changes, plans, runtime), 'Plan changed; run make plan again')
        for stack, rows in runtime.items():
            for name, (_, _, _, status, health, _) in rows.items():
                require(status == 'running' and health == 'healthy',
                        f'{stack}/{name}: unhealthy or stopped; resolve incident first')
        new_services = sorted(f'{s}/{n}' for s, (cfg, _, _) in plans.items() for n in cfg if f'{s}/{n}' not in images)
        provisioned = set(filter(None, os.getenv('PROVISION', '').split(',')))
        require(set(new_services) <= provisioned,
                'New services require explicit provisioning review: ' + ', '.join(new_services))
        for stack, (cfg, todo, _) in plans.items():
            for name in todo:
                image = cfg[name]['image']
                if image != 'homelab-dashboard:local' and not run('docker', 'image', 'ls', '-q', image):
                    run('docker', 'pull', image, label=f'{stack}/{name} pull')
        validate(SOURCE, plans)
        if build:
            image_id = run('docker', 'build', '-q', SOURCE / DASH, label='dashboard build').splitlines()[-1]
            run('docker', 'run', '--rm', '--network', 'none', image_id, 'python', '-c',
                'import app, metrics, snapshot', label='dashboard imports')
        modified = changes or any(todo for _, todo, _ in plans.values())
        if modified:
            for stack in STACKS:
                stable(stack, runtime[stack])
            require(approval == approval_key(changes, plans, runtime), 'Live files changed during staging')
            snapshot(changes, plans, images, runtime)
            install(LIVE / MARKERS[0], b'commit=unverified\ndirty=1\n')
            if build:
                run('docker', 'image', 'tag', image_id, 'homelab-dashboard:local')
            for rel in changes:
                src = SOURCE / rel
                install(LIVE / rel, src.read_bytes(), 0o755 if os.access(src, os.X_OK) else 0o644)
            for stack, (_, todo, force) in plans.items():
                if todo:
                    stable(stack, runtime[stack])
                    print('Applying', stack, sorted(todo), flush=True)
                    activate(stack, todo, force)
        publish(sha)


if __name__ == '__main__':
    main(*sys.argv[1:])
