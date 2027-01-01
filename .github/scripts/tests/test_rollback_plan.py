import contextlib
import hashlib
import io
import importlib.util
import json
import os
import pathlib
import subprocess
import tempfile
import types
import unittest
from unittest import mock

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "rollback_plan.py"
SPEC = importlib.util.spec_from_file_location("rollback_plan", SCRIPT)
planner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(planner)


class StatefulPlannerHandoffTests(unittest.TestCase):
    def test_stateful_undo_uses_explicit_prepare_outputs_not_stale_event_body(self):
        fields = {"UNDO_REDO_ACTION": "UNDO", "TARGET_COMMIT": "UNDO_REDO"}
        prepared = {
            "UNDO_REDO_PREPARED_ACTION": "UNDO",
            "UNDO_REDO_PREPARED_TARGET_COMMIT": "a" * 40,
            "UNDO_REDO_PREPARED_EXPECTED_HEAD": "b" * 40,
            "UNDO_REDO_PREPARED_OPERATION_ID": "c" * 32,
            "UNDO_REDO_PREPARED_SOURCE_FINGERPRINT": "d" * 64,
            "UNDO_REDO_PREPARED_TARGET_FINGERPRINT": "e" * 64,
            "UNDO_REDO_PREPARED_STATE_ISSUE_NUMBER": "26",
        }
        resolved = planner.apply_prepared_undo_redo_fields(fields, prepared)
        self.assertEqual(resolved["TARGET_COMMIT"], "a" * 40)
        self.assertEqual(resolved["EXPECTED_HEAD"], "b" * 40)
        self.assertEqual(resolved["UNDO_REDO_OPERATION_ID"], "c" * 32)
        self.assertEqual(resolved["UNDO_REDO_SOURCE_FINGERPRINT"], "d" * 64)
        self.assertEqual(resolved["UNDO_REDO_TARGET_FINGERPRINT"], "e" * 64)
        self.assertEqual(resolved["UNDO_REDO_STATE_ISSUE_NUMBER"], "26")

    def test_stateful_planner_handoff_fails_closed_on_missing_or_invalid_outputs(self):
        fields = {"UNDO_REDO_ACTION": "UNDO", "TARGET_COMMIT": "UNDO_REDO"}
        missing_stderr = io.StringIO()
        with contextlib.redirect_stderr(missing_stderr):
            with self.assertRaises(SystemExit) as missing:
                planner.apply_prepared_undo_redo_fields(fields, {"UNDO_REDO_PREPARED_ACTION": "UNDO"})
        self.assertEqual(missing.exception.code, 1)
        self.assertIn("Stateful Undo/Redo planner handoff outputs are missing.", missing_stderr.getvalue())

        prepared = {
            "UNDO_REDO_PREPARED_ACTION": "UNDO",
            "UNDO_REDO_PREPARED_TARGET_COMMIT": "UNDO_REDO",
            "UNDO_REDO_PREPARED_EXPECTED_HEAD": "b" * 40,
            "UNDO_REDO_PREPARED_OPERATION_ID": "c" * 32,
            "UNDO_REDO_PREPARED_SOURCE_FINGERPRINT": "d" * 64,
            "UNDO_REDO_PREPARED_TARGET_FINGERPRINT": "e" * 64,
            "UNDO_REDO_PREPARED_STATE_ISSUE_NUMBER": "26",
        }
        invalid_stderr = io.StringIO()
        with contextlib.redirect_stderr(invalid_stderr):
            with self.assertRaises(SystemExit) as invalid:
                planner.apply_prepared_undo_redo_fields(fields, prepared)
        self.assertEqual(invalid.exception.code, 1)
        self.assertIn("Stateful Undo/Redo prepared target commit is invalid.", invalid_stderr.getvalue())


class PathSafetyTests(unittest.TestCase):
    def test_safe_paths(self):
        self.assertTrue(planner.safe_path("test.txt"))
        self.assertTrue(planner.safe_path("src/module.py"))
        for path in ("", "../x", "/x", "a/../b", "a//b", "a\\b", ".github/workflows/x.yml", ".git/config", ".drive-sync-manifest.json"):
            self.assertFalse(planner.safe_path(path), path)

    def test_path_list_rejects_duplicates_and_unsafe(self):
        self.assertEqual(planner.parse_paths("b.txt;a.txt"), ["a.txt", "b.txt"])
        # These invalid-input cases intentionally raise SystemExit. Capture the
        # expected diagnostic so CI logs contain no misleading ERROR output.
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                planner.parse_paths("a.txt;a.txt")
            with self.assertRaises(SystemExit):
                planner.parse_paths("../bad")


class TreeDiffTests(unittest.TestCase):
    def test_add_delete_modify_and_noop(self):
        current = {
            "test.txt": {"sha256": "a" * 64, "size": 1, "mime_type": "text/plain", "bytes": b"a"},
            "remove.txt": {"sha256": "b" * 64, "size": 1, "mime_type": "text/plain", "bytes": b"b"},
            "change.txt": {"sha256": "c" * 64, "size": 1, "mime_type": "text/plain", "bytes": b"c"},
            "same.txt": {"sha256": "d" * 64, "size": 1, "mime_type": "text/plain", "bytes": b"d"},
        }
        target = {
            "test.txt": {"sha256": "a" * 64, "size": 1, "mime_type": "text/plain", "bytes": b"a"},
            "add.txt": {"sha256": "e" * 64, "size": 1, "mime_type": "text/plain", "bytes": b"e"},
            "change.txt": {"sha256": "f" * 64, "size": 1, "mime_type": "text/plain", "bytes": b"f"},
            "same.txt": {"sha256": "d" * 64, "size": 1, "mime_type": "text/plain", "bytes": b"d"},
        }
        creates, deletes = planner.diff_files(current, target)
        self.assertEqual({x["path"] for x in creates}, {"add.txt", "change.txt"})
        self.assertEqual({x["path"] for x in deletes}, {"remove.txt", "change.txt"})
        change = next(x for x in creates if x["path"] == "change.txt")
        self.assertEqual(change["content_base64"], "Zg==")

    def test_test_txt_is_noop_when_same_in_target(self):
        data = b"MDM file creation test\n"
        digest = planner.hashlib.sha256(data).hexdigest()
        current = {"test.txt": {"sha256": digest, "size": len(data), "mime_type": "text/plain", "bytes": data}}
        target = {"test.txt": {"sha256": digest, "size": len(data), "mime_type": "text/plain", "bytes": data}}
        creates, deletes = planner.diff_files(current, target)
        self.assertEqual(creates, [])
        self.assertEqual(deletes, [])


class BatchTests(unittest.TestCase):
    def test_ten_deletes_fit_one_batch(self):
        deletes = [{"path": f"test{i}.txt", "expected_sha256": f"{i:064x}"} for i in range(1, 11)]
        batches = planner.make_batches([], deletes, "folder1234567890", "Motivation Profile", "Motivation Profile", "a" * 40)
        self.assertEqual(len(batches), 1)
        self.assertEqual(batches[0]["path_count"], 10)
        self.assertEqual(batches[0]["delete_count"], 10)
        self.assertEqual(batches[0]["create_count"], 0)

    def test_same_path_replace_counts_once(self):
        data = b"new"
        creates = [{"path": "replace.txt", "sha256": planner.hashlib.sha256(data).hexdigest(), "size": len(data), "mime_type": "text/plain", "content_base64": "bmV3"}]
        deletes = [{"path": "replace.txt", "expected_sha256": "a" * 64}]
        batches = planner.make_batches(creates, deletes, "folder1234567890", "Motivation Profile", "Motivation Profile", "a" * 40)
        self.assertEqual(len(batches), 1)
        self.assertEqual(batches[0]["path_count"], 1)
        self.assertEqual(batches[0]["create_count"], 1)
        self.assertEqual(batches[0]["delete_count"], 1)

    def test_batches_split_at_ten_unique_paths(self):
        deletes = [{"path": f"file{i:02}.txt", "expected_sha256": f"{i:064x}"} for i in range(11)]
        batches = planner.make_batches([], deletes, "folder1234567890", "Motivation Profile", "Motivation Profile", "a" * 40)
        self.assertEqual([x["path_count"] for x in batches], [10, 1])

    def test_preview_has_no_file_bytes_apply_has_bytes(self):
        data = b"hello"
        creates = [{"path": "hello.txt", "sha256": planner.hashlib.sha256(data).hexdigest(), "size": len(data), "mime_type": "text/plain", "content_base64": "aGVsbG8="}]
        batches = planner.make_batches(creates, [], "folder1234567890", "Motivation Profile", "Motivation Profile", "a" * 40)
        self.assertNotIn("content_base64", batches[0]["preview_request"]["create_files"][0])
        self.assertEqual(batches[0]["apply_request_template"]["create_files"][0]["content_base64"], "aGVsbG8=")


class ManifestIntegrationTests(unittest.TestCase):
    def test_old_commit_with_test_txt_only_plans_ten_deletes_and_keeps_test_txt(self):
        old_cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                subprocess.run(["git", "init", "-q"], check=True)
                subprocess.run(["git", "config", "user.email", "rollback-test@example.invalid"], check=True)
                subprocess.run(["git", "config", "user.name", "Rollback Test"], check=True)

                def write_commit(file_map, message):
                    records = {}
                    for path, data in file_map.items():
                        target = pathlib.Path(path)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(data)
                        records[path] = {
                            "sha256": hashlib.sha256(data).hexdigest(),
                            "size": len(data),
                            "mime_type": "text/plain"
                        }
                    pathlib.Path(".drive-sync-manifest.json").write_text(
                        json.dumps({"schema_version": 2, "files": records}, sort_keys=True),
                        encoding="utf-8"
                    )
                    subprocess.run(["git", "add", "-A"], check=True)
                    subprocess.run(["git", "commit", "-m", message], check=True, stdout=subprocess.DEVNULL)
                    return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()

                target_files = {"test.txt": b"keep this file\n"}
                target_commit = write_commit(target_files, "target: test.txt only")
                current_files = dict(target_files)
                for i in range(1, 11):
                    current_files[f"test{i}.txt"] = f"temporary {i}\n".encode()
                current_commit = write_commit(current_files, "current: add test1..10")

                engine = types.SimpleNamespace(
                    safe_path=planner.safe_path, EXCLUDED_DIRS=set(), EXCLUDED_PATTERNS=[],
                    SIGNATURES=[], TEXT_EXTENSIONS=set(), ASSIGNMENT=__import__("re").compile(rb"(?!)"),
                    PLACEHOLDERS=()
                )
                current_tree = planner.tree(current_commit)
                target_tree = planner.tree(target_commit)
                current_manifest = planner.read_manifest(current_commit, planner.tree_paths(current_commit), current_tree, engine)
                target_manifest = planner.read_manifest(target_commit, planner.tree_paths(target_commit), target_tree, engine)
                current_state = planner.files_for(current_commit, current_tree, current_manifest)
                target_state = planner.files_for(target_commit, target_tree, target_manifest)
                creates, deletes = planner.diff_files(current_state, target_state)

                self.assertEqual(creates, [])
                self.assertEqual({x["path"] for x in deletes}, {f"test{i}.txt" for i in range(1, 11)})
                self.assertNotIn("test.txt", {x["path"] for x in deletes})
                self.assertIn("test.txt", target_manifest)
            finally:
                os.chdir(old_cwd)



class PreviousTargetResolutionTests(unittest.TestCase):
    def test_previous_resolves_second_manifest_commit_without_user_sha(self):
        current = "a" * 40
        previous = "b" * 40
        event = {
            "action": "opened",
            "repository": {"full_name": planner.REPO},
            "sender": {"login": planner.OWNER},
            "issue": {
                "number": 42,
                "title": "[ROLLBACK PLAN] Previous Drive version",
                "user": {"login": planner.OWNER},
                "body": "ROLLBACK_UI_SOURCE=PREVIOUS_DRIVE_VERSION\nTARGET_COMMIT=PREVIOUS\nEXPECTED_HEAD=" + current
            }
        }
        with tempfile.TemporaryDirectory() as tmp:
            event_path = pathlib.Path(tmp) / "event.json"
            event_path.write_text(json.dumps(event), encoding="utf-8")
            with mock.patch.dict(os.environ, {"GITHUB_EVENT_NAME": "issues", "GITHUB_EVENT_PATH": str(event_path)}):
                with mock.patch.object(planner, "git", return_value=current + "\n" + previous) as git_mock:
                    request = planner.request()
        self.assertEqual(request["target"], previous)
        self.assertEqual(request["requested_target"], "previous")
        git_mock.assert_called_once_with("log", "-n", "2", "--format=%H", "--", ".drive-sync-manifest.json")

    def test_previous_fails_when_only_one_drive_snapshot_exists(self):
        event = {
            "action": "opened",
            "repository": {"full_name": planner.REPO},
            "sender": {"login": planner.OWNER},
            "issue": {
                "number": 43,
                "title": "[ROLLBACK PLAN] Previous Drive version",
                "user": {"login": planner.OWNER},
                "body": "TARGET_COMMIT=PREVIOUS"
            }
        }
        with tempfile.TemporaryDirectory() as tmp:
            event_path = pathlib.Path(tmp) / "event.json"
            event_path.write_text(json.dumps(event), encoding="utf-8")
            with mock.patch.dict(os.environ, {"GITHUB_EVENT_NAME": "issues", "GITHUB_EVENT_PATH": str(event_path)}):
                with mock.patch.object(planner, "git", return_value="a" * 40):
                    with contextlib.redirect_stderr(io.StringIO()):
                        with self.assertRaises(SystemExit):
                            planner.request()


if __name__ == "__main__":
    unittest.main()
