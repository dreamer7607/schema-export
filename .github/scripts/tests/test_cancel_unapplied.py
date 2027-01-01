import copy
import importlib.util
import json
import os
import pathlib
import tempfile
import unittest
from unittest.mock import patch

ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('cancel_manager',ROOT/'undo_redo.py')
manager=importlib.util.module_from_spec(spec)
spec.loader.exec_module(manager)


class CancelUnappliedTests(unittest.TestCase):
    def setUp(self):
        core=manager.core
        a={'x.txt':{'sha256':'a'*64,'size':1,'mime_type':'text/plain'}}
        b={'x.txt':{'sha256':'b'*64,'size':1,'mime_type':'text/plain'}}
        self.state=core.new_state(manager.REPO,'main','a'*40,a)
        self.state=core.record_normal_push(self.state,manager.REPO,'main','b'*40,b)
        self.state=core.begin_move(self.state,'UNDO','c'*32,42,'a'*40,
                                   core.fingerprint_records(b),core.fingerprint_records(a))
        self.source=core.fingerprint_records(b)
        p=self.state['pending']
        fields={'SERVICE_BRIDGE_STATUS':'PREVIEW_READY','UNDO_REDO_ACTION':'UNDO',
                'UNDO_REDO_OPERATION_ID':p['operation_id'],
                'UNDO_REDO_SOURCE_FINGERPRINT':p['source_fingerprint'],
                'UNDO_REDO_TARGET_FINGERPRINT':p['target_fingerprint']}
        self.issue={'number':42,'title':'[ROLLBACK PLAN] safe cancel',
                    'state':'closed','user':{'login':manager.OWNER},
                    'body':'\n'.join(k+'='+v for k,v in fields.items())}
        self.event={'action':'closed','repository':{'full_name':manager.REPO},
                    'sender':{'login':manager.OWNER},'issue':self.issue}

    def execute(self,observed=None):
        import rollback_plan
        with tempfile.TemporaryDirectory() as temp:
            event_path=pathlib.Path(temp)/'event.json'
            event_path.write_text(json.dumps(self.event))
            with patch.dict(os.environ,{'GITHUB_REPOSITORY':manager.REPO,'GITHUB_EVENT_PATH':str(event_path)}), \
                 patch.object(manager,'api_request',return_value=self.issue), \
                 patch.object(manager,'load_state_issue',return_value=({'number':26},copy.deepcopy(self.state))), \
                 patch.object(rollback_plan,'load_engine',return_value=None), \
                 patch.object(rollback_plan,'drive_snapshot',return_value=({},observed or self.source)), \
                 patch.object(manager,'save_state') as save,patch.object(manager,'audit'):
                manager.cancel_unapplied()
                return save.call_args.args[1]

    def test_owner_can_cancel_unchanged_unapproved_source(self):
        self.assertIsNone(self.execute()['pending'])

    def test_partial_or_target_state_is_never_cancelled(self):
        with self.assertRaisesRegex(ValueError,'original source'):
            self.execute('d'*64)

    def test_approved_operation_is_never_cancelled(self):
        self.issue['body']+='\nSERVICE_BRIDGE_APPROVE_BATCH=1'
        with self.assertRaises(SystemExit):
            self.execute()

    def test_other_issue_or_sender_is_never_cancelled(self):
        self.issue['number']=43
        with self.assertRaises(SystemExit):
            self.execute()
        self.issue['number']=42
        self.event['sender']['login']='someone-else'
        with self.assertRaises(SystemExit):
            self.execute()
