import json,tempfile,time,unittest,zipfile
from pathlib import Path
from jobs import Manager,git
from source_audit import audit

IDS=['builtin','ast','tree']
def scan(text,spans=None,name='a.pas',enabled=True):
    files={} if text is None else {name:text}
    ev={k:({name:(spans or {}).get(k,[])},{},{}) for k in IDS}
    return audit(files,[(name,'100644','abc')],IDS,ev,['WIN32'],enabled,{})

class Audit(unittest.TestCase):
    def test_conditional(self):
        r=scan("""unit A;
interface
procedure Active;
implementation
// procedure Ghost;
{$IFDEF WIN32}
procedure Active;
begin WriteLn('procedure Ghost;'); end;
{$ELSE}
procedure Disabled; begin end;
{$ENDIF}
end.
""")
        f=r['files'][0]
        self.assertEqual((f['eligible'],f['common'],f['inactive']),(2,2,1))
        self.assertEqual([(v['tag'],v['start'],v['end']) for v in r['regions']],[('common',7,8),('method',7,7)])
    def test_nested_coverage(self):
        text='procedure Outer;\nprocedure Inner;\nbegin end;\nbegin end;'
        cards={k:[(1,4,'unit.outer')] for k in IDS}
        cards['tree'].append((2,3,'unit.inner'))
        r=scan(text,cards)
        self.assertEqual(r['files'][0]['counts'],dict.fromkeys(IDS,4))
        self.assertEqual(r['regions'][0]['missing'],['builtin','ast'])
        self.assertEqual(r['regions'][0]['tag'],'method')
        cards['tree'].pop()
        self.assertEqual(scan(text,cards)['regions'][0]['missing'],IDS)
    def test_unreadable(self):
        for text in (None,'{$I missing.inc}',"begin 'oops",'unit a; interface','version https://git-lfs.github.com/spec/v1'):
            t=scan(text)['totals']['pas']
            self.assertEqual((t['unknown'],t['eligible']),(1,0))
        self.assertEqual(scan('{$IFDEF X}\na;\n{$ENDIF}',enabled=False)['files'][0]['state'],'unknown')
    def test_sql(self):
        r=scan("""-- raise_application_error(-1,'foo');
begin
  x := q'[from blah]';
  select a from t;
  raise_application_error(-20001, x);
end;
/""",{k:[(2,6,'p')] for k in IDS},'test.pkb')
        self.assertEqual(r['totals']['sql']['common'],0)
        self.assertEqual([(v['tag'],v['start']) for v in r['regions']],[('data',4),('error',5)])
    def test_long_gap(self):
        r=scan('x;\n'*115,{'ast':[(1,7,'test')]})
        self.assertEqual([(v['tag'],v['start'],v['end']) for v in r['regions']],
            [('partial',1,7),('common',8,57),('common',58,107),('common',108,115)])
    def test_structure(self):
        r=scan("unit a;\ninterface\nimplementation\nprocedure Call; forward;\ninitialization\n  Call;\nend.")
        self.assertEqual(r['totals']['pas']['eligible'],2)
    def job(self,data,ids):
        with tempfile.TemporaryDirectory() as tmp:
            repo=Path(tmp)/'repo'
            repo.mkdir()
            git(repo,'init','-q')
            git(repo,'symbolic-ref','HEAD','refs/heads/main')
            (repo/'a.pas').write_bytes(data)
            git(repo,'add','.')
            git(repo,'-c','user.name=Test','-c','user.email=test@example.com','-c','commit.gpgSign=false','commit','-qm','init')
            m=Manager(Path(tmp)/'jobs')
            job=m.start(dict(repo=str(repo),branch='main',parsers=ids,cards_only=True))
            for _ in range(800):
                if not m.active:break
                time.sleep(.025)
            self.assertEqual(m.items[job]['state'],'done',m.items[job]['note'])
            self.assertEqual(m.items[job]['work'],'cleaned')
            with zipfile.ZipFile(m.folder(job)/'result.zip') as z:
                self.assertIn('Coverage.csv',z.namelist())
                self.assertIn('Uncovered.csv',z.namelist())
                self.assertNotIn(b"'</script>'",z.read('Parser.html'))
                return json.loads(z.read('Parser.json'))['coverage']
    def test_git_unreadable(self):
        t=self.job(b'\x00\x01\x00',['builtin'])['totals']['pas']
        self.assertEqual((t['unknown'],t['files'],t['eligible']),(1,1,0))
    def test_git_nocards(self):
        r=self.job(b"unit a;\ninterface\nimplementation\ninitialization\n  WriteLn('</script>');\nend.",IDS)
        self.assertEqual(r['totals']['pas']['common'],2)
        self.assertEqual(r['regions'][0]['missing'],IDS)
