"""Exercise the corpus tool against immutable local Git objects and a dirty checkout."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import sql_corpus

class Corpus(unittest.TestCase):
    def test_committed_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            p=root/'test'/'demo'
            p.mkdir(parents=True)
            def git(*args):
                return subprocess.check_output(['git','-C',str(p),*args]).decode().strip()
            git('init','-q')
            (p/'test.sql').write_text('CREATE VIEW V_A AS SELECT * FROM LOT_T;\n/')
            (p/'note.txt').write_text('ignore')
            git('add','.')
            git('-c','user.name=Fixture','-c','user.email=fixture@example.invalid','commit','-qm','demo')
            sha=git('rev-parse','HEAD')
            (p/'test.sql').write_text('no statements on disk')
            manifest=root/'cases.json'
            row=dict(repo='test/demo',language='sql',sha=sha)
            manifest.write_text(json.dumps([row]))
            data=json.loads(subprocess.check_output([sys.executable,'-IB',sql_corpus.__file__,manifest,root]))
            self.assertEqual(data['totals']['files'],1)
            self.assertEqual(data['totals']['distinct_data_links'],1)
            self.assertEqual(data['projects'][0]['histogram'],{'1':1})
            self.assertEqual(data['projects'][0]['sha'],sha)
            for rows in ([dict(row,sha='main')],[dict(row,repo='../demo')],[row,row]):
                manifest.write_text(json.dumps(rows))
                with self.assertRaises(ValueError):
                    sql_corpus.entries(manifest)

if __name__=='__main__':
    unittest.main()
