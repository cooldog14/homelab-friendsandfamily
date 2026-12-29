# 6. Changing things

Git is the source of truth. Commit and publish the reviewed revision to
`origin/main` before deploying. The deploy launcher archives a clean git
revision and never ships local env or state.

`make check` validates Compose, both Caddy configs, the public check list,
shell scripts and alert rules, and runs the dashboard, deployment and Worker
tests.

Every apply starts with a read-only preview and needs the full approval value
from that preview:

- `make plan` previews the application release. Apply with
  `make deploy APPROVE=<sha>:<plan>`. Application approval includes a
  fingerprint of live containers, pending actions and prior file contents; a
  changed plan needs fresh review.
- `make plan SCOPE=host` previews one host unit family. Apply with
  `make host UNIT=<unit-family> APPROVE=<sha>`. It installs units and timers
  without starting jobs.
- `make plan SCOPE=malice` previews the malice scripts, SMART helper and
  backup-stats override; it renders and validates `/etc/smartd.conf`. Apply
  with `make malice APPROVE=<sha>`; it reloads `smartmontools` only when the
  SMART schedule changed.
- `make plan SCOPE=vps` previews the public edge. Apply with
  `make vps APPROVE=<sha>`. It validates Caddy and both nftables candidate
  files before installing anything. CrowdSec is bootstrap-provisioned from
  `vps/crowdsec/`, not managed by `make vps`.

Host changes require a single unit family. Bootstrap scripts are for
provisioning, not routine updates. There is no automatic orphan removal or
database rollback. Read [deploy rollback](../../RUNBOOK.md#deploy-rollback)
before deploying.

`make restore-test` checks selected files and dumps from both repositories in
private scratch; it does not boot a VM or start a restored application.
`make restore-immich` checks a disposable photo across both repositories using
a networkless matching PostgreSQL image and compares the asset record and
original SHA-256. It expects `homelab-restore-test.jpg` uploaded and a complete
nightly snapshot; it removes its scratch copies and leaves old Docker volumes.

Go deeper: [AGENTS.md](../../AGENTS.md),
[ops guide](../../.omp/skills/homelab-ops/SKILL.md),
[deploy rollback](../../RUNBOOK.md#deploy-rollback),
[public service down](../../RUNBOOK.md#public-service-down).
Next: [Backups and recovery](07-backups-and-recovery.md).
