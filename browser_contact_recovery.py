"""Playwright smoke test: real app entry and live sweep UI (no remote requests)."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import expect,sync_playwright
from core import connect,init,password,ingest,now
from edessb_details import contact_worker_status,regional_tick
from unittest.mock import patch

with tempfile.TemporaryDirectory() as tmp:
    db=Path(tmp)/'test.sqlite3'
    c=connect(db);init(c)
    c.execute("INSERT INTO users(name,password,role) VALUES(?,?,'admin')",('tester',password('Test-password-123')))
    c.commit()
    permit='ЛВ051260709234'
    ingest(c,'edessb',[dict(document_id=permit,object_id=permit,number=permit,title='Тестовий склад',region='Львівська')])
    c.close()
    base='http://127.0.0.1:8769'
    proc=subprocess.Popen([sys.executable,'app.py','--port','8769'],env=os.environ|{'STRIDER_DB':str(db),'STRIDER_OFFLINE_MAP':'1'},stdout=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:urlopen(base+'/healthz',timeout=1).close();break
            except OSError:time.sleep(.1)
        else:raise RuntimeError('Local test app did not start')
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),headless=True,args=['--no-sandbox'])
            page=browser.new_page()
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(base)
            page.locator('[name=name]').fill('tester')
            page.locator('[name=password]').fill('Test-password-123')
            page.get_by_role('button',name='Увійти').click()
            page.get_by_text('Тестовий склад',exact=True).click()
            page.get_by_role('button',name='Компанії й контакти').click()
            page.get_by_role('button',name='Знайти, до кого звернутися').click()
            panel=page.locator('[data-lookup]')
            expect(panel.get_by_role('status')).to_contain_text('фоновий пошук не відповідає')
            expect(panel.get_by_role('button',name='Перевірити стан пошуку')).to_be_enabled()
            c=connect(db)
            contact_worker_status(c,now(),'contacts')
            with patch('edessb_details.fetch',return_value={'url':'https://e-construction.gov.ua/permits_doc_detail/99','companies':[],'people':[]}):
                assert regional_tick(c,target_only=True)
            c.close()
            panel.get_by_role('button',name='Перевірити стан пошуку').click()
            expect(panel.get_by_role('status')).to_contain_text('Перевірено документів: 1')
            assert not errors,errors
            print('PASS: real app reports missing worker instead of disabling refresh, then shows fixture completion')
    finally:
        proc.terminate();proc.wait(timeout=5)
