"""Authenticated end-to-end review, trace, inventory and agent key lifecycle."""
from pathlib import Path
import tempfile,threading,shutil
from playwright.sync_api import sync_playwright
import app,jobs

with tempfile.TemporaryDirectory() as tmp,sync_playwright() as p:
    root=Path(tmp)
    repo=root/'example'
    shutil.copytree(jobs.HOME/'example',repo)
    (repo/'LibraryClient.cs').write_bytes((jobs.HOME/'LibraryClient.cs').read_bytes())
    jobs.git(repo,'init','-q','-b','main')
    jobs.git(repo,'add','.')
    jobs.git(repo,'-c','user.name=Test','-c','user.email=test@example.org','-c','commit.gpgSign=false','commit','-qm','mixed')
    srv=app.start_server(root/'runs',private=True)
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    browser=p.chromium.launch(executable_path=shutil.which('google-chrome') or shutil.which('chromium'))
    page=browser.new_page()
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.on('dialog',lambda dialog:dialog.accept())
    page.set_default_timeout(12000)
    def tab(name):page.locator('#tabs [data-key="'+name+'"]').click()
    def click(name):page.locator('[data-act="'+name+'"]').first.click()
    def submit(name):page.locator('form[data-action="'+name+'"] button.primary').first.click()
    def close():page.locator('#dialog form[method="dialog"] button').click()
    def fit():
        for w in (1360,390,320,820):
            page.set_viewport_size(dict(width=w,height=860))
            assert page.evaluate('document.documentElement.scrollWidth')<=w+1
    try:
        page.request.post(srv.url+'/api/login',data={'code':srv.login})
        page.goto(srv.url+'/hub')
        tab('fleet')
        page.fill('[name="csv"]','name,site,repo,branch\nCatalog,Test,'+str(repo)+',main')
        submit('bulk_preview')
        click('bulk_register')
        page.locator('td .tag',has_text='完成').first.wait_for(timeout=45000)
        fit()
        click('select')
        page.fill('input[name=q]','BOOK_INVENTORY')
        submit('search')
        page.locator('.match').first.wait_for()
        page.locator('article[data-kind=DATA] [data-act=trace]').first.click()
        page.locator('.traceSteps').get_by_text('LibraryClient.Submit',exact=True).wait_for()
        page.locator('.traceSteps').get_by_text('TReserveForm.btnReserveClick',exact=True).wait_for()
        page.select_option('select[name=mode]','flow')
        submit('trace')
        page.get_by_text('同名表須核對',exact=False).first.wait_for()
        fit()
        close()
        click('fail')
        page.fill('[name=note]','Check alias')
        submit('review')
        page.locator('.evidence .fail').first.wait_for()
        click('pass')
        submit('review')
        page.locator('.evidence .pass').first.wait_for()
        click('feedback')
        page.get_by_text('Check alias',exact=True).wait_for()
        close()
        tab('quality')
        page.get_by_text('人工審核與待修正項目',exact=True).wait_for()
        fit()
        tab('agents')
        page.fill('input[name=label]','Local test')
        submit('agent_create')
        page.locator('#dialog pre').wait_for()
        assert page.locator('#dialog pre').inner_text().startswith('cc5_')
        close()
        click('agent_revoke')
        page.get_by_text('已撤銷',exact=True).wait_for()
        fit()
        assert not errors,errors
        print('Fleet import, trace from table to C# and Delphi, feedback, scoped key lifecycle PASS')
    finally:
        print('Script errors:',errors)
        if errors or __import__('sys').exc_info()[0]:
            print('Status:',page.locator('#status').text_content())
            print('Headings:',page.locator('h2').all_text_contents())
        browser.close()
        srv.shutdown()
