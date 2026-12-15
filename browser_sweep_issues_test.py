"""Playwright smoke test: real app entry and live sweep UI (no remote requests)."""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import expect,sync_playwright
from core import connect,init,password,now,today
from edessb_details import sweep_request

with tempfile.TemporaryDirectory() as tmp:
    db=Path(tmp)/'test.sqlite3'
    c=connect(db);init(c)
    c.execute("INSERT INTO users(name,password,role) VALUES(?,?,'admin')",('tester',password('Test-password-123')))
    c.commit()
    sweep=sweep_request(c,['Львівська'],today(),today())['job']['id']
    c.execute("""INSERT INTO live_sweep_issues(sweep,region,day,number,url,error_kind,error,state,attempts,stamped)
                 VALUES(?,?,?,?,?,? ,?,'manual',5,?)""",
              (sweep,'Львівська',today(),'ЛВ012260101125','https://e-construction.gov.ua/document_detail/doc_id=124/optype=100','timeout','Реальний тестовий тайм-аут',now()))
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
            requests=[]
            row={'id':17,'number':'ЛВ012260101123','url':'https://e-construction.gov.ua/permits_doc_detail/123',
                 'region':'Львівська','day':'2026-12-01','error':'Час вичерпано','error_kind':'timeout',
                 'attempts':4,'state':'manual','can_retry':True,'can_assign':True}
            def route(r):
                if r.request.method=='POST':
                    requests.append(r.request.post_data_json)
                    r.fulfill(json={'item':row})
                elif '?after=17' in r.request.url:
                    r.fulfill(json={'items':[dict(row,id=18,number='Deferred',url='https://evil.test/no',state='deferred',can_retry=False,can_assign=False)]})
                else:r.fulfill(json={'items':[row],'next':17})
            page.route('**/api/sweep-issues*',route)
            page.get_by_text('Помилки та ручна звірка',exact=True).click()
            expect(page.locator('#issueList')).to_contain_text('Тайм-аут')
            expect(page.locator('#issueList a')).to_have_attribute('href',row['url'])
            page.click('#issueMore')
            expect(page.locator('#issueList')).to_contain_text('Deferred')
            assert page.locator('#issueList a').count()==1
            page.get_by_role('button',name='Повторити один раз').click()
            expect(page.locator('#issueStatus')).to_contain_text('повторну спробу')
            assert requests==[{'id':17,'action':'retry'}]
            page.get_by_text('Звірити і прив’язати вручну',exact=True).click()
            page.locator('[name=title]').fill('Склад')
            page.locator('[name=address]').fill('вул. Тестова, 10')
            page.locator('form[data-issue-assign] [type=checkbox]').check()
            page.get_by_role('button',name='Підтвердити прив’язку').click()
            expect(page.locator('#issueStatus')).to_contain_text('Прив’язку збережено')
            assert requests[-1]=={'id':17,'action':'assign','region':'Львівська','title':'Склад','address':'вул. Тестова, 10'}
            page.unroute('**/api/sweep-issues*',route)
            page.click('#issueRefresh')
            expect(page.locator('#issueList')).to_contain_text('Реальний тестовий тайм-аут')
            csv=page.request.get(base+'/api/sweep-issues.csv')
            assert 'ЛВ012260101125' in csv.text() and 'attachment' in csv.headers['content-disposition']
            page.get_by_text('Звірити і прив’язати вручну',exact=True).click()
            page.locator('[name=title]').fill('Склад після ручної звірки')
            page.locator('[name=address]').fill('вул. Прикладна, 25')
            page.locator('form[data-issue-assign] [type=checkbox]').check()
            page.get_by_role('button',name='Підтвердити прив’язку').click()
            expect(page.locator('#issueStatus')).to_contain_text('Прив’язку збережено')
            expect(page.locator('#issueList')).to_contain_text('немає записів')
            items=page.request.get(base+'/api/objects?region=Львівська').json()['items']
            assert items[0]['title']=='Склад після ручної звірки' and items[0]['lat'] is None
            assert not errors,errors
            print('PASS: issue panel, official allowlist, pagination, retry and confirmation through live UI')
    finally:
        proc.terminate();proc.wait(timeout=5)
