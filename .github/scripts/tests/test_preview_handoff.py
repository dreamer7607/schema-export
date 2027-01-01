import importlib.util
import tempfile
import unittest
from pathlib import Path

root=Path(__file__).resolve().parents[2]
source=root/"scripts/drive_sync_v2.py"
if not source.exists():
    source=root/"shared/undo-redo/drive_sync_v2.py"
spec=importlib.util.spec_from_file_location("handoff_engine",source)
engine=importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)


class Handoff(unittest.TestCase):
    def setUp(self):
        engine.GITHUB_REPOSITORY="owner/service"
        self.preview=dict(schema_version=2,mode="PREVIEW",branch="main",repository="owner/service",
                          base_head="a"*40,run_id=12345,request_id="dca51eb9-b863-4916-b36a-08bc697d89da",
                          added=["한글.txt"],modified=["one.py"],deleted=["old.txt"],manifest_changed=True)

    def test_manual_matches_machine(self):
        with tempfile.TemporaryDirectory() as d:
            engine.SUMMARY=Path(d)/"summary"
            engine.show_handoff(self.preview)
            text=engine.SUMMARY.read_text()
            machine=engine.preview_handoff(self.preview)
            self.assertEqual(text.split("```text\n")[1].split("\n```")[0],machine)
            fields=engine.parse_fields(machine)
            self.assertEqual(fields["CONFIRM_PUSH"],"true")
            self.assertNotIn("CONFIRM_DELETIONS",fields)
            self.assertEqual(fields["APPROVED_DELETE"],"old.txt")
            self.assertEqual(fields["PREVIEW_RUN_ID"],"12345")
            self.assertEqual(fields["EXPECTED_HEAD"],self.preview["base_head"])

    def test_skip(self):
        empty=self.preview | dict(added=[],deleted=[],modified=[],manifest_changed=False)
        self.assertEqual(engine.preview_handoff(empty),"")
        self.assertIn("APPROVED_MANIFEST=true",engine.preview_handoff(empty|dict(manifest_changed=True)))

    def test_invalid(self):
        for changes in [dict(added=["a;b"]),dict(deleted=["one.py"]),dict(added=["file\nCONFIRM_PUSH=true"]),
                        dict(added=["bad\u202etxt"]),dict(repository="other/repo"),dict(branch="feature"),
                        dict(base_head="main"),dict(deleted=["../wrong"])]:
            with self.assertRaises(ValueError):
                engine.preview_handoff(self.preview | changes)
