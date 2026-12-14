"""Browser regression against an isolated app and controlled registry replies."""
import os, subprocess, sys, tempfile, time
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen
from playwright.sync_api import sync_playwright, expect
from core import connect, ingest, init, password

with tempfile.TemporaryDirectory() as tmp:
    db = Path(tmp) / 'test.sqlite3'
    c = connect(db)
    init(c)
    c.execute("INSERT INTO users(name,password,role) VALUES(?,?,'manager')",
              ('tester', password('Test-password-123')))
    c.commit()
    ingest(c,'edessb',[{'document_id':'ЛВ012345678901','object_id':'L1','number':'ЛВ012345678901','title':'Тестовий склад','region':'Львівська','lat':49.8,'lon':24.0,'participants':[{'name':'ТОВ Тест','code':'12345678','role':'Замовник','entity_type':'company'}]}])
    c.close()
    base = 'http://127.0.0.1:8769'
    proc = subprocess.Popen([sys.executable, 'app.py', '--port', '8769'],
                            env=os.environ | {'STRIDER_DB': str(db)}, stdout=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                urlopen(base, timeout=1).close()
                break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError('Local server did not start')
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ.get('CHROMIUM', '/usr/bin/chromium'),
                                        headless=True, args=['--no-sandbox'])
            page = browser.new_page()
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.goto(base)
            page.locator('[name=name]').fill('tester')
            page.locator('[name=password]').fill('Test-password-123')
            page.get_by_role('button', name='Увійти').click()
            expect(page.locator('#registry')).to_be_visible()
            # Scope mismatch in history must be explicit; opening it uses its own scope.
            period = {'from':'2026-01-01', 'to':'2026-11-01'}
            def job(regions, *, cached=True, stale_metadata=False):
                import json
                stats = {'cached': True} if cached else dict(matched=0, objects=0, versions=0, unchanged=0)
                if not stale_metadata:
                    stats['archive_period'] = period
                return {'id':1, 'state':'done', 'regions':json.dumps(regions), 'stats':stats}
            history = job(['Волинська'])
            delayed = []
            hold = False
            def registry(route):
                req = route.request
                if req.method == 'POST':
                    assert req.post_data_json == {'regions':['Львівська']}
                    route.fulfill(json={'id':2})
                elif urlsplit(req.url).query == 'id=2':
                    route.fulfill(json=job(['Львівська'], cached=False) | {'id':2})
                elif hold:
                    delayed.append(route)
                else:
                    route.fulfill(json=history)
            page.route('**/api/registry*', registry)
            def open_lviv():
                page.goto(base + '?browser-test=1#' + urlencode({'region':'Львівська'}))
                page.reload()
                page.locator('#registry').click()
                expect(page.get_by_role('checkbox',name='Львівська')).to_be_checked()
            open_lviv()
            expect(page.locator('#registrystatus')).to_contain_text('2026-11-01')
            expect(page.locator('#registryresults')).to_have_text('Попередні результати · Волинська')
            page.locator('#registryresults').click()
            expect(page.locator('#registry')).to_be_visible()
            assert parse_qs(urlsplit(page.url).fragment) == {'source':['edessb'], 'region':['Волинська']}
            history = job([], stale_metadata=True)
            open_lviv()
            expect(page.locator('#registryresults')).to_have_text('Попередні результати · Уся Україна')
            expect(page.locator('#registrystatus')).to_contain_text('Період архіву не зафіксовано')
            page.locator('#registryresults').click()
            expect(page.locator('#registry')).to_be_visible()
            assert parse_qs(urlsplit(page.url).fragment) == {'source':['edessb']}
            hold = True
            open_lviv()
            page.locator('#registryform button').click()
            expect(page.locator('#registryresults')).to_have_text('Відкрити об’єкти · Львівська')
            expect(page.locator('#registrystatus')).to_contain_text('Знайдено 0')
            expect(page.locator('#registrystatus')).to_contain_text('2026-11-01')
            assert len(delayed) == 1
            with page.expect_response(lambda r: r.url.endswith('/api/registry') and r.request.method=='GET'):
                delayed[0].fulfill(json=history)
            page.evaluate('new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
            expect(page.locator('#registryresults')).to_have_text('Відкрити об’єкти · Львівська')
            page.locator('#registryresults').click()
            expect(page.locator('#registry')).to_be_visible()
            assert parse_qs(urlsplit(page.url).fragment) == {'source':['edessb'], 'region':['Львівська']}
            hold = False
            expect(page.locator('#regionalstatus')).to_contain_text('Львівська')
            expect(page.locator('#regionalstatus')).to_contain_text('у черзі: 1')
            month=page.locator('select[data-filter=added_month]')
            month.select_option(index=1)
            expect(page.locator('.item')).to_have_count(1)
            page.locator('.item').first.click()
            page.locator('#priority').click()
            expect(page.locator('#priority')).to_have_text('★ Пріоритетний')
            page.locator('#comment').click()
            expect(page.locator('#noteform textarea')).to_be_focused()
            page.locator('#noteform textarea').fill('Тестовий коментар')
            page.locator('#noteform button').click()
            expect(page.locator('#tabbody').get_by_text('Тестовий коментар',exact=True)).to_be_visible()
            page.locator('#back').click()
            page.locator('[data-queue=priority]').click()
            expect(page.locator('.item')).to_contain_text('★ Тестовий склад')
            page.locator('#registry').click()
            expect(page.locator('#nationalstatus')).to_contain_text('Першого звіту ще немає')
            page.locator('#nationalrun').click()
            expect(page.locator('#nationalstatus')).to_contain_text('Запит у черзі')
            expect(page.locator('#nationalrun')).to_be_disabled()
            page.locator('#freshportal').click()
            expect(page.locator('#freshstatus')).to_contain_text('ЄДЕССБ: у черзі')
            expect(page.locator('#freshportal')).to_be_disabled()
            page.locator('#freshchernihiv').click()
            expect(page.locator('#freshstatus')).to_contain_text('МУО: у черзі')
            page.locator('#muoobjects').click()
            expect(page.locator('#registry')).to_be_visible()
            assert parse_qs(urlsplit(page.url).fragment)['source']==['chernihiv-muo']
            hold = False
            page.unroute('**/api/registry*')
            page.close()
            assert not errors, errors
            print('PASS: national refresh, archive status, regional queue, month filter, priority, notes and race-safe registry links')
    finally:
        proc.terminate()
        proc.wait(timeout=5)
