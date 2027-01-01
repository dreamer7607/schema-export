import importlib.util
import pathlib
import unittest
import contextlib
import copy
import io
import json
import os
import tempfile
from unittest.mock import patch

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "rollback_ui.py"
SPEC = importlib.util.spec_from_file_location("rollback_ui", SCRIPT)
rollback_ui = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rollback_ui)


class ApprovalBodyTests(unittest.TestCase):
    def test_manual_dispatch_releases_shared_lock_before_callback_can_run(self):
        u=rollback_ui
        target='b'*40
        body='UNDO_REDO_ACTION=UNDO\nTARGET_COMMIT='+target+'\n'+u.BEGIN+'\n'
        body+='SERVICE_BRIDGE_STATUS=PREVIEW_READY\nSERVICE_BRIDGE_TARGET_COMMIT='+target+'\n'
        body+='SERVICE_BRIDGE_FOLDER_ID='+u.SERVICE_CONFIG['drive_folder_id']+'\n'
        for n in (1,2):
            body+='SERVICE_BRIDGE_BATCH_'+str(n)+'_STATUS=PREVIEW_READY\n'
            body+='SERVICE_BRIDGE_BATCH_'+str(n)+'_PLAN_HASH='+str(n)*64+'\n'
        body+=u.END
        issue={'number':42,'title':'[ROLLBACK PLAN] owner manual','user':{'login':u.OWNER},'body':body}
        event={'action':'created','sender':{'login':u.OWNER},'issue':copy.deepcopy(issue),
               'comment':{'user':{'login':u.OWNER},'body':'/approve'}}
        comments=[]
        def api(method,path,payload=None):
            if method=='PATCH':
                issue['body']=payload['body']; return copy.deepcopy(issue)
            if method=='POST':
                comments.append(payload['body']); return {'id':1}
            raise AssertionError('Unexpected API call')
        with tempfile.TemporaryDirectory() as folder:
            path=pathlib.Path(folder)/'event.json'; path.write_text(json.dumps(event))
            env={'GITHUB_REPOSITORY':u.REPO,'GITHUB_REF':'refs/heads/main',
                 'GITHUB_EVENT_PATH':str(path),'GH_APP_TOKEN':'unit-placeholder'}
            with patch.dict(os.environ,env),patch.object(u,'fetch_issue',side_effect=lambda n:copy.deepcopy(issue)), \
                 patch.object(u,'api_request',side_effect=api),patch.object(u,'synthetic_edit_event',return_value='/unused'), \
                 patch.object(u.subprocess,'run',return_value=type('Result',(),{'returncode':0,'stdout':''})()) as dispatch, \
                 patch.object(u,'wait_for_batch',side_effect=AssertionError('Callback needs the same held transaction lock')), \
                 contextlib.redirect_stdout(io.StringIO()) as output:
                u.approve_from_comment()
                u.approve_from_comment()
        self.assertEqual(dispatch.call_count,1)
        self.assertIn('SERVICE_BRIDGE_APPROVE_BATCH=1',issue['body'])
        self.assertNotIn('SERVICE_BRIDGE_APPROVE_BATCH=2',issue['body'])
        self.assertIn('ROLLBACK_APPLY_REQUESTED=true',output.getvalue())
        self.assertIn('ROLLBACK_APPLY_ALREADY_REQUESTED=true',output.getvalue())
        self.assertNotIn('ROLLBACK_APPLY_COMPLETE=true',output.getvalue())
        self.assertIn('APPLY_COMPLETE',comments[-1])

    def test_approval_fields_are_derived_from_preview_state(self):
        plan_hash = "a" * 64
        body = (
            "ROLLBACK_UI_SOURCE=PREVIOUS_DRIVE_VERSION\n"
            "TARGET_COMMIT=" + "b" * 40 + "\n\n"
            + rollback_ui.BEGIN + "\n"
            + "SERVICE_BRIDGE_STATUS=PREVIEW_READY\n"
            + "SERVICE_BRIDGE_FOLDER_ID=folder1234567890\n"
            + "SERVICE_BRIDGE_BATCH_1_STATUS=PREVIEW_READY\n"
            + "SERVICE_BRIDGE_BATCH_1_PLAN_HASH=" + plan_hash + "\n"
            + rollback_ui.END
        )
        state = rollback_ui.state_fields(body)
        updated = rollback_ui.approval_body(body, 1, state)
        self.assertIn("SERVICE_BRIDGE_APPROVE_BATCH=1", updated)
        self.assertIn("SERVICE_BRIDGE_APPROVED_PLAN_HASH=" + plan_hash, updated)
        self.assertIn("SERVICE_BRIDGE_CONFIRM=APPLY folder1234567890 " + plan_hash[:12], updated)
        self.assertIn("SERVICE_BRIDGE_APPROVAL_SOURCE=MANUAL_COMMENT", updated)
        self.assertIn(rollback_ui.BEGIN, updated)
        self.assertIn(rollback_ui.END, updated)

    def test_approval_body_rejects_missing_or_invalid_plan_hash(self):
        body = rollback_ui.BEGIN + "\nSERVICE_BRIDGE_FOLDER_ID=folder1234567890\n" + rollback_ui.END
        state = rollback_ui.state_fields(body)
        with self.assertRaises(SystemExit):
            rollback_ui.approval_body(body, 1, state)


if __name__ == "__main__":
    unittest.main()
