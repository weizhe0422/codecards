"""Optional browser smoke tests for the generated GitHub Pages site."""
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from functools import partial
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright
import shutil,os

def check_sql_examples(page):
    assert page.locator('#sqlCase option').count()==19
    page.locator('#sqlCase').select_option('3')
    assert 'ZX_LOT_EVT' in page.locator('#sqlTables').inner_text()
    assert page.locator('#sqlStatus').inner_text()
    page.locator('#sqlCase').select_option('18')
    assert 'MERGE INTO' in page.locator('#sqlText').inner_text()
    assert 'PROD.ZX_LOT_EVT' in page.locator('#sqlTables').inner_text()
    assert 'SYS_A' in page.locator('#sqlTables [data-write]').inner_text()
    for lang in ['delphi','plsql','csharp']:
        page.locator('#sqlLanguage').select_option(lang)
        for n in range(19):
            page.locator('#sqlCase').select_option(str(n))
            assert 'ZX_LOT_EVT' in page.locator('#sqlTables').inner_text()
    print('57 SQL examples, interpolated parameter and MERGE PASS',page.url)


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
        check_sql_examples(page)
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
        assert 'codecards_trace' in page.locator('#expert').text_content()
        assert page.locator('#overview table tbody tr').count()==10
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
    for width in (1360,390,900,320):
        page=browser.new_page(viewport={'width':width,'height':900})
        errors=[]
        page.on('pageerror',lambda exc:errors.append(str(exc)))
        page.set_default_timeout(6000)
        page.goto(url+'#install')
        commands=page.locator('.command code').all_text_contents()
        page.locator('#zip').click()
        page.locator('#language').click()
        page.wait_for_url(url+'en/index.html#zip')
        assert page.locator('#offline').is_visible()
        assert commands==page.locator('.command code').all_text_contents()
        page.goto(url)
        page.wait_for_url(url+'en/')
        check_sql_examples(page)
        page.locator('[data-case=write]').click()
        assert 'restart' in page.locator('#safetyText').inner_text()
        page.locator('[data-layer=error]').click()
        assert 'stock' in page.locator('#fact').inner_text()
        page.locator('#zip').click()
        page.locator('#safetyLink').click()
        page.wait_for_url(url+'en/guide.html#guard')
        page.locator('#language').click()
        page.wait_for_url(url+'guide.html#guard')
        page.locator('#language').click()
        page.wait_for_url(url+'en/guide.html#guard')
        page.locator('#search').fill('api-key')
        page.locator('#search').press('Enter')
        page.wait_for_url('**/en/guide.html#llm')
        assert 'codecards_trace' in page.locator('#expert').text_content()
        assert page.locator('#overview tbody tr').count()==10
        page.goto(url+'en/team.html')
        page.locator('#map').click()
        assert 'stock' in page.locator('#policy p').inner_text()
        page.locator('#links button').first.click()
        assert page.locator('#name').inner_text()=='PKG_BOOK.RESERVE'
        for name in ['index','guide','team','studio','demo','flow']:
            page.goto(url+'en/'+name+'.html?v=1')
            page.locator('#language').wait_for()
            if name=='studio':
                page.locator('#nav button').first.wait_for()
                if width==1360:
                    assert page.locator('#detect').is_checked()
                    page.locator('[data-lang=pas]').uncheck()
                    assert not page.locator('#pasOptions').is_visible()
                    page.locator('#detect').check()
                    page.locator('#nav [data-act=cards]').click()
                    for action, selector in [('sample','#list'),('parser','#cvStats'),('semantic','#cards')]:
                        page.locator('[data-act='+action+']').first.click()
                        frame=page.frame_locator('#pop iframe')
                        frame.locator('html[lang=en]').wait_for(state='attached')
                        frame.locator(selector+' > *').first.wait_for(state='attached')
                        if action=='parser':
                            frame.locator('#cvKind').select_option('cs')
                            assert 'Roslyn' in frame.locator('#cvInfo').inner_text()
                        if action=='sample':
                            assert 'LibraryClient' in frame.locator('#list').inner_text()
                        page.locator('[data-act=close]').click()
            if name=='flow':
                page.locator('#focus').wait_for()
            assert page.locator('html').get_attribute('lang')=='en'
            assert page.locator('#language').bounding_box()['x']>=0
            size=page.evaluate('document.documentElement.scrollWidth')
            print('Page size',name,width,size,flush=True)
            if size>width+1:
                print(page.evaluate("""Array.from(document.querySelectorAll('body *')).filter(e=>e.getBoundingClientRect().right>innerWidth+1).slice(0,6).map(e=>[e.tagName,e.className,e.getBoundingClientRect().right])"""))
            assert size<=width+1,(name,width,size)
            page.locator('#language').click()
            page.wait_for_url(url+name+'.html?v=1')
            assert page.locator('html').get_attribute('lang')=='zh-Hant'
        assert not errors,errors
        page.close()
        print('Bilingual tour PASS',width)
    browser.close()
    server.shutdown()
