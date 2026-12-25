#!/usr/bin/env python3
"""Enforce the alertmanager-gotify-bridge annotation contract on alert rules."""

from pathlib import Path
import sys

import yaml

RULES = Path(__file__).resolve().parents[1] / "stacks/observability/prometheus/rules/homelab.yml"
PRIORITIES = {"warning": "5", "critical": "8"}


def main() -> int:
    document = yaml.safe_load(RULES.read_text(encoding="utf-8")) or {}
    failures = []
    count = 0
    for group in document.get("groups") or []:
        for rule in group.get("rules") or []:
            if "alert" not in rule:
                continue
            count += 1
            name = rule["alert"]
            severity = (rule.get("labels") or {}).get("severity")
            annotations = rule.get("annotations") or {}
            if severity not in PRIORITIES:
                failures.append(f"{name}: severity must be warning or critical")
            elif str(annotations.get("priority")) != PRIORITIES[severity]:
                failures.append(f"{name}: priority must be {PRIORITIES[severity]} for {severity}")
            for key in ("summary", "description"):
                if not isinstance(annotations.get(key), str) or not annotations[key].strip():
                    failures.append(f"{name}: missing {key} annotation")
    if failures:
        print("\n".join(failures), file=sys.stderr)
        return 1
    print(f"alert rules ok ({count} rules)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
