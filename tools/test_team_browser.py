from pathlib import Path
from playwright.sync_api import sync_playwright
import tempfile,threading,subprocess,app,shutil
with tempfile.TemporaryDirectory() as tmp,sync_playwright() as p:
 root=Path(tmp);repo=root/'demo'
 shutil.copytree('example',repo)
 def git(*args):subprocess.run(['git',*args],cwd=repo,check=True)
 git('init','-q','-b','main')
 git('add','.')
 git('-c','user.name=demo','-c','user.email=demo@example.org','commit','-qm','demo')
 s=app.start_server(root/'test',private=True)
 threading.Thread(target=s.serve_forever,daemon=True).start()
 b=p.chromium.launch(executable_path=shutil.which('google-chrome'),args=['--no-sandbox'])
 page=b.new_page()
 errors=[]
 page.on("pageerror",lambda e:errors.append(str(e)))
 page.set_default_timeout(12000)
 page.request.post(s.url+'/api/login',data={'code':s.login})
 page.goto(s.url+'/hub')
 page.fill('[name=name]','Library')
 page.fill('[name=site]','Local')
 page.fill('[name=repo]',str(repo))
 page.click('text=加入並索引')
 page.wait_for_timeout(1000)
 page.wait_for_selector("text=完成",timeout=30000)
 page.click('text=工單與卡片')
 page.wait_for_timeout(550)
 page.click('text=對應文件 >> nth=0')
 page.fill('[name=title]','Demo Manual')
 page.fill('[name=url]','https://example.com/demo')
 page.click('text=儲存對應')
 page.wait_for_selector('text=Demo Manual')
 for t in ['建卡品質','文件對應','共用規則','帳號權限','工單與卡片']:
  page.locator('nav').get_by_text(t).click()
  page.wait_for_timeout(210)
 page.set_viewport_size({'width':390,'height':850})
 assert page.evaluate('document.body.scrollWidth')<=390
 assert not errors,errors
 print("Studio browser test PASS")
 b.close()
 s.shutdown()
