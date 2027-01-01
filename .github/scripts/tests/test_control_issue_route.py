import contextlib
import importlib.util
import io
import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[3]
SOURCE = ROOT / ".github/scripts/drive_sync_v2.py"
WORKFLOW = ROOT / ".github/workflows/drive-sync.yml"
if not SOURCE.exists():
    SOURCE = ROOT / ".github/shared/undo-redo/drive_sync_v2.py"
    WORKFLOW = ROOT / ".github/shared/undo-redo/workflows/drive-sync.yml"
spec = importlib.util.spec_from_file_location("control_route_engine", SOURCE)
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)


class ConfiguredControlRouteTests(unittest.TestCase):
    def request(self, number=2, pull_request=False, sender=None):
        event = {"issue": {"number": number, "body": "DRIVE_SYNC_COMMAND=PREVIEW"},
                 "sender": {"login": sender or engine.OWNER}}
        if pull_request:
            event["issue"]["pull_request"] = {"url": "https://example.invalid/pull/2"}
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "event.json"
            path.write_text(json.dumps(event), encoding="utf-8")
            with mock.patch.object(engine, "CONTROL_ISSUE_NUMBER", 2), mock.patch.dict(os.environ, {
                "GITHUB_EVENT_NAME": "issues", "GITHUB_ACTOR": engine.OWNER, "GITHUB_EVENT_PATH": str(path)
            }), contextlib.redirect_stderr(io.StringIO()):
                return engine.get_control()

    def test_configured_issue_two_is_accepted(self):
        self.assertEqual(self.request()[0], "PREVIEW")

    def test_default_issue_one_is_rejected_when_configured_two(self):
        with self.assertRaises(SystemExit):
            self.request(number=1)

    def test_pull_request_and_nonowner_are_rejected(self):
        for kwargs in ({"pull_request": True}, {"sender": "someone-else"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(SystemExit):
                self.request(**kwargs)

    def test_workflow_routes_commands_and_binds_exact_issue_before_auth(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertNotIn("github.event.issue.number == 1", text)
        self.assertIn("contains(github.event.issue.body, 'DRIVE_SYNC_COMMAND=')", text)
        self.assertIn('run: test "$REQUESTED_CONTROL_ISSUE" = "$CONFIGURED_CONTROL_ISSUE"', text)
        self.assertLess(text.index("Bind request to the configured Control Issue"), text.index("- id: auth"))
