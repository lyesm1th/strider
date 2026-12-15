"""Real local CRM HTTP and browser flow; the test adapter never calls Bitrix."""
import os,socket,sqlite3,subprocess,sys,tempfile,time
from pathlib import Path
from urllib.request import urlopen
from contextlib import closing
from playwright.sync_api import expect,sync_playwright
from core import connect,init,password
from test_object_photos import JPEG

with tempfile.TemporaryDirectory() as d:
 root=Path(d);db=root/'real.sqlite3';photo_id='abcdef'*5+'12'
 with closing(connect(db)) as c:
  init(c);c.execute("INSERT INTO users(id,name,password,role) VALUES(1,'testadmin',?,'admin'),(2,'testmanager',?,'manager')",(password('Fixture-test-2026'),password('Fixture-test-2026')))
  c.execute("INSERT INTO objects(id,source,official_id,title,address,region,lat,lon) VALUES(1,'fixture','unique','Склад для тесту','Умовна вул. 1','Львівська',49.9,24.2)")
  c.commit()
 with closing(sqlite3.connect(root/'media.sqlite3')) as m:
  m.execute('CREATE TABLE photos(id TEXT PRIMARY KEY,oid,source,official_id,uploader,created,bytes,image)')
  m.execute("INSERT INTO photos VALUES(?,1,'fixture','unique',2,'2026-12-14T00:00Z',?,?)",(photo_id,len(JPEG),JPEG));m.commit()
 with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
 base=f'http://127.0.0.1:{port}'
 proc=subprocess.Popen([sys.executable,'app.py','--port',str(port)],env=os.environ|{'STRIDER_DB':str(db),'STRIDER_OFFLINE_MAP':'1','STRIDER_CRM_TEST':'1'},stdout=subprocess.DEVNULL)
 try:
  for _ in range(40):
   try:urlopen(base+'/healthz',timeout=1).close();break
   except OSError:time.sleep(.1)
  else:raise RuntimeError('Тестовий сервер не стартував')
  with sync_playwright() as p:
   browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),headless=True,args=['--no-sandbox'])
   page=browser.new_page(viewport={'width':1280,'height':880});problems=[]
   page.on('pageerror',lambda e:problems.append(str(e)))
   page.goto(base)
   page.locator('[name=name]').fill('testmanager');page.locator('[name=password]').fill('Fixture-test-2026')
   page.get_by_role('button',name='Увійти',exact=True).click()
   page.get_by_text('Склад для тесту',exact=True).click()
   page.get_by_role('button',name='Взяти в роботу').click()
   page.locator('#crm-export').click()
   page.locator('#crm-draft [name=name]').fill('Тестовий контакт')
   page.locator('#crm-draft [name=phone]').fill('+380500000000')
   page.locator('[name=photo_id]').check();page.locator('[name=approved]').check()
   page.get_by_role('button',name='Попередній перегляд').click()
   page.get_by_text('Що буде передано').wait_for()
   page.locator('#crm-decision input[type=radio][value=create]').check()
   page.locator('#crm-decision input[type=checkbox]').check()
   page.get_by_role('button',name='Виконати тестову передачу').click()
   expect(page.get_by_text('Фото: Передано',exact=True)).to_be_visible()
   page.get_by_role('button',name='Закрити',exact=True).click()
   page.locator('#crm-export').click()
   expect(page.get_by_text('Фото: Передано',exact=True)).to_be_visible()
   assert not problems,problems
   with closing(connect(db)) as c:
    assert c.execute("select count(*) from crm_handoffs where state='attached'").fetchone()[0]==1
    assert c.execute('select status from objects').fetchone()[0]=='В роботі'
   print('PASS: claim, manual contact, select photograph, preview, confirm fake handoff and confirmed receipt on reopen')
 finally:
  proc.terminate();proc.wait(timeout=5)
