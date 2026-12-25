from __future__ import annotations

import contextlib
import importlib.util
import io
from importlib.machinery import SourceFileLoader
from pathlib import Path
import unittest

from datetime import datetime, timedelta, timezone

LOADER = SourceFileLoader(
    "homelab_restic_retention", str(Path(__file__).resolve().parents[1] / "homelab-restic-retention")
)
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
retention = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(retention)

BASE = datetime(2026, 12, 1, 4, 30, tzinfo=timezone.utc)


def snapshot(index: int, tags: list[str], paths: list[str] | None = None) -> dict:
    return {
        "id": f"{index:064x}",
        "short_id": f"{index:08x}",
        "time": (BASE + timedelta(days=index)).isoformat().replace("+00:00", "Z"),
        "paths": retention.EXPECTED_PATHS if paths is None else paths,
        "tags": tags,
    }


class RetentionTests(unittest.TestCase):
    def test_classify_groups_by_path_set_and_status(self) -> None:
        found = [
            snapshot(1, ["backup-complete"]),
            snapshot(2, ["backup-partial"]),
            snapshot(3, []),
            snapshot(4, ["backup-complete"], retention.PREVIOUS_PATHS),
            snapshot(5, [], ["/only"]),
        ]
        groups = retention.classify(found)
        self.assertEqual(
            [[s["id"] for s in groups[name]] for name in ("complete", "partial", "unclassified", "legacy")],
            [
                [snapshot(4, [])["id"], snapshot(1, [])["id"]],
                [snapshot(2, [])["id"]],
                [snapshot(3, [])["id"]],
                [snapshot(5, [])["id"]],
            ],
        )
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                retention.classify([snapshot(1, ["backup-complete", "backup-partial"])])

    def test_plan_keeps_three_complete_and_partial_and_protects_restore_verified(self) -> None:
        found = [
            snapshot(1, ["backup-complete"]),
            snapshot(2, ["backup-complete", "restore-verified"]),
            snapshot(3, ["backup-complete"]),
            snapshot(4, ["backup-complete"]),
            snapshot(5, ["backup-partial"]),
            snapshot(6, ["backup-partial"]),
            snapshot(7, ["backup-partial"]),
            snapshot(8, ["backup-partial"]),
            snapshot(9, ["backup-complete"]),
        ]
        excess = retention.plan(retention.classify(found), cleanup_legacy=False)
        self.assertEqual({s["id"] for s in excess}, {snapshot(1, [])["id"], snapshot(5, [])["id"]})

    def test_unclassified_history_is_kept_until_three_complete_snapshots_exist(self) -> None:
        partial = snapshot(9, [])
        complete = [snapshot(index, ["backup-complete"]) for index in (1, 2, 3)]
        groups = retention.classify([partial, *complete[:2]])
        self.assertEqual(retention.plan(groups, cleanup_legacy=False), [])
        groups = retention.classify([partial, *complete])
        self.assertEqual([s["id"] for s in retention.plan(groups, cleanup_legacy=False)], [partial["id"]])

    def test_legacy_requires_cleanup_flag_and_respects_restore_verified(self) -> None:
        legacy = snapshot(1, [], ["/legacy"])
        verified = snapshot(2, ["restore-verified"], ["/legacy"])
        groups = retention.classify([legacy, verified])
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                retention.plan(groups, cleanup_legacy=False)
        self.assertEqual([s["id"] for s in retention.plan(groups, cleanup_legacy=True)], [legacy["id"]])


if __name__ == "__main__":
    unittest.main()
