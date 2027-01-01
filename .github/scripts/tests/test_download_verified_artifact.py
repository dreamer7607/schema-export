import hashlib
import importlib.util
import io
import pathlib
import unittest
import zipfile

PATH=pathlib.Path(__file__).resolve().parents[1]/'download_verified_artifact.py'
spec=importlib.util.spec_from_file_location('verified_artifact',PATH)
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class VerifiedArtifactTests(unittest.TestCase):
    def archive(self,names):
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,'w') as archive:
            for name in names:
                archive.writestr(name,b'{}')
        return stream.getvalue()

    def test_exact_digest_and_entries_succeed(self):
        raw=self.archive(['rollback_plan.json','rollback_summary.md'])
        result=module.verified_entries(raw,'sha256:'+hashlib.sha256(raw).hexdigest())
        self.assertEqual(result['rollback_plan.json'],b'{}')

    def test_changed_bytes_or_digest_fail(self):
        raw=self.archive(['rollback_plan.json','rollback_summary.md'])
        for digest in ['sha256:'+'0'*64,'invalid']:
            with self.assertRaises(ValueError):
                module.verified_entries(raw,digest)

    def test_upload_action_raw_hex_and_rest_prefixed_digest_are_equivalent(self):
        raw=self.archive(['rollback_plan.json','rollback_summary.md'])
        digest=hashlib.sha256(raw).hexdigest()
        self.assertEqual(module.normalize_digest(digest),module.normalize_digest('sha256:'+digest))
        self.assertEqual(module.verified_entries(raw,digest),module.verified_entries(raw,'sha256:'+digest))

    def test_unexpected_and_traversal_entries_fail(self):
        for names in [['rollback_plan.json'],['rollback_plan.json','../outside'],
                      ['rollback_plan.json','rollback_summary.md','outside']]:
            raw=self.archive(names)
            with self.assertRaises(ValueError):
                module.verified_entries(raw,'sha256:'+hashlib.sha256(raw).hexdigest())
