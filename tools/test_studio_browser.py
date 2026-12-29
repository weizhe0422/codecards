"""Exercise the authenticated Studio in a disposable workspace with no external requests."""
import os, shutil, tempfile, threading
from pathlib import Path
from playwright.sync_api import sync_playwright
import app

with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
    server = app.start_server(Path(tmp)/'runs', private=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = p.chromium.launch(executable_path=shutil.which('google-chrome') or shutil.which('chromium'))
    page = browser.new_page(viewport={'width':1360, 'height':900}, reduced_motion='reduce')
    errors=[]
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.on('request',lambda r: None if r.url.startswith(server.url+'/') else errors.append(r.url))
    page.set_default_timeout(15000)
    def capture(name):
        if os.getenv('STUDIO_CAPTURE'):
            page.screenshot(path='/tmp/studio-'+name+'.jpg',quality=69)
    def fit():
        for width in (320,390,768,1024,1140,1360):
            page.set_viewport_size({'width':width,'height':900})
            assert page.evaluate('document.documentElement.scrollWidth')<=width+1,(page.url,width)
    def act(name):page.locator('[data-act="'+name+'"]').first.click()
    page.goto(server.url)
    page.locator('#code').wait_for()
    fit()
    page.fill('#code',server.login)
    page.click('#go')
    for _ in range(4):act('next')
    page.locator('#start').wait_for()
    fit()
    act('git')
    assert page.locator('#detect').is_checked()
    page.uncheck('[data-lang=pas]')
    assert not page.locator('#pasOptions').is_visible()
    page.uncheck('[data-lang=sql]')
    assert not page.locator('#detect').is_checked()
    page.fill('#repo','/repo/test')
    page.fill('#branch','main')
    act('run')
    page.get_by_text('/repo/test',exact=True).wait_for()
    act('close')
    page.check('#detect')
    assert page.locator('[data-lang]:checked').count()==3
    assert page.locator('#pasOptions').is_visible()
    act('demo')
    act('run')
    act('confirm')
    page.locator('.task .ok').wait_for(timeout=45000)
    fit()
    capture('desk')
    page.set_viewport_size({'width':390,'height':844})
    capture('mobile')
    if os.environ.get('CODECARDS_ROSLYN'):
        act('mixed')
        act('run')
        act('confirm')
        page.locator('.task .ok').nth(1).wait_for(timeout=45000)
        assert 'Roslyn' in page.locator('.task').first.inner_text()
        print('Studio mixed browser run PASS')
    for view in ('jobs','cards','tools','settings','install','desk'):
        page.locator('#nav [data-act="'+view+'"]').click()
        assert page.locator('#app h1').is_visible()
        assert page.evaluate('document.documentElement.scrollWidth')<=391,view
    page.set_viewport_size({'width':1360,'height':900})
    for path in ('/sample','/map-demo','/gap.html','/library.html','/semantic','/advanced'):
        page.goto(server.url+path)
        assert page.locator('header').first.evaluate("e=>getComputedStyle(e).backgroundImage.includes('gradient')"),path
    page.goto(server.url+'/hub')
    page.on('dialog',lambda d:d.accept())
    page.locator('form[data-action=import] button').click()
    page.locator('input[name=q]').fill('E042')
    page.locator('input[name=q]').press('Enter')
    page.locator('[data-act=preview]').wait_for()
    page.locator('.evidence').first.wait_for()
    fit()
    capture('team')
    page.context.grant_permissions(['clipboard-read','clipboard-write'],origin=server.url)
    act('copy')
    page.get_by_text('已複製卡片片段').wait_for()
    assert page.evaluate('navigator.clipboard.readText()')==page.locator('.evidence pre').first.text_content()
    # Keep real HTTP, sessions, database and UI. Only model inference is substituted.
    from unittest.mock import patch
    import gap_model
    requests=[]
    def model(cfg,key,system,data):
        requests.append(data)
        return dict(answer='7' if data['commit']=='fixture' else '庫存不足',citations=[data['evidence'][0]['id']])
    server.gaps.cfg.update(url='http://127.0.0.1:9900/v1/chat/completions',model='test-only')
    with patch.object(gap_model,'ask',side_effect=model):
        act('case')
        page.locator('[data-act=evaluate]').first.wait_for()
        page.locator('#tabs [data-key=guard]').click()
        page.locator('[data-act=qualify]').wait_for()
        fit()
        act('qualify')
        act('testGuard')
        page.get_by_text('已通過驗證',exact=True).wait_for()
        page.locator('#dialog form[method=dialog] button').click()
        page.locator('#tabs [data-key=cards]').click()
        page.get_by_text('唯讀問答已啟用',exact=True).wait_for()
        act('preview')
        act('answer')
        page.get_by_text('庫存不足',exact=True).first.wait_for()
        page.locator('#dialog form[method=dialog] button').click()
        page.fill('input[name=q]','請重啟服務')
        page.locator('input[name=q]').press('Enter')
        page.locator('input[name=q][value="請重啟服務"]').wait_for()
        page.fill('#ticket','INC-42')
        act('preview')
        act('queue')
        act('claim')
        act('finish')
        page.fill('[name=note]','已核對來源')
        page.locator('form[data-action=resolve] button').click()
        page.get_by_text('已結案',exact=True).first.wait_for()
        page.locator('.handoff').filter(has_text='已核對來源').wait_for()
        act('pause')
        page.locator('#view .tag').filter(has_text='已暫停').wait_for()
        fit()
        assert [x['question'] for x in requests]==['範例中的重試次數是多少？answer 只填一個阿拉伯數字。','E042']
        print('Team preflight, confirmation, unsafe request blocked, claim, resolution and pause PASS')
    assert not errors,errors
    print('Private Studio, wizard, demo, engineering tools, team import, card search and clipboard PASS')
    browser.close()
    server.shutdown()
