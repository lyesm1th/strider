"""Playwright smoke test: real app entry and live sweep UI (no remote requests)."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import expect,sync_playwright
from core import connect,init,password

with tempfile.TemporaryDirectory() as tmp:
    db=Path(tmp)/'test.sqlite3'
    c=connect(db);init(c)
    c.execute("INSERT INTO users(name,password,role) VALUES(?,?,'admin')",('tester',password('Test-password-123')))
    c.commit();c.close()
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
            page.locator('#registry').click()
            expect(page.locator('#sweepstatus')).to_contain_text('Живого оновлення ще немає')
            page.get_by_role('checkbox',name='Львівська',exact=True).check()
            page.get_by_role('checkbox',name='Волинська',exact=True).check()
            page.locator('#sweeprun').click()
            expect(page.locator('#sweepstatus')).to_contain_text('0/2 областей')
            expect(page.locator('#sweeprun')).to_be_disabled()
            data=page.request.get(base+'/api/live-sweep').json()
            assert data['job']['regions']==['Волинська','Львівська']
            assert page.request.get(base+'/api/national').json()['job'] is None
            page.get_by_text('Результати по областях').click()
            expect(page.locator('#sweepareas')).to_contain_text('Волинська')
            expect(page.locator('#sweepareas')).to_contain_text('Львівська')
            page.locator('#freshobjects').click()
            expect(page.locator('#registry')).to_be_visible()
            assert 'feed=portal' in page.url
            page.locator('#registry').click()
            token='a'*64
            page.route('**/api/archive-check',lambda route:route.fulfill(json={'state':'first','version':'68','period':{'from':'2026-01-01','to':'2026-11-01'},'installed':None,'token':token}))
            expect(page.locator('#currentarchive')).to_be_disabled()
            page.locator('#checkarchive').click()
            expect(page.locator('#archivemetadata')).to_contain_text('Версія 68')
            assert page.request.get(base+'/api/national').json()['job'] is None
            page.locator('#currentarchive').click()
            expect(page.locator('#nationalstatus')).to_contain_text('Запит у черзі')
            expect(page.locator('#sweepstatus')).to_contain_text('очікує завершення імпорту архіву')
            assert page.request.get(base+'/api/national').json()['job']['auto']==2
            assert page.request.get(base+'/api/national').json()['job']['stats']['requested_archive_token']==token
            page.locator('#yearobjects').click()
            expect(page.locator('#registry')).to_be_visible()
            assert 'issued_from=' in page.url and 'issued_to=' in page.url
            assert not errors,errors
            print('PASS: real app sends selected oblasts to live sweep, not archive, and exposes progress')
    finally:
        proc.terminate();proc.wait(timeout=5)
