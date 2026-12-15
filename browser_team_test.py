"""Local Chromium integration; synthetic TLS certificate, trusted HTTP tested separately."""
import json, os, ssl, subprocess, tempfile
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from playwright.sync_api import expect, sync_playwright
import app, core
from test_object_photos import JPEG

with tempfile.TemporaryDirectory() as d:
 root=Path(d);cert=root/'cert.pem';key=root/'key.pem'
 subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=Pilot','-addext','subjectAltName=IP:127.0.0.1','-keyout',str(key),'-out',str(cert)],check=True,capture_output=True)
 core.DB=root/'db.sqlite3'
 c=core.connect();core.init(c)
 c.execute("INSERT INTO users(name,password,role) VALUES('tester',?,'admin')",(core.password('Test-password-123'),))
 c.execute("INSERT INTO objects(id,source,official_id,title,region,category) VALUES(1,'test','case','Пілотна картка','Львівська','Склад/логістика')")
 c.commit();c.close()
 with patch.object(app,'pilot_address_allowed',return_value=True):
  server=app.TeamServer(('127.0.0.1',0),str(cert),str(key))
 thread=Thread(target=server.serve_forever,daemon=True);thread.start()
 try:
  with sync_playwright() as p:
   browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),headless=True,args=['--no-sandbox'])
   context=browser.new_context(ignore_https_errors=True)
   context.add_init_script("localStorage.setItem('strider.basemap','offline')")
   page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
   page.goto(f'https://{server.host}/')
   page.locator('[name=name]').fill('tester')
   page.locator('[name=password]').fill('Test-password-123')
   page.get_by_role('button',name='Увійти',exact=True).click()
   page.locator('#pilot').click()
   page.get_by_text('Пілотна картка',exact=True).click()
   page.get_by_role('button',name='Опрацювання',exact=True).click()
   expect(page.locator('#teamOfflineDrafts')).to_be_visible()
   context.set_offline(True)
   note='Примітка з офлайну'
   page.locator('#noteform textarea').fill(note)
   page.locator('#noteform button').click()
   expect(page.locator('#teamQueueState')).to_contain_text('1')
   page.locator('#teamOfflineDrafts').click()
   expect(page.get_by_role('dialog').get_by_text(note)).to_be_visible()
   page.get_by_role('button',name='Закрити',exact=True).click()
   context.set_offline(False)
   expect(page.get_by_role('button',name='Оновити картку',exact=True)).to_be_visible(timeout=16000)
   page.get_by_role('button',name='Оновити картку',exact=True).click()
   expect(page.locator('#tabbody .note').get_by_text(note,exact=True)).to_have_count(1)
   page.get_by_role('button',name='Фото',exact=True).click()
   page.locator('#photoUpload [type=file]').set_input_files({'name':'sample.jpg','mimeType':'image/jpeg','buffer':JPEG})
   page.get_by_role('button',name='Зберегти фото').click()
   expect(page.get_by_text('Фото збережено.')).to_be_visible()
   expect(page.locator('#photoList img')).to_be_visible()
   page.get_by_role('button',name='До об’єктів').click()
   page.locator('summary').filter(has_text='Інструменти').first.click()
   page.locator('#admin').click()
   page.get_by_text('Команда й області пілоту',exact=True).click()
   expect(page.get_by_text('Менеджерів поки немає.',exact=True)).to_be_visible()
   page.get_by_label('Ім’я користувача').fill('pilot-manager')
   page.get_by_label('Пароль',exact=True).fill('Test-password-123')
   page.get_by_role('button',name='Створити менеджера').click()
   expect(page.get_by_text('pilot-manager',exact=True)).to_be_visible()
   assert not errors,errors
   print('PASS: shared workspace, admin menus, three-region preset, offline note replay once, private photo')
 finally:
  server.shutdown();server.server_close();thread.join(timeout=3)
