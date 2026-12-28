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
    page.fill('#repo','/repo/test')
    page.fill('#branch','main')
    act('run')
    page.get_by_text('/repo/test',exact=True).wait_for()
    act('close')
    act('demo')
    act('run')
    act('confirm')
    page.locator('.task .ok').wait_for(timeout=45000)
    fit()
    capture('desk')
    page.set_viewport_size({'width':390,'height':844})
    capture('mobile')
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
    assert not errors,errors
    print('Private Studio, wizard, demo, engineering tools, team import, card search and clipboard PASS')
    browser.close()
    server.shutdown()
