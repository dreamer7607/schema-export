import os
import sys
import unittest
import tempfile
import subprocess
from pathlib import Path
from unittest.mock import patch

root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/"scripts" if (root/"scripts/drive_sync_v2.py").exists() else root/"shared/undo-redo"))
import drive_sync_v2 as engine


class Batch(unittest.TestCase):
    def test_git_equivalence(self):
        old=Path.cwd()
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,dict(
                PATH=os.environ["PATH"],HOME=d,GIT_CONFIG_NOSYSTEM="1",GIT_ALLOW_PROTOCOL="file"),clear=True):
            try:
                os.chdir(d)
                def git(*args):
                    return subprocess.run(["git",*args],capture_output=True).returncode
                self.assertEqual(git("init","-q"),0)
                names={"한 글.txt","-file","a[b]","same","test.log","nested/item","copy","old"}
                Path("nested").mkdir()
                for name in names:
                    Path(name).write_text(name)
                Path(".gitignore").write_text("*.log\nnested/*\n!nested/item\n")
                self.assertEqual(git("add","-f","."),0)
                self.assertEqual(git("-c","user.name=local","-c","user.email=local@example.org",
                                     "commit","-qm","initial"),0)
                Path("copy").write_bytes(Path("old").read_bytes())
                Path("old").unlink()
                for name in ("한 글.txt","a[b]","-file"):
                    Path(name).write_text("edit")
                expected={n for n in names if git("check-ignore","--no-index","-q","--",n)==0}
                changes={n for n in names if git("diff","--quiet","HEAD","--",":(literal)"+n)==1}
                self.assertEqual(engine.ignored_paths(names),expected)
                self.assertEqual(engine.changed_paths(names),changes)
                self.assertEqual(engine.ignored_paths(set()),set())
                self.assertEqual(engine.changed_paths(set()),set())
            finally:
                os.chdir(old)
