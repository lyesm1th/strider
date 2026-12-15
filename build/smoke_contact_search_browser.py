"""Verify legible document history and the normal object contact flow."""
import os,socket,subprocess,sys,tempfile,time
from pathlib import Path
from contextlib import closing
from urllib.request import urlopen
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from core import connect,init,ingest,password

with tempfile.TemporaryDirectory() as tmp:
    db=Path(tmp)/'strider.sqlite3'
    with closing(connect(db)) as c:
        init(c)
        c.execute("INSERT INTO users(name,password,role) VALUES('qa',?,'admin')",(password('strider-contact-test'),))
        c.commit()
        ingest(c,'edessb',[{'object_id':'permit:ЛВ051260709234','document_id':'ЛВ051260709234',
            'number':'ЛВ051260709234','title':'Реконструкція складських приміщень',
            'address':'Львів, вул. Зелена, 9','region':'Львівська',
            'issued':'2026-07-10','modified':'2026-07-10','type':'ЄДЕССБ · тип 2','state':'ЄДЕССБ · код 2',
            'url':'https://e-construction.gov.ua/','participants':[{'name':'ТОВ Інтербуд','code':'35774634','role':'Генпідрядник за документом'}]}])
    with socket.socket() as probe:probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
    root=f'http://127.0.0.1:{port}'
    env=os.environ|{'STRIDER_DB':str(db),'STRIDER_OFFLINE_MAP':'1','STRIDER_CRM_TEST':'1'}
    proc=subprocess.Popen([sys.executable,'app.py','--port',str(port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:urlopen(root+'/healthz',timeout=1).close();break
            except OSError:time.sleep(.1)
        else:raise RuntimeError('Test server did not start')
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get('STRIDER_TEST_CHROMIUM'),args=['--no-sandbox'])
            page=browser.new_page();errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(root)
            page.locator('[name=name]').fill('qa');page.locator('[name=password]').fill('strider-contact-test')
            page.get_by_role('button',name='Увійти').click()
            page.get_by_role('button',name='Вибрати для пошуку').click()
            page.locator('[data-bulk-id]').first.check()
            expect(page.locator('#bulkCount')).to_have_text('Вибрано 1 з 12')
            with closing(connect(db)) as c:
                assert c.execute('SELECT count(*) FROM object_contact_requests').fetchone()[0]==0
            page.locator('section.list button[data-id]').first.click()
            page.get_by_role('button',name='Документи й зміни').click()
            page.locator('#tabbody summary').click()
            version=page.locator('#tabbody details[open]')
            expect(version).to_contain_text('Львів, вул. Зелена, 9')
            expect(version).to_contain_text('ТОВ Інтербуд')
            expect(version).to_contain_text('10.07.2026')
            expect(version).to_contain_text('ЄДРПОУ 35774634')
            expect(page.locator('#tabbody pre')).to_have_count(0)
            assert 'object_id' not in version.inner_text() and 'ЄДЕССБ · тип 2' not in version.inner_text()
            page.get_by_role('button',name='Компанії й контакти').click()
            expect(page.locator('#tabbody')).to_contain_text('+380322377204')
            expect(page.get_by_role('heading',name='З кого почати')).to_be_visible()
            page.get_by_text('Договори й технічні вимоги',exact=True).click()
            expect(page.get_by_role('button',name='Перевірити знайдені джерела')).to_be_visible()
            assert not errors,errors
            expect(page.get_by_role('link',name='Досьє YouControl ↗')).to_have_attribute('href','https://youcontrol.com.ua/catalog/company_details/35774634/')
            page.get_by_text('Додати перевірений робочий контакт',exact=True).click()
            page.locator('[name=phone]').fill('+380322000001')
            page.locator('[name=email]').fill('office@example.com')
            page.locator('[name=website]').fill('https://example.com/contact')
            page.locator('[data-verify-company] [name=url]').fill('https://example.com/contact')
            page.get_by_text('Додати публічний робочий номер власника',exact=True).click()
            page.locator('[name=owner_phone]').fill('+380322000002')
            page.get_by_role('button',name='Зберегти контакт').click()
            expect(page.locator('#objectError')).to_contain_text('Підтвердіть')
            page.locator('[name=public_owner_evidence]').check()
            page.get_by_role('button',name='Зберегти контакт').click()
            expect(page.locator('#tabbody')).to_contain_text('Телефон компанії: +380322000001')
            expect(page.locator('#tabbody')).to_contain_text('Публічний робочий номер власника: +380322000002')
            expect(page.locator('#tabbody')).to_contain_text('Робоча пошта: office@example.com')
            expect(page.get_by_role('link',name='example.com',exact=True)).to_have_attribute('href','https://example.com/contact')
            expect(page.get_by_role('link',name='Знайти сайт і контакти ↗')).to_have_attribute('href',r'https://www.google.com/search?q=%2235774634%22+%D0%A2%D0%9E%D0%92+%D0%86%D0%BD%D1%82%D0%B5%D1%80%D0%B1%D1%83%D0%B4+%D0%BE%D1%84%D1%96%D1%86%D1%96%D0%B9%D0%BD%D0%B8%D0%B9+%D1%81%D0%B0%D0%B9%D1%82+%D0%BA%D0%BE%D0%BD%D1%82%D0%B0%D0%BA%D1%82%D0%B8')
            page.get_by_role('button',name='Звірити в Bitrix').click()
            expect(page.locator('[data-crm-result]')).to_contain_text('Компанію з таким ЄДРПОУ')
            btn=page.get_by_role('button',name='Знайти, до кого звернутися')
            expect(btn).to_be_enabled();btn.click()
            expect(page.locator('[data-lookup] [role=status]')).to_contain_text('Ще в черзі: 1')
            with closing(connect(db)) as c:
                assert c.execute('SELECT number FROM object_contact_requests').fetchone()[0]=='ЛВ051260709234'
                assert c.execute("SELECT count(*) FROM public_company_jobs WHERE state='queued'").fetchone()[0]==1
            assert not errors,errors
            page.get_by_role('button',name='← До об’єктів').click()
            page.locator('#bulkStart').click()
            expect(page.locator('#bulkResult summary')).to_contain_text('Об’єктів: 1')
            expect(page.locator('#bulkResult summary')).to_contain_text('нових контактів: 0')
            with closing(connect(db)) as c:
                assert c.execute('SELECT count(*) FROM contact_batch_baselines').fetchone()[0]==1
            browser.close()
    finally:proc.terminate();proc.wait(timeout=10)
print('CONTACT_UI_OK: labeled archive values, no raw codes, verified phone, targeted queue, read-only Bitrix fixture')
