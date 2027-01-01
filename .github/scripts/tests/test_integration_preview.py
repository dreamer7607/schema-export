import hashlib
import json
import os
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

import importlib.util
SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "drive_sync_v2.py"
SPEC = importlib.util.spec_from_file_location("drive_sync_v2_integration", SCRIPT)
engine = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(engine)


def md5(data):
    return hashlib.md5(data, usedforsecurity=False).hexdigest()


def sha(data):
    return hashlib.sha256(data).hexdigest()


class PreviewIntegrationTests(unittest.TestCase):
    def make_repo(self, root, files, manifest):
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.invalid"], cwd=root, check=True)
        for name, content in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        (root / ".drive-sync-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=root, check=True)
        subprocess.run(["git", "commit", "-qm", "baseline"], cwd=root, check=True)

    def metadata(self, file_id, content, mime="text/plain"):
        return {
            "id": file_id,
            "mime_type": mime,
            "size": len(content),
            "md5_checksum": md5(content),
            "modified_time": "2026-12-26T10:00:00Z",
            "version": "1"
        }

    def run_preview(self, root, found, payloads, expected_downloads):
        downloaded = []
        summary = root / "summary.md"
        original_cwd = pathlib.Path.cwd()

        def fake_download(name, meta):
            downloaded.append(name)
            data = payloads[name]
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            return data

        with mock.patch.object(engine, "ROOT_ID", "test-folder"), \
             mock.patch.object(engine, "TOKEN", "test-token"), \
             mock.patch.object(engine, "collect_files", return_value=found), \
             mock.patch.object(engine, "download_file", side_effect=fake_download), \
             mock.patch.object(engine, "get_control", return_value=("PREVIEW", {"REQUEST_ID": "12345678-1234-4234-8234-123456789abc"})), \
             mock.patch.object(engine, "SUMMARY", summary), \
             mock.patch.dict(os.environ, {"GITHUB_RUN_ID": "123456", "GITHUB_REPOSITORY": "owner/repo"}, clear=False):
            os.chdir(root)
            try:
                engine.main()
            finally:
                os.chdir(original_cwd)
        self.assertEqual(sorted(downloaded), sorted(expected_downloads))
        snapshot = json.loads((root / "preview.json").read_text(encoding="utf-8"))
        return snapshot, downloaded

    def test_v1_bootstrap_downloads_only_changed_and_new_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            old_files = {
                ".gitignore": b"*.tmp\n",
                "same.txt": b"same bytes\n",
                "change.txt": b"old bytes\n",
                "gone.txt": b"gone bytes\n"
            }
            self.make_repo(root, old_files, {"files": sorted(old_files)})
            drive_files = {
                ".gitignore": b"*.tmp\n",
                "same.txt": b"same bytes\n",
                "change.txt": b"new bytes\n",
                "new.txt": b"new file\n"
            }
            found = {name: self.metadata("id-" + name, data) for name, data in drive_files.items()}
            snapshot, downloaded = self.run_preview(root, found, drive_files, ["change.txt", "new.txt"])
            self.assertEqual(snapshot["added"], ["new.txt"])
            self.assertEqual(snapshot["modified"], ["change.txt"])
            self.assertEqual(snapshot["deleted"], ["gone.txt"])
            self.assertEqual(snapshot["downloaded_files"], 2)
            self.assertTrue(snapshot["manifest_changed"])

    def test_v2_no_change_downloads_zero_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            files = {
                ".gitignore": b"*.tmp\n",
                "same.txt": b"same bytes\n",
                "other.txt": b"other bytes\n"
            }
            records = {}
            found = {}
            for name, data in files.items():
                meta = self.metadata("id-" + name, data)
                found[name] = meta
                records[name] = engine.record_for(meta, sha(data))
            self.make_repo(root, files, {"schema_version": 2, "files": records})
            snapshot, downloaded = self.run_preview(root, found, files, [])
            self.assertEqual(snapshot["added"], [])
            self.assertEqual(snapshot["modified"], [])
            self.assertEqual(snapshot["deleted"], [])
            self.assertEqual(snapshot["downloaded_files"], 0)
            self.assertFalse(snapshot["manifest_changed"])


    def test_v1_bootstrap_without_drive_gitignore_uses_checkout_rules(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            old_files = {
                ".gitignore": b"*.tmp\\n",
                "same.txt": b"same bytes\\n"
            }
            self.make_repo(root, old_files, {"files": ["same.txt"]})
            drive_files = {
                "same.txt": b"same bytes\\n",
                "new.txt": b"new file\\n"
            }
            found = {name: self.metadata("id-" + name, data) for name, data in drive_files.items()}
            snapshot, downloaded = self.run_preview(root, found, drive_files, ["new.txt"])
            self.assertEqual(snapshot["added"], ["new.txt"])
            self.assertEqual(snapshot["modified"], [])
            self.assertEqual(snapshot["deleted"], [])
            self.assertEqual(snapshot["downloaded_files"], 1)
            self.assertNotIn(".gitignore", snapshot["added"])
            self.assertNotIn(".gitignore", snapshot["deleted"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
