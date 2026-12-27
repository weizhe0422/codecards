import json, os, tempfile, time, unittest, zipfile
from pathlib import Path
from jobs import Manager,git,InputError
from parser_port import options,preprocess,Unsupported,check_native
import card_contract
class Settings(unittest.TestCase):
    def test_options(self):
        for item in [[],['bogus'],['builtin','builtin'],'tree',[{}]]:
            with self.assertRaises(ValueError):options(dict(parsers=item))
        with self.assertRaises(ValueError):options(dict(defines='bad file.inc'))
    def test_nested(self):
        files={'a/u.pas':"""{$I config.inc}
{$IFDEF SITE}
{$IFNDEF SKIP}
'Safety {$ELSE}'
{$ENDIF}
{$ELSE}
Inactive
{$ENDIF}""",'a/config.inc':'{$DEFINE SITE}'}
        txt=preprocess(files,'a/u.pas',[],{k:k for k in files})
        self.assertIn('Safety',txt.splitlines()[3])
        self.assertNotIn('Inactive',txt)
    def test_skips(self):
        for text in ('{$IFDEF NO_END}','{$I missing.inc}','{$IF Build=1}','{$I Loop.inc}'):
            files={'a.pas':text,'loop.inc':'{$I Loop.inc}'}
            with self.assertRaises(Unsupported):preprocess(files,'a.pas',[],{k:k for k in files})
    def test_preflight(self):
        self.assertEqual(check_native(),{'builtin':True,'tree':True,'ast':True})

class Repo(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        root=Path(d.name)
        self.repo=root/'測試 Repo'
        self.repo.mkdir()
        git(self.repo,'init','-q')
        git(self.repo,'symbolic-ref','HEAD','refs/heads/topic/pilot')
        self.src="""unit Orders;
interface
implementation
{$I switches.inc}
{$IFDEF SITE_A}
procedure ActiveA;
begin end;
{$ELSE}
procedure ActiveB;
begin end;
{$ENDIF}
function Outer(
  const X: Integer): Boolean;
  function Inner: Boolean;
  begin Result:=True; end;
begin Result:=Inner; end;
procedure Last;
begin WriteLn('中文 </script>'); end;
end.
"""
        (self.repo/'Orders.pas').write_bytes(self.src.encode('cp950'))
        (self.repo/'switches.inc').write_text('{$DEFINE SITE_A}')
        (self.repo/'skip.pas').write_text('unit B; interface implementation\n{$I missing.inc}\nend.')
        git(self.repo,'add','.')
        git(self.repo,'-c','user.name=Demo','-c','user.email=example@example.com','-c','commit.gpgSign=false','commit','-qm','demo')
        self.sha=git(self.repo,'rev-parse','HEAD')
        (self.repo/'Orders.pas').write_text('not committed')
        self.m=Manager(root/'runs')
    def build(self,ids,demo=False):
        j=self.m.start(dict(repo=str(self.repo),branch='topic/pilot',parsers=ids,cards_only=True,demo=demo,parserDemo=demo))
        for n in range(1000):
            if self.m.active is None:break
            time.sleep(.035)
        s=self.m.items[j]
        self.assertEqual(s['state'],'done',s)
        self.assertEqual(s['work'],'cleaned')
        self.assertFalse((self.m.folder(j)/'work').exists())
        with zipfile.ZipFile(self.m.folder(j)/'result.zip') as z:
            doc=json.loads(z.read('Parser.json'))
            self.assertEqual(doc['parsers'],ids)
            self.assertEqual(len([n for n in z.namelist() if n.endswith('methods.json')]),len(ids))
            self.assertEqual(len([n for n in z.namelist() if n.endswith('layer1.json')]),len(ids))
            for i,k in enumerate(ids):
                r=json.loads(z.read(('parsers/'+k+'/' if i else '')+'layer1.json'))
                self.assertTrue(card_contract.validate(r))
                self.assertEqual(r['scope']['revision'],doc['commit'])
                if not demo:
                    self.assertEqual(doc['commit'],self.sha)
                    self.assertNotIn('中文 </script>',z.read('Parser.html').decode())
                    names={c['name'] for c in r['cards']}
                    self.assertIn('Orders.ActiveA',names)
                    self.assertNotIn('Orders.ActiveB',names)
                    self.assertEqual('Orders.Inner' in names,k!='builtin')
                    self.assertTrue(any('missing.inc' in t['reason'] for t in r['gap']))
            return doc
    def test_singles(self):
        for key in ('tree','ast','builtin'):
            d=self.build([key])
            self.assertTrue(all(x['state']=='single' for x in d['rows']))
    def test_pair(self):
        d=self.build(['tree','builtin'])
        self.assertTrue(any(r['name']=='Orders.Inner' and r['state']=='missing' for r in d['rows']))
        self.assertTrue(any('中文' in r['snippet'] for r in d['rows']))
    def test_all(self):
        r=self.build(['builtin','ast','tree'],True)
        self.assertEqual([m['metrics']['correct'] for m in r['metrics']],[43,53,53])
        self.assertEqual(len(r['files']),31)
        self.assertEqual(sum(x['state']=='missing' for x in r['rows']),10)
        self.assertEqual(sum(x['state']=='different' for x in r['rows']),1)
        c=r['coverage']
        self.assertEqual((c['totals']['pas']['eligible'],c['totals']['pas']['common']),(248,9))
        self.assertEqual(c['totals']['sql']['eligible'],11)
        self.assertEqual(c['totals']['sql']['common'],0)
        self.assertTrue(any(v['tag']=='error' and v['start']==9 and v['path']=='Stock.sql' for v in c['regions']))
        self.assertTrue(any(v['tag']=='common' and v['path']=='Fake.pas' and v['start']==10 and v['end']==13 for v in c['regions']))
