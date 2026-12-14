"""Browser acceptance for clustering, zoom, drill-down and object-card navigation."""
import os,socket,subprocess,sys,tempfile,time,urllib.request
from contextlib import closing
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from core import connect,init,password

with tempfile.TemporaryDirectory() as td:
    db=Path(td)/'strider.sqlite3'
    with closing(connect(db)) as c:
        init(c)
        c.execute("INSERT INTO users(name,password,role) VALUES('manager',?,'manager')",(password('temporary-test-password'),))
        c.executemany("INSERT INTO objects(source,official_id,title,region,lat,lon) VALUES('test',?,?,'Волинська',48.5,31.5)",((str(i),f'Точка {i:04d}') for i in range(1,2502)))
        c.execute("INSERT INTO objects(source,official_id,title,region,lat,lon) VALUES('test','last','Остання точка','Волинська',48.8,32.35)")
        c.execute("INSERT INTO objects(source,official_id,title,region,lat,lon) VALUES('test','other','Інша область','Львівська',48.6,31.6)")
        c.commit()
    with socket.socket() as s:
        s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    url=f'http://127.0.0.1:{port}'
    proc=subprocess.Popen([sys.executable,'app.py','--port',str(port)],cwd=ROOT,env=os.environ|{'STRIDER_DB':str(db)},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(30):
            try:urllib.request.urlopen(url+'/healthz',timeout=2).close();break
            except OSError:time.sleep(.15)
        with sync_playwright() as p:
            exe=os.environ.get('STRIDER_TEST_CHROMIUM')
            b=p.chromium.launch(executable_path=exe,headless=True,args=['--no-sandbox'])
            page=b.new_page(viewport={'width':1440,'height':1000});errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(url+'/#region=%D0%92%D0%BE%D0%BB%D0%B8%D0%BD%D1%81%D1%8C%D0%BA%D0%B0')
            page.locator('[name=name]').fill('manager')
            page.locator('[name=password]').fill('temporary-test-password')
            page.get_by_role('button',name='Увійти').click()
            expect(page.locator('#viewportStatus')).to_contain_text('Об’єктів у видимій ділянці:')
            assert ''.join(page.locator('#viewportStatus').inner_text().split()).endswith('2502')
            cluster=page.get_by_role('button',name='2501 об’єктів',exact=True)
            cluster.focus();cluster.press('Enter')
            expect(page.locator('#clusterState')).to_have_text('Показано 50 із 2501')
            page.get_by_role('button',name='Ще об’єкти').click()
            expect(page.locator('#clusterState')).to_have_text('Показано 100 із 2501')
            page.get_by_role('button',name='Наблизити групу').click()
            page.get_by_role('button',name='Остання точка',exact=True).click()
            page.get_by_role('heading',name='Остання точка',exact=True).wait_for()
            page.get_by_role('button',name='До об’єктів',exact=False).click()
            page.get_by_role('button',name='Зменшити масштаб').wait_for()
            old=page.locator('#bbox').input_value()
            box=page.locator('#mapcanvas svg').bounding_box()
            page.mouse.move(box['x']+20,box['y']+30);page.mouse.down()
            page.mouse.move(box['x']+150,box['y']+100,steps=5);page.mouse.up()
            assert page.locator('#bbox').input_value()!=old
            expect(page.locator('#viewportStatus')).to_contain_text('Об’єктів у видимій ділянці:')
            assert not errors,errors
            b.close()
        print('MAP_BROWSER_OK: 2502 visible, 2501 co-located, keyboard group, pagination, zoom, limit-tail card, pan')
    finally:
        proc.terminate();proc.wait(timeout=10)
