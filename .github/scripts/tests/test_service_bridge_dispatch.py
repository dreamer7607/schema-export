import importlib.util
import json
import os
import pathlib
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "service_bridge_dispatch.py"
spec = importlib.util.spec_from_file_location("service_bridge_dispatch", SCRIPT)
dispatch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dispatch)


class ServiceBridgeDispatchTests(unittest.TestCase):
    def test_state_block_parses_exact_fields(self):
        body = "start\n" + dispatch.BEGIN + "\nSERVICE_BRIDGE_STATUS=PREVIEW_READY\nSERVICE_BRIDGE_BATCH_1_PLAN_HASH=" + "a" * 64 + "\n" + dispatch.END + "\nend"
        fields = dispatch.state_fields(body)
        self.assertEqual(fields["SERVICE_BRIDGE_STATUS"], "PREVIEW_READY")
        self.assertEqual(fields["SERVICE_BRIDGE_BATCH_1_PLAN_HASH"], "a" * 64)

    def test_state_block_rejects_duplicate_markers(self):
        with self.assertRaises(ValueError):
            dispatch.state_fields(dispatch.BEGIN + "\n" + dispatch.END + "\n" + dispatch.BEGIN)

    def test_preview_dispatch_is_one_event_for_all_batches(self):
        event = {"action": "opened", "sender": {"login": dispatch.OWNER},
                 "issue": {"number": 12, "title": "[ROLLBACK PLAN] test", "user": {"login": dispatch.OWNER}},
                 "repository": {"full_name": dispatch.REPO}}
        plan = {"status": "PREVIEW_ONLY", "repository": dispatch.REPO, "branch": "main",
                "request_id": "123e4567-e89b-42d3-a456-426614174000", "target_commit": "b" * 40,
                "current_head": "c" * 40, "drive_folder_id": dispatch.SERVICE_CONFIG["drive_folder_id"],
                "batches": [{"batch_number": 1}, {"batch_number": 2}]}
        with tempfile.TemporaryDirectory() as directory:
            event_path = pathlib.Path(directory) / "event.json"
            plan_path = pathlib.Path(directory) / "rollback_plan.json"
            event_path.write_text(json.dumps(event))
            plan_path.write_text(json.dumps(plan))
            env = {"GITHUB_EVENT_PATH": str(event_path), "GITHUB_REPOSITORY": dispatch.REPO,
                   "GITHUB_REF": "refs/heads/main", "ROLLBACK_PLAN_PATH": str(plan_path),
                   "PLAN_ARTIFACT_ID": "99", "PLAN_ARTIFACT_DIGEST": "a" * 64,
                   "GITHUB_RUN_ID": "345", "GH_APP_TOKEN": "masked-test-token"}
            sent = []
            with patch.dict(os.environ, env), patch.object(dispatch, "api_dispatch", side_effect=sent.append):
                dispatch.preview()
            self.assertEqual(len(sent), 1)
            self.assertEqual(sent[0]["plan"]["batch_numbers"], [1, 2])
            self.assertTrue(sent[0]["artifact"]["digest"].startswith("sha256:"))


    def test_apply_dispatch_includes_repository_name_required_by_mdm(self):
        plan_hash = "a" * 64
        request_id = "123e4567-e89b-42d3-a456-426614174000"
        folder_id = dispatch.SERVICE_CONFIG["drive_folder_id"]
        state = (
            dispatch.BEGIN + "\n"
            "SERVICE_BRIDGE_STATUS=PREVIEW_READY\n"
            "SERVICE_BRIDGE_REQUEST_ID=" + request_id + "\n"
            "SERVICE_BRIDGE_ARTIFACT_ID=99\n"
            "SERVICE_BRIDGE_ARTIFACT_DIGEST=sha256:" + "b" * 64 + "\n"
            "SERVICE_BRIDGE_RUN_ID=345\n"
            "SERVICE_BRIDGE_TARGET_COMMIT=" + "c" * 40 + "\n"
            "SERVICE_BRIDGE_FOLDER_ID=" + folder_id + "\n"
            "SERVICE_BRIDGE_EXPECTED_HEAD=" + "d" * 40 + "\n"
            "SERVICE_BRIDGE_BATCH_1_STATUS=PREVIEW_READY\n"
            "SERVICE_BRIDGE_BATCH_1_PLAN_HASH=" + plan_hash + "\n"
            + dispatch.END
        )
        previous_body = "TARGET_COMMIT=" + "c" * 40 + "\n" + state
        current_body = (
            previous_body + "\n"
            "SERVICE_BRIDGE_APPROVE_BATCH=1\n"
            "SERVICE_BRIDGE_APPROVED_PLAN_HASH=" + plan_hash + "\n"
            "SERVICE_BRIDGE_CONFIRM=APPLY " + folder_id + " " + plan_hash[:12] + "\n"
        )
        event = {
            "action": "edited",
            "sender": {"login": dispatch.OWNER},
            "changes": {"body": {"from": previous_body}},
            "issue": {"number": 24, "title": "[ROLLBACK PLAN] test",
                      "user": {"login": dispatch.OWNER}, "body": current_body},
            "repository": {"full_name": dispatch.REPO},
        }
        with tempfile.TemporaryDirectory() as directory:
            event_path = pathlib.Path(directory) / "event.json"
            event_path.write_text(json.dumps(event))
            env = {"GITHUB_EVENT_PATH": str(event_path), "GITHUB_REPOSITORY": dispatch.REPO,
                   "GITHUB_REF": "refs/heads/main", "GH_APP_TOKEN": "masked-test-token"}
            sent = []
            preview_fields = dispatch.parse_fields(state)
            with patch.dict(os.environ, env), patch.object(dispatch, "api_dispatch", side_effect=sent.append), patch.object(dispatch, "state_fields", side_effect=[preview_fields, preview_fields]):
                dispatch.apply()
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0]["source"]["repository"], dispatch.REPO)
        self.assertEqual(sent[0]["source"]["repository_name"], dispatch.REPO.split("/", 1)[1])


if __name__ == "__main__":
    unittest.main()
