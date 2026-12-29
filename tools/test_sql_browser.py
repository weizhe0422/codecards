"""Smoke the installed Studio, both offline HTML viewers and the authenticated hub."""
import json
from pathlib import Path
import shutil
import tempfile
import threading
import time
import zipfile
from playwright.sync_api import sync_playwright
import app, jobs

with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    root=Path(folder)
    repo=root/'project'
    repo.mkdir()
    suite=json.loads((jobs.HOME/'sql19.json').read_bytes())
    code='\n'.join(case['source'].replace('class Demo {','class Demo'+str(case['id'])+' {') for case in suite)
    (repo/'Batch.cs').write_text('// NOTE_ONLY_FALLBACK\n'+code)
    jobs.git(repo,'init','-q','-b','main')
    jobs.git(repo,'add','.')
    jobs.git(repo,'-c','user.name=Test','-c','user.email=test@example.org','commit','-qm','SQL 19')
    srv=app.start_server(root/'runs',private=True)
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    browser=pw.chromium.launch(executable_path=shutil.which('google-chrome') or shutil.which('chromium'))
    page=browser.new_page()
    page.set_default_timeout(9000)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('dialog',lambda d:d.accept())
    try:
        m=srv.hub.manager
        key=m.start(dict(repo=str(repo),branch='main',languages=['cs'],parsers=[],cards_only=True,auto=True))
        for i in range(900):
            if not m.active:break
            time.sleep(.1)
        assert m.items[key]['state']=='done',m.items[key]
        with zipfile.ZipFile(m.folder(key)/'result.zip') as z:
            for f in ['Cards.html','FlowMap.html']:z.extract(f,root)
            summary=json.loads(z.read('SQLCoverage.json'))['summary']
            assert (summary['total'],summary['parsed'],summary['candidate'])==(19,18,1),summary
        page.request.post(srv.url+'/api/login',data={'code':srv.login})
        for suffix,name,selector in [('study','Cards.html','#find'),('map','FlowMap.html','#q')]:
            for url in [srv.url+'/api/'+key+'/'+suffix,(root/name).as_uri()]:
                page.goto(url)
                page.fill(selector,'NOTE_ONLY_FALLBACK')
                page.locator('#sourceMatches summary',has_text='原文命中 · 1 行').wait_for()
                assert 'Batch.cs · L1' in page.locator('#sourceMatches').inner_text()
                page.fill(selector,'ZX_LOT_EVT')
                page.locator('#sourceMatches summary',has_text='原文命中 · 18 行').wait_for()
                if selector=='#find':
                    page.locator('#list [data-card]',has_text='PROD.ZX_LOT_EVT').first.wait_for()
                else:
                    page.locator('#suggest button',has_text='PROD.ZX_LOT_EVT').first.wait_for()
                page.click('#sqlDetails>summary')
                page.click('[data-filter=candidate]')
                assert page.locator('#sqlReport .cc-entry').count()==1
                page.click('#sqlReport .cc-entry>summary')
                assert '執行期' in page.locator('#sqlReport').inner_text()
                page.locator('.k6 > summary').click()
                page.locator('.k6 input').fill('ZX_LOT_EVT')
                page.locator('.k6 select').select_option('DATA')
                page.locator('.k6row',has_text='PROD.ZX_LOT_EVT').first.click()
                page.locator('.k6edge').first.click()
                page.locator('.k6bar button').last.click()
                assert 'Knowledge' in page.locator('.k6 > summary').inner_text()
                for w in (390,1360):
                    page.set_viewport_size(dict(width=w,height=880))
                    assert page.evaluate('document.documentElement.scrollWidth')<=w+1,(url,w)
        page.goto(srv.url+'/hub')
        page.locator('form[data-action=import] button').click()
        page.fill('input[name=q]','NOTE_ONLY_FALLBACK')
        page.press('input[name=q]','Enter')
        page.locator('.rawMatches summary').wait_for()
        page.locator('[data-key=quality]').click()
        page.locator('[data-act=sqlGroup][data-key=candidate]').click()
        page.locator('.sqlSites details:only-child summary').click()
        page.locator('[data-act=lookupTable][data-key="PROD.ZX_LOT_EVT"]').click()
        page.locator('article[data-kind=DATA]').first.wait_for()
        page.locator('[data-key=knowledge]').click()
        page.locator('.k6 input').fill('ZX_LOT_EVT')
        page.locator('.k6 select').select_option('DATA')
        page.locator('.k6row',has_text='PROD.ZX_LOT_EVT').first.wait_for()
        assert not errors,errors
        print('SQL-19 Studio, offline viewers, team report filters, text fallback and table links PASS')
    finally:
        if errors or __import__('sys').exc_info()[0]:
            print(errors,page.url,page.locator('body').inner_text()[:800])
        browser.close()
        srv.shutdown()
        srv.server_close()
