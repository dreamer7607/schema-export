import copy
import json
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from datetime import datetime, timedelta, timezone

import rollback_plan_core
from undo_redo_core import (
    RETENTION_DAYS, begin_move, cancel_pending, complete_move, fingerprint_records,
    new_state, prune_state, reconcile_pending, record_normal_push, target_for, validate_state,
)


def records(name, data, mime="text/plain"):
    import hashlib
    return {name: {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data), "mime_type": mime}}


def stamp(days_ago=0):
    return (datetime(2026, 12, 29, tzinfo=timezone.utc) - timedelta(days=days_ago)).isoformat().replace("+00:00", "Z")


class FingerprintTests(unittest.TestCase):
    def test_ignores_drive_metadata_but_includes_path_content_size_and_mime(self):
        a = {"a.txt": {"sha256": "a" * 64, "size": 3, "mime_type": "text/plain", "drive_file_id": "one", "modified_time": "x"}}
        b = {"a.txt": {"sha256": "a" * 64, "size": 3, "mime_type": "text/plain", "drive_file_id": "two", "version": "99"}}
        self.assertEqual(fingerprint_records(a), fingerprint_records(b))
        self.assertNotEqual(fingerprint_records(a), fingerprint_records(records("b.txt", b"abc")))
        self.assertNotEqual(fingerprint_records(a), fingerprint_records({"a.txt": {"sha256": "a" * 64, "size": 3, "mime_type": "application/octet-stream"}}))


class StackTransitionTests(unittest.TestCase):
    def setUp(self):
        self.a = records("test.txt", b"A")
        self.b = records("test.txt", b"B")
        self.c = records("test.txt", b"C")
        self.d = records("test.txt", b"D")
        self.state = new_state("dreamer7607/motivation-profile", "main", "a" * 40, self.a, now=stamp())

    def push(self, commit, file_records, when):
        self.state = record_normal_push(self.state, "dreamer7607/motivation-profile", "main", commit, file_records, now=when)

    def begin(self, action, op, target_commit, target_records, when):
        self.state = begin_move(
            self.state, action, op, 7, target_commit,
            self.state["states"][self.state["cursor"]]["fingerprint"],
            fingerprint_records(target_records), now=when
        )

    def finish(self, file_records, commit, when):
        self.state = complete_move(self.state, fingerprint_records(file_records), commit, now=when)

    def test_normal_pushes_create_distinct_states_and_duplicate_is_collapsed(self):
        self.push("b" * 40, self.b, stamp(-1))
        self.push("c" * 40, self.b, stamp(-1))
        self.push("d" * 40, self.c, stamp(-1))
        self.assertEqual(len(self.state["states"]), 3)
        self.assertEqual(self.state["cursor"], 2)
        self.assertEqual(self.state["states"][1]["latest_commit_sha"], "c" * 40)

    def test_undo_redo_moves_one_distinct_state_at_a_time(self):
        self.push("b" * 40, self.b, stamp(-1))
        self.push("c" * 40, self.c, stamp(-1))
        self.begin("UNDO", "op1", "b" * 40, self.b, stamp(-1))
        self.finish(self.b, "d" * 40, stamp(-1))
        self.assertEqual(self.state["cursor"], 1)
        self.begin("REDO", "op2", "c" * 40, self.c, stamp(-1))
        self.finish(self.c, "e" * 40, stamp(-1))
        self.assertEqual(self.state["cursor"], 2)
        self.assertEqual(self.state["states"][2]["latest_commit_sha"], "e" * 40)

    def test_new_push_after_undo_discards_redo_future(self):
        self.push("b" * 40, self.b, stamp(-1))
        self.push("c" * 40, self.c, stamp(-1))
        self.begin("UNDO", "op1", "b" * 40, self.b, stamp(-1))
        self.finish(self.b, "d" * 40, stamp(-1))
        self.push("e" * 40, self.d, stamp(-1))
        self.assertEqual([x["fingerprint"] for x in self.state["states"]],
                         [fingerprint_records(self.a), fingerprint_records(self.b), fingerprint_records(self.d)])
        with self.assertRaisesRegex(ValueError, "Nothing to Redo"):
            target_for(self.state, "REDO", fingerprint_records(self.d))

    def test_nonconsecutive_same_content_is_kept_as_a_separate_history_point(self):
        self.push("b" * 40, self.b, stamp(-1))
        self.push("c" * 40, self.a, stamp(-1))
        self.assertEqual(len(self.state["states"]), 3)
        self.assertEqual(self.state["states"][0]["fingerprint"], self.state["states"][2]["fingerprint"])

    def test_pending_operation_blocks_another_transition_and_requires_exact_target(self):
        self.push("b" * 40, self.b, stamp(-1))
        self.begin("UNDO", "op1", "a" * 40, self.a, stamp(-1))
        with self.assertRaisesRegex(ValueError, "already pending"):
            begin_move(self.state, "UNDO", "op2", 8, "a" * 40,
                       fingerprint_records(self.b), fingerprint_records(self.a), now=stamp(-1))
        with self.assertRaisesRegex(ValueError, "does not match"):
            complete_move(self.state, fingerprint_records(self.c), "c" * 40, now=stamp(-1))

    def test_cancel_requires_original_source_state(self):
        self.push("b" * 40, self.b, stamp(-1))
        self.begin("UNDO", "op1", "a" * 40, self.a, stamp(-1))
        with self.assertRaisesRegex(ValueError, "not at the original"):
            cancel_pending(self.state, fingerprint_records(self.a), now=stamp(-1))
        self.state = cancel_pending(self.state, fingerprint_records(self.b), now=stamp(-1))
        self.assertIsNone(self.state["pending"])

    def test_90_day_pruning_keeps_current_and_recent_states_only(self):
        self.push("b" * 40, self.b, stamp(100))
        self.push("c" * 40, self.c, stamp(2))
        self.state = prune_state(self.state, now=stamp())
        self.assertEqual(len(self.state["states"]), 2)
        self.assertEqual(self.state["cursor"], 1)
        validate_state(self.state)

    def test_failed_apply_reconciliation_cancels_only_when_source_is_unchanged(self):
        self.push("b" * 40, self.b, stamp(-1))
        self.begin("UNDO", "op1", "a" * 40, self.a, stamp(-1))
        self.state, outcome = reconcile_pending(self.state, fingerprint_records(self.b), now=stamp(-1))
        self.assertEqual(outcome, "SOURCE_UNCHANGED_RETRY_ALLOWED")
        self.assertIsNone(self.state["pending"])

    def test_failed_apply_reconciliation_keeps_target_pending_until_push(self):
        self.push("b" * 40, self.b, stamp(-1))
        self.begin("UNDO", "op1", "a" * 40, self.a, stamp(-1))
        self.state, outcome = reconcile_pending(self.state, fingerprint_records(self.a), now=stamp(-1))
        self.assertEqual(outcome, "TARGET_APPLIED_AWAITING_PUSH")
        self.assertIsNotNone(self.state["pending"])
        self.assertEqual(self.state["pending"]["reconciliation"], "TARGET_APPLIED_AWAITING_PUSH")
        with self.assertRaisesRegex(ValueError, "already pending"):
            begin_move(self.state, "UNDO", "op2", 8, "a" * 40,
                       fingerprint_records(self.a), fingerprint_records(self.b), now=stamp(-1))

    def test_failed_apply_reconciliation_blocks_third_live_state(self):
        self.push("b" * 40, self.b, stamp(-1))
        self.begin("UNDO", "op1", "a" * 40, self.a, stamp(-1))
        self.state, outcome = reconcile_pending(self.state, fingerprint_records(self.c), now=stamp(-1))
        self.assertEqual(outcome, "PARTIAL_STATE_BLOCKED")
        self.assertIsNotNone(self.state["pending"])
        self.assertEqual(self.state["pending"]["reconciliation"], "PARTIAL_STATE_BLOCKED")
        with self.assertRaisesRegex(ValueError, "does not match"):
            complete_move(self.state, fingerprint_records(self.c), "d" * 40, now=stamp(-1))

    def test_original_commit_sha_is_preserved_after_undo_commit(self):
        self.push("b" * 40, self.b, stamp(-1))
        self.begin("UNDO", "op1", "a" * 40, self.a, stamp(-1))
        self.finish(self.a, "c" * 40, stamp(-1))
        self.assertEqual(self.state["states"][0]["commit_sha"], "a" * 40)
        self.assertEqual(self.state["states"][0]["latest_commit_sha"], "c" * 40)



class IntegrationGuardrailTests(unittest.TestCase):
    def test_mime_change_is_a_delete_and_create_replacement(self):
        old = {"asset.txt": {"sha256": "a" * 64, "size": 1, "mime_type": "text/plain", "bytes": b"x"}}
        new = {"asset.txt": {"sha256": "a" * 64, "size": 1, "mime_type": "application/octet-stream", "bytes": b"x"}}
        creates, deletes = rollback_plan_core.diff_files(old, new)
        self.assertEqual([x["path"] for x in deletes], ["asset.txt"])
        self.assertEqual([x["path"] for x in creates], ["asset.txt"])
        self.assertEqual(creates[0]["mime_type"], "application/octet-stream")

    def test_service_drive_transactions_share_a_serialized_queue(self):
        root = pathlib.Path(__file__).resolve().parents[3]
        names = (
            ".github/workflows/rollback.yml",
            ".github/workflows/drive-sync.yml",
            ".github/workflows/rollback-approve-comment.yml",
            ".github/workflows/undo-redo-maintenance.yml",
        )
        for name in names:
            text = (root / name).read_text(encoding="utf-8")
            with self.subTest(workflow=name):
                self.assertIn("group: undo-redo-${{ github.repository }}-drive-transaction", text)
                self.assertIn("queue: max", text)
        callback = (root / ".github/workflows/service-bridge-callback.yml").read_text(encoding="utf-8")
        self.assertIn("group: undo-redo-${{ github.repository }}-drive-transaction", callback)
        self.assertIn("queue: max", callback)
        self.assertIn("mdm.rollback.failed' && github.event.client_payload.mode == 'APPLY'", callback)
        self.assertIn("reconcile-failed", callback)
        self.assertIn("steps.drive_auth.outputs.access_token", callback)
        self.assertNotIn("group: motivation-profile-undo-redo-transaction", callback)


    def test_engine_and_workflows_are_service_neutral(self):
        root = pathlib.Path(__file__).resolve().parents[3]
        generic_files = (
            ".github/scripts/undo_redo.py",
            ".github/scripts/undo_redo_core.py",
            ".github/scripts/rollback_plan.py",
            ".github/scripts/rollback_plan_core.py",
            ".github/scripts/rollback_ui.py",
            ".github/scripts/service_bridge_dispatch.py",
            ".github/scripts/service_bridge_verify.py",
            ".github/scripts/service_bridge_callback.js",
            ".github/workflows/rollback.yml",
            ".github/workflows/drive-sync.yml",
            ".github/workflows/rollback-approve-comment.yml",
            ".github/workflows/service-bridge-callback.yml",
            ".github/workflows/undo-redo-maintenance.yml",
            ".github/ISSUE_TEMPLATE/undo.yml",
            ".github/ISSUE_TEMPLATE/redo.yml",
        )
        forbidden = ("motivation-profile", "Motivation Profile", "1FzlUbNwPBm2ekikDmfgmio42Q_3fLulP")
        for relative in generic_files:
            content = (root / relative).read_text(encoding="utf-8")
            with self.subTest(path=relative):
                for value in forbidden:
                    self.assertNotIn(value, content)

    def test_local_engine_files_match_the_canonical_shared_engine_lock(self):
        root = pathlib.Path(__file__).resolve().parents[3]
        lock = json.loads((root / ".github/undo-redo-engine-lock.json").read_text(encoding="utf-8"))
        self.assertEqual(lock["canonical_repository"], "dreamer7607/master-drive-manager")
        self.assertEqual(lock["engine_version"], "1.0.10")
        for item in lock["files"]:
            raw = (root / item["service_path"]).read_bytes()
            with self.subTest(path=item["service_path"]):
                self.assertEqual(len(raw), item["bytes"])
                import hashlib
                self.assertEqual(hashlib.sha256(raw).hexdigest(), item["sha256"])

    def test_history_retention_is_ninety_days(self):
        self.assertEqual(RETENTION_DAYS, 90)


if __name__ == "__main__":
    unittest.main()
