"""Offline release check. Test real upstream source units with the production scanner."""
import hashlib, json, sqlite3, tempfile, unittest, zipfile
from contextlib import closing
from pathlib import Path
from build_cards import compile_cards
from parser_port import preprocess,Unsupported
from card_contract import validate

ROOT=Path(__file__).resolve().parent/'issue1557'
REVS=['2101c73b4acbcf2b810ca7b3166d790cee5b6010','8bab9bfa76ad4d6e1ac9ee6b38a375df598d4e52']
def require(ok,msg):
    if not ok:raise AssertionError(msg)

def check_issue(d,i):
    require(d['scope']['revision']==REVS[i],'revision')
    ev={x['id']:x for x in d['evidence']}; cards={x['id']:x for x in d['cards']}
    def hit(c,k,f,n):
        x=ev[c[k]]
        require(x['path']=='source/'+f and x['start_line']==n,(f,n,x['path'],x['start_line']))
        return x['snippet']
    def edge(a,b,verb,n):
        es=[e for e in d['edge'] if e['src']==a and e['dst']==b and e['kind']==verb and ev[e['evidence_id']]['start_line']==n]
        require(len(es)==1,(a,b,verb,n))
        return es[0]
    label,=[x for x in d['ui_label'] if x['caption']=='Empty table(s) ...']
    require('actEmptyTablesExecute' in hit(label,'evidence_id','main.dfm',2674),'DFM')
    paths=[x for x in d['sql_route'] if x['entry']==label['target'] and x['setting']=='spEmptyTable']
    branches={x['branch']:x['prefix'].strip() for x in paths}
    require(len(paths)==5 and branches==dict(ngSQLite=['TRUNCATE','DELETE FROM'][i],ngMySQL='TRUNCATE',ngInterbase='TRUNCATE',ngMSSQL='DELETE FROM',ngPgSQL='DELETE FROM'),'wrong dialect')
    r,=[x for x in paths if x['branch']=='ngSQLite']
    for k,f,line,name in [('entry','main.pas',4433,'TMainForm.actEmptyTablesExecute'),('getter','dbconnection.pas',6463,'TDBConnection.GetSQLSpecifity'),('config','dbconnection.pas',2945,'TDBConnection.DoBeforeConnect'),('executor','dbconnection.pas',3670,'TSQLiteConnection.Query')]:
        c=cards[r[k]];require(c['name']==name,name);hit(c,'evidence_id',f,line)
    require('GetSQLSpecifity(spEmptyTable)' in hit(r,'call_ev','main.pas',4485),'key')
    require("'"+r['prefix']+"'" in hit(r,'assignment_ev','dbconnection.pas',3052),'prefix')
    require('TSQLiteConnection.Create' in hit(r,'factory_ev','dbconnection.pas',1539),'factory')
    for a,b,verb,n in [('entry','getter','CALLS',4485),('getter','config','LOOKUP',3052),('entry','executor','CALLS',4485),('entry','ref',['TRUNCATES','DELETES'][i],4485)]:
        require(edge(r[a],r[b],verb,n)['resolution']=='CANDIDATE','unconfirmed runtime branch')
    data=cards[r['ref']]
    require(data['fields']['resolution']=='UNRESOLVED' and data['fields']['object_type']=='DYNAMIC' and '{TableOrView.QuotedName}' in data['name'],'dynamic identifier')
    err,=[c for c in cards.values() if c['type']=='ERROR' and ev[c['evidence_id']]['path']=='source/dbconnection.pas' and ev[c['evidence_id']]['start_line']==3713]
    edge(r['executor'],err['id'],'RAISES',3713)
    require(err['fields']['guard_raw']=='QueryStatus <> SQLITE_OK' and err['fields']['message_literal'] is None and err['fields']['error_number'] is None and 'GetLastErrorMsg' in err['name'],'exception source')
    results=[]
    for name in ("'my_table'",'"my_table"','"book catalog"'):
        with closing(sqlite3.connect(':memory:')) as db:
            db.execute('CREATE TABLE '+name+'(id INTEGER PRIMARY KEY)')
            db.execute('INSERT INTO '+name+' VALUES(1),(2),(3)')
            db.execute('CREATE TABLE control AS SELECT 1 AS id')
            db.commit()
            def state():
                return (db.execute('SELECT COUNT(*) FROM '+name).fetchone()[0],db.execute('SELECT * FROM control').fetchall(),db.execute('SELECT name,sql FROM sqlite_master ORDER BY name').fetchall())
            before=state()
            require(r['prefix'] in ('TRUNCATE ','DELETE FROM '),'unexpected prefix')
            sql=r['prefix']+name+';';error=None
            try:db.execute(sql)
            except sqlite3.OperationalError as e:error=str(e)
            after=state()
            require(before[0]==3 and before[1:]==after[1:] and after[0]==[3,0][i],'postcondition')
            require((i==0 and error and 'TRUNCATE' in error) or (i==1 and error is None),'expected SQL behaviour')
            results.append(dict(sql=sql,error=error,rows=[before[0],after[0]],schema_unchanged=True,control_unchanged=True))
    return dict(sqlite=sqlite3.sqlite_version,tests=results,branches=branches,route=r,exception=err['id'])

class Regression1557(unittest.TestCase):
    def test_legacy_contract(self):
        self.assertTrue(validate(json.loads((ROOT.parent/'sample'/'layer1.json').read_bytes())))
    def test_regression_evidence(self):
        # A removed factory link, changed operation or unrelated error must not pass.
        with zipfile.ZipFile(ROOT/'measured.zip') as z:
            doc=json.loads(z.read('before.json'))
            check_issue(doc,0)
            r=next(r for r in doc['sql_route'] if r['branch']=='ngSQLite')
            r['executor']=next(r['executor'] for r in doc['sql_route'] if r['branch']=='ngMySQL')
            with self.assertRaises(AssertionError):check_issue(doc,0)
            with self.assertRaises(ValueError):validate(doc)
    def test_ambiguous_factory(self):
        # An alternate codebase, different class, key, dialect, no hard-coded project identifiers.
        import delphi_routes
        src="""TSub = class(TBase)
procedure TForm.Go;
var
  Worker: TBase;
begin
  Worker.Execute(Worker.Prefix(kClear) + Obj.Name);
end;
function TBase.Prefix(S: TKey): string;
begin
  Result := Map[S];
end;
procedure TBase.Setup;
begin
  case Kind of
    BackendA: begin
      Map[kClear] := 'DELETE FROM ';
    end;
  end;
end;
function Make: TBase;
begin
  case Kind of
    BackendA:
      Result := TSub.Create(nil);
  end;
end;
procedure TSub.Execute;
begin
  // raise ETest.Create(NotAnError);
  Text := 'raise ETest.Create(Wrong);';
end;"""
        syms={}
        for n,a,b in [('tform.go',2,7),('tbase.prefix',8,11),('tbase.setup',12,19),('tpool.make',20,26),('tsub.execute',27,31)]:
            syms['u.pas',n]=[({'start':a,'end':b},n)]
        def run(duplicate=False):
            out=[]
            with closing(sqlite3.connect(':memory:')) as db:
                db.executescript((ROOT.parent/'schema.sql').read_text())
                db.execute('pragma foreign_keys=off')
                if duplicate:syms['u.pas','tpool.make'].append(({'start':20,'end':26},'make2'))
                delphi_routes.enrich({'u.pas':src.splitlines()},syms,db,lambda x:'V',lambda kind,*a:out.append(kind) or 'D',lambda *a:'L',lambda *a:None)
                return db.execute('select branch,setting,prefix from sql_route').fetchall(),out
        self.assertEqual(run(),([('BackendA','kClear','DELETE FROM ')],['DATA']))
        self.assertEqual(run(True),([],[]))
    def test_constants(self):
        for t in ('begin Foo; end;','procedure Foo; begin end;', 'const X=1; begin Log; end;'):
            with self.assertRaises(Unsupported):
                preprocess({'a.pas':'{$I b.inc}','b.inc':t},'a.pas',[],{'b.inc':'b.inc'})
        s=preprocess({'a.pas':'{$I b.inc}\nprocedure X;', 'b.inc':"const Title='Not a procedure';\nA=12;"},'a.pas',[],{'b.inc':'b.inc'})
        self.assertEqual(s.splitlines()[1],'procedure X;')
    def test_both_revisions(self):
        f=ROOT/'sources.zip'
        self.assertEqual(hashlib.sha256(f.read_bytes()).hexdigest(),'fc1d83cf725cc7c74aefad49ab49dbf082dfb693af6b5fa068b508ed4426640d')
        with zipfile.ZipFile(f) as z,tempfile.TemporaryDirectory() as td:
            base=Path(td);source=base/'repo'/'source';source.mkdir(parents=True)
            for i,v in enumerate(['before','after']):
                for n in ('dbconnection.pas','main.pas','const.inc','main.dfm'):
                    (source/n).write_bytes(z.read((v if n=='dbconnection.pas' else 'before')+'/'+n))
                for parser in ('tree','builtin','ast'):
                    with self.subTest(version=v,parser=parser):
                        cfg=base/'config.json'
                        cfg.write_text(json.dumps(dict(system='HeidiSQL',fab='LAB',environment='TEST',revision=REVS[i],
                            wrappers=[],parser=parser,preprocess=True,defines=['WIN32','VER340'])))
                        out=base/(parser+v)
                        compile_cards(source.parent,cfg,out,cards_only=True)
                        doc=json.loads((out/'layer1.json').read_bytes());validate(doc)
                        check_issue(doc,i)
if __name__=='__main__':unittest.main(verbosity=2)
