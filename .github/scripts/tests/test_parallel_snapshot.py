import hashlib
import importlib.util
import os
import pathlib
import sys
import threading
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[3]
SHARED = ROOT / ".github/scripts"


class ParallelSnapshotTests(unittest.TestCase):
    def setUp(self):
        config = types.ModuleType("load_undo_redo_config")
        config.load = lambda: {}
        core = types.ModuleType("rollback_plan_core")
        core.REPO, core.OWNER = "owner/service", "owner"
        def fail(message):
            raise ValueError(message)
        core.fail = fail
        for name in ("git", "safe_path", "parse_paths", "load_engine", "tree", "tree_paths",
                     "read_manifest", "files_for", "secret_scan", "diff_files", "make_batches"):
            setattr(core, name, lambda *a, **kw: None)
        undo = types.ModuleType("undo_redo_core")
        undo.fingerprint_records = lambda records: tuple(sorted((p, r["sha256"], r["size"], r["mime_type"]) for p, r in records.items()))
        spec = importlib.util.spec_from_file_location("parallel_snapshot_under_test", SHARED / "rollback_plan.py")
        self.planner = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, {"load_undo_redo_config": config, "rollback_plan_core": core, "undo_redo_core": undo}):
            spec.loader.exec_module(self.planner)

    def engine(self, corrupt_size=False, corrupt_md5=False, drift=False, concurrent=False):
        import urllib.parse
        data = {str(i): ("content" + str(i)).encode() for i in range(4)}
        before = {i + ".txt": {"id": i, "size": len(b) + int(corrupt_size),
                    "md5_checksum": ("0" * 32 if corrupt_md5 else hashlib.md5(b).hexdigest()),
                    "mime_type": "text/plain", "version": "1"} for i, b in data.items()}
        after = {p: dict(m) for p, m in before.items()}
        if drift:
            after["0.txt"]["version"] = "2"
        inventories = iter([before, after])
        barrier = threading.Barrier(4) if concurrent else None
        def download(url, headers, timeout):
            self.assertEqual(headers, {"Authorization": "Bearer synthetic-test"})
            self.assertEqual(timeout, 120)
            if barrier:
                barrier.wait(timeout=5)
            return data[url.split("/")[-1].split("?")[0]]
        return types.SimpleNamespace(API="https://example.invalid/files", urllib=types.SimpleNamespace(parse=urllib.parse),
            request_bytes=download, collect_files=lambda: next(inventories)), data

    def test_four_workers_keep_all_bytes_hashes_and_fingerprint(self):
        engine, data = self.engine(concurrent=True)
        with mock.patch.dict(os.environ, {"ACCESS_TOKEN": "synthetic-test"}):
            records, fingerprint = self.planner.drive_snapshot(engine)
        self.assertEqual(list(records), sorted(records))
        for path, record in records.items():
            raw = data[path.split(".")[0]]
            self.assertEqual(record, {"bytes": raw, "sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw), "mime_type": "text/plain"})
        self.assertEqual(fingerprint, tuple(sorted((p,r["sha256"],r["size"],r["mime_type"]) for p,r in records.items())))

    def test_size_change_stops_snapshot(self):
        engine, _ = self.engine(corrupt_size=True)
        with mock.patch.dict(os.environ, {"ACCESS_TOKEN": "synthetic-test"}), self.assertRaisesRegex(ValueError, "size changed"):
            self.planner.drive_snapshot(engine)

    def test_md5_mismatch_stops_snapshot(self):
        engine, _ = self.engine(corrupt_md5=True)
        with mock.patch.dict(os.environ, {"ACCESS_TOKEN": "synthetic-test"}), self.assertRaisesRegex(ValueError, "MD5 mismatch"):
            self.planner.drive_snapshot(engine)

    def test_second_inventory_detects_concurrent_change(self):
        engine, _ = self.engine(drift=True)
        with mock.patch.dict(os.environ, {"ACCESS_TOKEN": "synthetic-test"}), self.assertRaisesRegex(ValueError, "inventory changed"):
            self.planner.drive_snapshot(engine)

    def test_empty_snapshot_still_checks_inventory_twice(self):
        calls = []
        engine = types.SimpleNamespace(collect_files=lambda: calls.append(1) or {})
        with mock.patch.dict(os.environ, {"ACCESS_TOKEN": "synthetic-test"}):
            records, fingerprint = self.planner.drive_snapshot(engine)
        self.assertEqual(records, {})
        self.assertEqual(fingerprint, ())
        self.assertEqual(len(calls), 2)
