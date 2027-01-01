import importlib.util
import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[3]
SOURCE = ROOT / ".github/scripts/drive_sync_v2.py"
spec = importlib.util.spec_from_file_location("service_policy_engine", SOURCE)
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)


class ServiceSyncPolicyTests(unittest.TestCase):
    def policy(self, overrides):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "config.json"
            path.write_text(json.dumps({"sync_exclusions": overrides}), encoding="utf-8")
            with mock.patch.dict(os.environ, {"UNDO_REDO_CONFIG": str(path), "EXCLUDE_CONFIG_YAML": "true", "EXCLUDE_LOG_DATA": "true"}):
                return engine.get_exclusions()

    def test_service_policy_preserves_explicit_nonsecret_yaml_and_logs(self):
        dirs, patterns = self.policy({"EXCLUDE_CONFIG_YAML": False, "EXCLUDE_LOG_DATA": False})
        self.assertNotIn("log_data", dirs)
        self.assertNotIn("config.yaml", patterns)
        for protected in (".env", "*.pem", "*.key", "*credentials*.json"):
            self.assertIn(protected, patterns)

    def test_default_exclusions_do_not_change_after_an_override(self):
        self.policy({"EXCLUDE_LOG_DATA": False})
        dirs, patterns = engine.get_exclusions({})
        self.assertIn("log_data", dirs)
        self.assertIn("config.yaml", patterns)

    def test_malformed_policy_is_rejected(self):
        for value in ({"EXCLUDE_CONFIG_YAML": "false"}, {"SECRET_SCAN": False}, [], None):
            with self.subTest(value=value), self.assertRaises(SystemExit):
                self.policy(value)
