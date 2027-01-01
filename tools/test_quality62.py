"""Offline integration test for the Studio SQL dashboard. Only synthetic inputs."""
import argparse
from pathlib import Path
import sys, tempfile, shutil, json
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'Layer1'))
from test_sql_paths import delphi, package
from test_v6 import compile_fixture

def main():
    cli=argparse.ArgumentParser()
    cli.add_argument('--demo',type=Path)
    args=cli.parse_args()
    files={**delphi("""  Stream.WriteString('SELECT * FROM EXPORT_ONLY');
  Tab.Memo.Text := 'SELECT * FROM EDITOR_ONLY';
  rx.Exec('SELECT * FROM REGEX_ONLY');
  if Flag then s := 'SELECT * FROM '+Edit1.Text
  else s := 'DELETE FROM '+Edit2.Text;
  Q.SQL.Text := s;
  Q.Open;
  Q.SQL.Text := 'SELECT * FROM '+QuoteIdent('LOT_T');
  Q.Open;"""), **package("""  select 1 into s from dual;
  select item into t from table(lots());
  execute immediate 'grant select on A to B';
  execute immediate 'create table DEMO_T(id number)';
  select id into s from FAB.LOTS;
  update &&owner..WIP_T set qty=0;""")}
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        folder=Path(tmp)
        _,graph,_=compile_fixture(folder,files,patterns=[],languages=['pas','sql'])
        totals=graph['summary']['sqlQuality']
        print(json.dumps(totals))
        assert totals['textOnly']==3 and totals['extraPaths']==1
        demo=folder/'out'/'Cards.html'
        if args.demo:
            args.demo.write_text(demo.read_text().replace('window.ccKnowledge(box,data.knowledge,input);','window.ccKnowledge(box,data.knowledge,input,true);'))
        browser=pw.chromium.launch(executable_path=shutil.which('google-chrome') or shutil.which('chromium'))
        try:
            page=browser.new_page()
            page.set_default_timeout(5000)
            errors=[]
            page.on('pageerror',lambda err:errors.append(str(err)))
            page.goto(demo.as_uri())
            page.click('.k6 > summary')
            def click(name):page.locator('.k6 '+name).first.click()
            click('[data-status=locations]')
            assert page.locator('.k6row').count()==totals['unresolvedLocations']
            assert '2 條路徑' in page.locator('.k6row').first.inner_text()
            click('.k6row')
            assert page.locator('.k6row').count()==2
            click('.sql62 > button')
            click('[data-status=text]')
            assert page.locator('.k6row').count()==3
            click('[data-purpose=regex]')
            assert page.locator('.k6row').count()==1 and 'REGEX_ONLY' in page.locator('.k6detail').inner_text()
            click('[data-status=candidate]')
            assert page.locator('.k6row').count()==totals['status']['candidate']
            click('[data-purpose=substitution]')
            assert 'WIP_T' in page.locator('.k6detail').inner_text()
            page.locator('.k6bar button').last.click()
            assert 'SQL quality' in page.locator('.sql62').inner_text()
            click('.sql62top button')
            click('[data-status=unresolved]')
            click('[data-purpose=dual]')
            assert page.locator('.k6row').count()==1
            for width in [320,390,768,1360]:
                page.set_viewport_size(dict(width=width,height=850))
                assert page.evaluate('document.documentElement.scrollWidth')<=width+1
            assert not errors,errors
            print('PASS • SQL quality totals, filters, path groups, evidence, locales and layouts')
        finally:
            browser.close()
if __name__=='__main__':main()
