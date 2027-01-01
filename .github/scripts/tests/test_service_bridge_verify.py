import importlib.util
import hashlib
import os
import pathlib
import sys
import types
import unittest
from unittest.mock import patch

stub = types.SimpleNamespace(API="https://www.googleapis.com/drive/v3/files", TOKEN="test-token",
                              collect_files=lambda: {}, request_bytes=lambda *a, **k: b"payload")
sys.modules["drive_sync_v2"] = stub
SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "service_bridge_verify.py"
spec = importlib.util.spec_from_file_location("service_bridge_verify", SCRIPT)
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)


class ServiceBridgeVerifyTests(unittest.TestCase):
    def test_preview_checks_exact_delete_sha(self):
        batch = {"preview_request": {"folder_id": "folder", "target_commit": "a" * 40,
                 "create_files": [], "delete_files": [{"path": "test1.txt", "expected_sha256": "b" * 64}]}}
        payload = {"result": {"ok": True, "data": {"mode": "PREVIEW_ONLY", "folder_id": "folder",
                   "target_commit": "a" * 40, "batch_plan_hash": "c" * 64, "create": [],
                   "delete": [{"path": "test1.txt", "actual_sha256": "b" * 64}]}}}
        result = verify.verify_preview(payload, batch)
        self.assertEqual(result["status"], "PREVIEW_READY")
        self.assertEqual(result["delete_count"], 1)

    def test_preview_all_batches_are_verified_in_one_callback(self):
        plan = {"batches": [
            {"preview_request": {"folder_id": "folder", "target_commit": "a" * 40,
             "create_files": [], "delete_files": [{"path": "one.txt", "expected_sha256": "b" * 64}]}},
            {"preview_request": {"folder_id": "folder", "target_commit": "a" * 40,
             "create_files": [], "delete_files": [{"path": "two.txt", "expected_sha256": "d" * 64}]}}
        ]}
        payload = {"plan": {"batch_numbers": [1, 2]}, "result": {"ok": True, "data": {"batches": [
            {"batch_number": 1, "result": {"mode": "PREVIEW_ONLY", "folder_id": "folder", "target_commit": "a" * 40,
             "batch_plan_hash": "c" * 64, "create": [], "delete": [{"path": "one.txt", "actual_sha256": "b" * 64}]}},
            {"batch_number": 2, "result": {"mode": "PREVIEW_ONLY", "folder_id": "folder", "target_commit": "a" * 40,
             "batch_plan_hash": "e" * 64, "create": [], "delete": [{"path": "two.txt", "actual_sha256": "d" * 64}]}}
        ]}}}
        result = verify.verify_preview_all(payload, plan)
        self.assertEqual(result["status"], "PREVIEW_READY")
        self.assertEqual(sorted(result["batches"].keys()), ["1", "2"])

    def test_preview_rejects_changed_delete_sha(self):
        batch = {"preview_request": {"folder_id": "folder", "target_commit": "a" * 40,
                 "create_files": [], "delete_files": [{"path": "test1.txt", "expected_sha256": "b" * 64}]}}
        payload = {"result": {"ok": True, "data": {"mode": "PREVIEW_ONLY", "folder_id": "folder",
                   "target_commit": "a" * 40, "batch_plan_hash": "c" * 64, "create": [],
                   "delete": [{"path": "test1.txt", "actual_sha256": "d" * 64}]}}}
        with self.assertRaises(ValueError):
            verify.verify_preview(payload, batch)

    def test_apply_verifies_file_hash_and_delete_absence(self):
        raw = b"payload"
        digest = hashlib.sha256(raw).hexdigest()
        stub.collect_files = lambda: {"created.txt": {"id": "file-id", "mime_type": "text/plain"}}
        stub.request_bytes = lambda *a, **k: raw
        batch = {"apply_request_template": {"folder_id": "folder", "target_commit": "a" * 40,
                 "create_files": [{"path": "created.txt", "sha256": digest, "size": len(raw), "mime_type": "text/plain"}],
                 "delete_files": [{"path": "deleted.txt", "expected_sha256": "b" * 64}]}}
        payload = {"result": {"ok": True, "data": {"mode": "EXECUTED", "folder_id": "folder",
                   "target_commit": "a" * 40, "approved_plan_hash": "c" * 64, "batch_plan_hash": "c" * 64,
                   "completed": [{"action": "CREATE", "path": "created.txt"}, {"action": "DELETE", "path": "deleted.txt"}],
                   "skipped": []}}}
        with patch.dict(os.environ, {"APPROVED_PLAN_HASH": "c" * 64}):
            result = verify.verify_drive_batch(payload, batch)
        self.assertEqual(result["status"], "APPLY_VERIFIED")
        self.assertEqual(result["verified_create"], ["created.txt"])
        self.assertEqual(result["verified_delete"], ["deleted.txt"])

    def test_apply_rejects_mime_type_mismatch(self):
        raw = b"payload"
        digest = hashlib.sha256(raw).hexdigest()
        stub.collect_files = lambda: {"created.txt": {"id": "file-id", "mime_type": "application/octet-stream"}}
        stub.request_bytes = lambda *a, **k: raw
        batch = {"apply_request_template": {"folder_id": "folder", "target_commit": "a" * 40,
                 "create_files": [{"path": "created.txt", "sha256": digest, "size": len(raw), "mime_type": "text/plain"}],
                 "delete_files": []}}
        payload = {"result": {"ok": True, "data": {"mode": "EXECUTED", "folder_id": "folder",
                   "target_commit": "a" * 40, "approved_plan_hash": "c" * 64, "batch_plan_hash": "c" * 64,
                   "completed": [{"action": "CREATE", "path": "created.txt"}], "skipped": []}}}
        with patch.dict(os.environ, {"APPROVED_PLAN_HASH": "c" * 64}):
            with self.assertRaisesRegex(ValueError, "MIME mismatch"):
                verify.verify_drive_batch(payload, batch)

    def test_apply_fails_if_delete_path_remains(self):
        stub.collect_files = lambda: {"deleted.txt": {"id": "still-here"}}
        batch = {"apply_request_template": {"folder_id": "folder", "target_commit": "a" * 40,
                 "create_files": [], "delete_files": [{"path": "deleted.txt", "expected_sha256": "b" * 64}]}}
        payload = {"result": {"ok": True, "data": {"mode": "EXECUTED", "folder_id": "folder",
                   "target_commit": "a" * 40, "approved_plan_hash": "c" * 64, "batch_plan_hash": "c" * 64,
                   "completed": [{"action": "DELETE", "path": "deleted.txt"}], "skipped": []}}}
        with patch.dict(os.environ, {"APPROVED_PLAN_HASH": "c" * 64}):
            with self.assertRaises(ValueError):
                verify.verify_drive_batch(payload, batch)


    def test_replacement_requires_new_verified_file_and_ordered_actions(self):
        raw = b"replacement"
        digest = hashlib.sha256(raw).hexdigest()
        batch = {"apply_request_template": {
            "folder_id": "folder", "target_commit": "a" * 40,
            "create_files": [{"path": "both.txt", "sha256": digest, "size": len(raw), "mime_type": "text/plain"}],
            "delete_files": [{"path": "both.txt", "expected_sha256": "b" * 64}]}}
        delete = {"action": "DELETE", "path": "both.txt", "file_id": "old"}
        create = {"action": "CREATE", "path": "both.txt", "file_id": "new"}
        data = {"mode": "EXECUTED", "folder_id": "folder", "target_commit": "a" * 40,
                "approved_plan_hash": "c" * 64, "batch_plan_hash": "c" * 64, "skipped": []}
        payload = {"result": {"ok": True, "data": data}}
        with patch.dict(os.environ, {"APPROVED_PLAN_HASH": "c" * 64}), \
                patch.object(stub, "collect_files", return_value={"both.txt": {"id": "new", "mime_type": "text/plain"}}), \
                patch.object(stub, "request_bytes", return_value=raw) as read:
            data["completed"] = [delete, create]
            verified = verify.verify_drive_batch(payload, batch)
            self.assertEqual(verified["verified_replace"], ["both.txt"])
            self.assertEqual(verified["verified_delete"], [])
            for actions in ([create], [create, delete], [dict(delete, file_id="new"), create],
                            [delete, dict(create, file_id="wrong")]):
                data["completed"] = actions
                with self.assertRaises(ValueError):
                    verify.verify_drive_batch(payload, batch)
            data["completed"] = [delete, create]
            read.return_value = b"wrong"
            with self.assertRaises(ValueError):
                verify.verify_drive_batch(payload, batch)


if __name__ == "__main__":
    unittest.main()
