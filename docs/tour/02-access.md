# 2. Access

Admin and family access uses Tailscale. Private web apps use `*.1x8.me` names:
they resolve publicly to `chill-01`'s Tailscale address `100.92.173.71`, but
only tailnet clients can reach them. Public apps stay on `*.malice.biz` through
the VPS.

Tailnet authority is UndauntedGeiger (`tail61489d.ts.net`). `malice` is `.109`,
`chill-01` is `.71`, and the workstation `fedora` is `.28`. Every registered
device is kept on purpose; do not revoke devices without asking.

Admin targets:

- `ssh malice` from the workstation; Proxmox console is the fallback.
- `ssh <chill-01-tail-IP>`; from malice use `qm guest exec 101 -- <cmd>` (the
  deploy key is not in malice's `/root/.ssh`), so use direct SSH for deploys.
- `ssh vps` on public port 4522. The VPS is never reached over Tailscale.
- Local LAN is `192.168.1.0/24`: host `.2`, `chill-01` `.200`, `work-01` `.201`.
  SSH requires keys; root and password login are disabled.

A guest stop/start can rotate the cloud-init host key. Verify the new
fingerprint with
`qm guest exec 101 -- ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` before
updating `known_hosts`.

Keep one proven shell open and verify both directions while changing access.

Go deeper: [access matrix](../../AGENTS.md#access-matrix),
[edge guide](../../.omp/skills/homelab-edge/SKILL.md).
Next: [Data and storage](03-data-and-storage.md).
