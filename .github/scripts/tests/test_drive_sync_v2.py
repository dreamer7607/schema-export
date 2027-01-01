import contextlib
import hashlib
import io
import importlib.util
import json
import pathlib
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "drive_sync_v2.py"
SPEC = importlib.util.spec_from_file_location("drive_sync_v2", SCRIPT)
engine = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(engine)


def md5(data):
    return hashlib.md5(data, usedforsecurity=False).hexdigest()


def sha(data):
    return hashlib.sha256(data).hexdigest()


class IncrementalDecisionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = pathlib.Path(self.temp.name) / "sample.txt"
        self.content = b"stable source content\n"
        self.path.write_bytes(self.content)

    def tearDown(self):
        self.temp.cleanup()

    def test_v1_bootstrap_md5_match_skips_download(self):
        meta = {"id": "drive-1", "size": len(self.content), "md5_checksum": md5(self.content)}
        self.assertFalse(engine.should_download(meta, {}, 1, self.path, True))

    def test_v1_bootstrap_md5_mismatch_downloads_candidate(self):
        meta = {"id": "drive-1", "size": len(self.content), "md5_checksum": md5(b"changed")}
        self.assertTrue(engine.should_download(meta, {}, 1, self.path, True))

    def test_new_file_requires_download(self):
        target = pathlib.Path(self.temp.name) / "new.txt"
        meta = {"id": "drive-2", "size": 4, "md5_checksum": md5(b"new!")}
        self.assertTrue(engine.should_download(meta, None, 2, target, False))

    def test_v2_matching_md5_and_size_skips_download(self):
        record = {
            "drive_file_id": "drive-1", "size": len(self.content),
            "md5_checksum": md5(self.content), "sha256": sha(self.content)
        }
        meta = {"id": "drive-1", "size": len(self.content), "md5_checksum": md5(self.content)}
        self.assertFalse(engine.should_download(meta, record, 2, self.path, True))

    def test_v2_changed_md5_downloads_candidate(self):
        record = {
            "drive_file_id": "drive-1", "size": len(self.content),
            "md5_checksum": md5(self.content), "sha256": sha(self.content)
        }
        meta = {"id": "drive-1", "size": 7, "md5_checksum": md5(b"changed")}
        self.assertTrue(engine.should_download(meta, record, 2, self.path, True))

    def test_v2_no_md5_same_metadata_skips_download(self):
        record = {
            "drive_file_id": "drive-1", "size": len(self.content),
            "md5_checksum": None, "version": "8",
            "modified_time": "2026-12-26T10:00:00Z", "sha256": sha(self.content)
        }
        meta = {
            "id": "drive-1", "size": len(self.content), "md5_checksum": None,
            "version": "8", "modified_time": "2026-12-26T10:00:00Z"
        }
        self.assertFalse(engine.should_download(meta, record, 2, self.path, True))

    def test_v2_no_md5_metadata_change_downloads_candidate(self):
        record = {
            "drive_file_id": "drive-1", "size": len(self.content),
            "md5_checksum": None, "version": "8",
            "modified_time": "2026-12-26T10:00:00Z", "sha256": sha(self.content)
        }
        meta = {
            "id": "drive-1", "size": len(self.content), "md5_checksum": None,
            "version": "9", "modified_time": "2026-12-26T10:01:00Z"
        }
        self.assertTrue(engine.should_download(meta, record, 2, self.path, True))

    def test_v2_github_drift_fails_closed(self):
        record = {
            "drive_file_id": "drive-1", "size": len(self.content),
            "md5_checksum": md5(self.content), "sha256": sha(b"different")
        }
        meta = {"id": "drive-1", "size": len(self.content), "md5_checksum": md5(self.content)}
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                engine.should_download(meta, record, 2, self.path, True)


class SafetyTests(unittest.TestCase):
    def test_unsafe_paths_rejected(self):
        for path in ("../secret", "/absolute", "a/../b", "a//b", "a/", ".", "a\\b", ".github/workflows/x.yml", ".git/config", "src/.github/x"):
            self.assertFalse(engine.safe_path(path), path)
        self.assertTrue(engine.safe_path("dev/test.html"))

    def test_approved_paths_sorted_and_validated(self):
        self.assertEqual(engine.parse_paths("b.txt;a.txt"), ["a.txt", "b.txt"])
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                engine.parse_paths("a.txt;a.txt")
            with self.assertRaises(SystemExit):
                engine.parse_paths("../bad")

    def test_manifest_record_v2_has_hashes(self):
        meta = {
            "id": "drive-1", "mime_type": "text/plain", "size": 3,
            "md5_checksum": md5(b"abc"), "modified_time": "ignored", "version": "4"
        }
        record = engine.record_for(meta, sha(b"abc"))
        self.assertEqual(record["sha256"], sha(b"abc"))
        self.assertEqual(record["md5_checksum"], md5(b"abc"))
        self.assertNotIn("modified_time", record)

    def test_manifest_no_md5_retains_fallback_metadata(self):
        meta = {
            "id": "drive-1", "mime_type": "application/octet-stream", "size": 3,
            "md5_checksum": None, "modified_time": "2026-12-26T10:00:00Z", "version": "4"
        }
        record = engine.record_for(meta, sha(b"abc"))
        self.assertEqual(record["modified_time"], meta["modified_time"])
        self.assertEqual(record["version"], "4")

    def test_control_config_is_service_specific(self):
        issue_number, workflow_path = engine.get_control_config({
            "CONTROL_ISSUE_NUMBER": "2",
            "CONTROL_WORKFLOW_PATH": ".github/workflows/test-sync.yml"
        })
        self.assertEqual(issue_number, 2)
        self.assertEqual(workflow_path, ".github/workflows/test-sync.yml")

    def test_service_specific_exclusion_overrides_preserve_legacy_rules(self):
        default_dirs, default_patterns = engine.get_exclusions({})
        self.assertIn("log_data", default_dirs)
        self.assertIn("config.yaml", default_patterns)
        economy_dirs, economy_patterns = engine.get_exclusions({
            "EXCLUDE_LOG_DATA": "false",
            "EXCLUDE_CONFIG_YAML": "false"
        })
        self.assertNotIn("log_data", economy_dirs)
        self.assertNotIn("config.yaml", economy_patterns)

    def test_fingerprint_is_order_independent(self):
        a = {"a.txt": {"sha256": sha(b"a")}, "b.txt": {"sha256": sha(b"b")}}
        b = {"b.txt": {"sha256": sha(b"b")}, "a.txt": {"sha256": sha(b"a")}}
        self.assertEqual(engine.content_fingerprint(a), engine.content_fingerprint(b))


class ApprovalValidationTests(unittest.TestCase):
    def make_fields(self, **overrides):
        fields = {
            "APPROVED_ADD": "new.txt",
            "APPROVED_MODIFY": "changed.txt",
            "APPROVED_DELETE": "gone.txt",
            "APPROVED_MANIFEST": "true",
            "CONFIRM_PUSH": "true"
        }
        fields.update(overrides)
        return fields

    def test_exact_preview_lists_pass_without_delete_boolean(self):
        fields = self.make_fields()
        self.assertIsNone(engine.validate_approved_changes(
            fields, ["new.txt"], ["changed.txt"], ["gone.txt"], True
        ))

    def test_exact_multiple_delete_paths_pass(self):
        fields = self.make_fields(APPROVED_DELETE="gone-a.txt;gone-b.txt")
        self.assertIsNone(engine.validate_approved_changes(
            fields, ["new.txt"], ["changed.txt"], ["gone-a.txt", "gone-b.txt"], True
        ))

    def test_missing_approved_delete_path_fails(self):
        fields = self.make_fields(APPROVED_DELETE="")
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                engine.validate_approved_changes(fields, ["new.txt"], ["changed.txt"], ["gone.txt"], True)

    def test_unexpected_approved_delete_path_fails(self):
        fields = self.make_fields(APPROVED_DELETE="other.txt")
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                engine.validate_approved_changes(fields, ["new.txt"], ["changed.txt"], ["gone.txt"], True)

    def test_delete_list_must_match_even_when_preview_has_no_deletions(self):
        fields = self.make_fields(APPROVED_DELETE="gone.txt")
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                engine.validate_approved_changes(fields, ["new.txt"], ["changed.txt"], [], True)

    def test_push_approval_is_required_separately(self):
        self.assertIsNone(engine.validate_push_approval(self.make_fields(CONFIRM_PUSH="true")))
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                engine.validate_push_approval(self.make_fields(CONFIRM_PUSH="false"))

    def test_manifest_mismatch_fails(self):
        fields = self.make_fields(APPROVED_MANIFEST="false")
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                engine.validate_approved_changes(fields, ["new.txt"], ["changed.txt"], ["gone.txt"], True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
