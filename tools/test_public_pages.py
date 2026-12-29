"""Optional browser smoke tests for the generated GitHub Pages site."""
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from functools import partial
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright
import shutil,os

root=Path(__file__).resolve().parent.parent
handler=partial(SimpleHTTPRequestHandler,directory=str(root/'docs'))
with ThreadingHTTPServer(('127.0.0.1',0),handler) as server,sync_playwright() as p:
    Thread(target=server.serve_forever,daemon=True).start()
    url='http://127.0.0.1:'+str(server.server_port)+'/'
    browser=p.chromium.launch(executable_path=shutil.which('google-chrome') or None)
    for width in (1360,390,900,320):
        page=browser.new_page(viewport={'width':width,'height':900})
        errors=[]
        page.on('pageerror',lambda exc:errors.append(str(exc)))
        page.set_default_timeout(8000)
        page.goto(url)
        page.wait_for_timeout(1300)
        if width in (1360,390) and os.environ.get('CAPTURE_HOME'):
            page.screenshot(path='/tmp/home-'+str(width)+'.jpg',quality=80)
        assert page.evaluate('document.documentElement.scrollWidth')<=width+1
        assert page.locator('#laser').get_attribute('opacity')=='0'
        assert page.locator('#online').is_visible()
        for layer,line in [('data','L6'),('error','L8–9'),('code','L2–17')]:
            button=page.locator('[data-layer="'+layer+'"]')
            button.click()
            assert button.get_attribute('aria-pressed')=='true'
            assert line in page.locator('#where').inner_text()
        page.emulate_media(reduced_motion='reduce')
        page.locator('[data-layer="error"]').focus()
        page.keyboard.press('Enter')
        assert '庫存' in page.locator('#fact').inner_text()
        assert page.locator('#laser').get_attribute('opacity')=='0'
        page.locator('#proof').click()
        page.locator('#focus').wait_for()
        assert 'E042' in page.locator('#focus').inner_text()
        page.goto(url)
        for case,word in [('write','重啟'),('unknown','引用'),('explain','E042')]:
            page.locator('[data-case='+case+']').click()
            assert word in page.locator('#safetyText').inner_text()
        page.locator('#zip').click()
        assert page.locator('#cmdParts').is_visible()
        for platform in ('Mac','Ubuntu'):
            assert page.locator('a[href$="-'+platform+'.zip"]').count()==1
        assert page.evaluate('document.documentElement.scrollWidth')<=width+1
        if width in (900,320):
            print('Responsive landing and reduced motion PASS',width)
            assert not errors,errors
            page.close()
            continue
        page.locator('header a[href="guide.html"]').click()
        if os.environ.get("CAPTURE_HOME"):
            page.screenshot(path="/tmp/home-"+str(width)+".jpg",quality=80)
        page.locator('#search').fill('api-key')
        page.locator('#search').press('Enter')
        page.wait_for_url('**/guide.html#llm')
        assert 'Authorization: Bearer' in page.locator('#llm').inner_text()
        assert page.evaluate('document.documentElement.scrollWidth')<=width+1
        assert page.locator('#overview table tbody tr').count()==7
        assert page.locator('#links a[href="document-links.csv"]').count()==1
        page.goto(url)
        page.locator('#curl').click()
        assert page.locator('#online').is_visible()
        page.locator('#chooseZip').click()
        assert page.locator('#offline').is_visible()
        assert page.locator('#cmdParts').inner_text()=='sh offline/install.sh'
        assert page.evaluate('document.documentElement.scrollWidth')<=width+1
        page.locator('.hero a[href="team.html"]').click()
        assert page.locator('#name').inner_text()=='E042'
        assert 'raise_application_error' in page.locator('#snippet').inner_text()
        assert page.locator('#list button').count()==6
        page.locator('#map').click()
        assert page.locator('#policy p').is_visible()
        page.locator('#links button').first.click()
        assert page.locator('#name').inner_text()=='PKG_BOOK.RESERVE'
        assert not page.locator('#policy').is_visible()
        page.locator('#links button').filter(has_text='BOOK_INVENTORY').first.click()
        assert page.locator('#name').inner_text()=='BOOK_INVENTORY'
        page.locator('#search').fill('E042')
        assert page.locator('#policy').is_visible()
        page.locator('#map').click()
        assert not page.locator('#policy').is_visible()
        page.locator('#clear').click()
        assert page.evaluate('document.documentElement.scrollWidth')<=width+1
        page.locator('nav a[href^="flow.html"]').click()
        page.locator('a[href="team.html"]').click()
        page.locator('nav a[href="studio.html"]').click()
        page.locator('#nav button').first.wait_for()
        page.locator('a.tour').click()
        assert page.locator('#name').inner_text()=='E042'
        assert not errors,errors
        print('Public tour, navigation and ZIP tabs PASS',width)
        page.close()
    browser.close()
    server.shutdown()
