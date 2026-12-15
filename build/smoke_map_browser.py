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
    proc=subprocess.Popen([sys.executable,'app.py','--port',str(port)],cwd=ROOT,env=os.environ|{'STRIDER_DB':str(db),'STRIDER_OFFLINE_MAP':'1'},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(30):
            try:urllib.request.urlopen(url+'/healthz',timeout=2).close();break
            except OSError:time.sleep(.15)
        with sync_playwright() as p:
            exe=os.environ.get('STRIDER_TEST_CHROMIUM')
            b=p.chromium.launch(executable_path=exe,headless=True,args=['--no-sandbox'])
            page=b.new_page(viewport={'width':1440,'height':1000});errors=[];maps=[]
            page.set_default_timeout(6000)
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('request',lambda r:maps.append(r.url) if '/api/map?' in r.url else None)
            page.goto(url+'/?desktop=1#region=%D0%92%D0%BE%D0%BB%D0%B8%D0%BD%D1%81%D1%8C%D0%BA%D0%B0')
            page.locator('[name=name]').fill('manager')
            page.locator('[name=password]').fill('temporary-test-password')
            page.get_by_role('button',name='Увійти').click()
            expect(page.locator('#viewportStatus')).to_contain_text('Об’єктів у видимій ділянці:')
            assert ''.join(page.locator('#viewportStatus').inner_text().split()).endswith('2502')
            cluster=page.get_by_role('button',name='2501 об’єктів')
            cluster.focus();cluster.press('Enter')
            expect(page.locator('#clusterState')).to_have_text('Показано 50 із 2501')
            page.get_by_role('button',name='Ще об’єкти').click()
            expect(page.locator('#clusterState')).to_have_text('Показано 100 із 2501')
            row=page.locator('#clusterRows .cluster-card').first
            expect(row).to_contain_text('Телефон підрядника: не знайдено')
            expect(row).to_contain_text('ЄДРПОУ підрядника: не знайдено')
            expect(row).to_contain_text('Тип: невідомий')
            strong=row.locator('strong').bounding_box()
            row_box=row.bounding_box()
            assert strong['width']>row_box['width']*.72 and row_box['height']<105
            row.scroll_into_view_if_needed()
            page.evaluate('()=>window.originalMap=document.querySelector("#mapcanvas svg")')
            old=page.evaluate('()=>[location.hash,scrollY]')
            row.click()
            card=page.locator('#objectDialog')
            expect(card).to_be_visible()
            expect(card.get_by_role('heading',name='Точка 0001',exact=True)).to_be_visible()
            card.get_by_role('button',name='Додати коментар').click()
            card.locator('#noteform textarea').fill('Тест без перезавантаження карти')
            page.once('dialog',lambda d:d.dismiss())
            page.keyboard.press('Escape')
            expect(card.locator('#noteform textarea')).to_have_value('Тест без перезавантаження карти')
            card.locator('#noteform button').click()
            expect(card.locator('#tabbody').get_by_text('Тест без перезавантаження карти',exact=True)).to_be_visible()
            page.keyboard.press('Escape')
            expect(card).not_to_be_visible()
            expect(page.locator('#clusterState')).to_have_text('Показано 100 із 2501')
            assert page.evaluate('()=>window.originalMap===document.querySelector("#mapcanvas svg")')
            now=page.evaluate('()=>[location.hash,scrollY]')
            assert now==old,(old,now)
            page.get_by_role('button',name='Наблизити групу').click()
            page.get_by_role('button',name='Остання точка').click()
            page.get_by_role('heading',name='Остання точка',exact=True).wait_for()
            page.get_by_role('button',name='До об’єктів',exact=False).click()
            svg=page.locator('#mapcanvas svg')
            expect(svg).to_be_visible()
            assert page.locator('#zoomIn,#zoomOut').count()==0
            expect(page.locator('#viewportStatus')).to_contain_text('Об’єктів у видимій ділянці:')
            def bounds():return list(map(float,page.locator('#bbox').input_value().split(',')))
            def at(x,y):
                return svg.evaluate('(svg,[x,y])=>{const p=svg.createSVGPoint();p.x=x;p.y=y;const m=p.matrixTransform(svg.getScreenCTM());return [m.x,m.y]}',[x,y])
            def geo(b,x,y):
                return b[1]+(b[3]-b[1])*(x-40)/520,b[0]+(b[2]-b[0])*(360-y)/320
            # Zoom is anchored under the real pointer; interface and scroll don't scale.
            old=bounds()
            x,y=160,135
            ui=page.evaluate('()=>[innerWidth,devicePixelRatio,scrollY]')
            svg.evaluate('svg=>svg.addEventListener("wheel",ev=>{const p=new DOMPoint(ev.clientX,ev.clientY).matrixTransform(svg.getScreenCTM().inverse()); window.smokeAnchor=[p.x,p.y]},{once:true})')
            page.mouse.move(*at(x,y))
            page.mouse.wheel(0,-180)
            expect(page.locator('#bbox')).not_to_have_value(','.join(map(str,old)))
            page.wait_for_function('b=>document.querySelector("#bbox").value.split(",").map(Number)[3]<b',arg=old[3])
            zoomed=bounds()
            assert zoomed[3]-zoomed[1]<old[3]-old[1]
            x,y=page.evaluate('window.smokeAnchor')
            assert max(abs(a-b) for a,b in zip(geo(old,x,y),geo(zoomed,x,y)))<1.e-8,(old,zoomed,(x,y),geo(old,x,y),geo(zoomed,x,y))
            assert page.evaluate('()=>[innerWidth,devicePixelRatio,scrollY]')==ui
            page.mouse.wheel(0,180)
            page.wait_for_function('b=>document.querySelector("#bbox").value.split(",").map(Number)[3]>b',arg=zoomed[3])
            # Drag shows live movement before pointerup, without fetching a 2,502-point list on each move.
            expect(page.locator('#viewportStatus')).to_contain_text('Об’єктів у видимій ділянці:')
            old=bounds()
            request_count=len(maps)
            page.mouse.move(*at(100,110));page.mouse.down()
            page.mouse.move(*at(200,140),steps=7)
            assert page.locator('#mapMotion').get_attribute('transform')
            assert len(maps)==request_count and bounds()==old
            page.mouse.up()
            page.wait_for_function('w=>document.querySelector("#bbox").value.split(",").map(Number)[1]<w',arg=old[1])
            assert bounds()[0]>old[0]
            assert len(maps)==request_count+1
            # Double click zooms; Home works with keyboard focus, and shell shortcuts are suppressed.
            old=bounds()
            page.mouse.dblclick(*at(90,90))
            assert bounds()[3]-bounds()[1]<old[3]-old[1]
            svg.focus();svg.press('Home')
            assert bounds()==[44,22,53,41]
            assert page.evaluate('()=>!document.body.dispatchEvent(new KeyboardEvent("keydown",{key:"+",ctrlKey:true,bubbles:true,cancelable:true}))')
            assert page.evaluate('()=>!document.body.dispatchEvent(new WheelEvent("wheel",{deltaY:100,ctrlKey:true,bubbles:true,cancelable:true}))')
            expect(page.locator('#viewportStatus')).to_contain_text('Об’єктів у видимій ділянці:')
            cluster=page.get_by_role('button',name='2501 об’єктів')
            at_marker=cluster.locator('circle').bounding_box()
            page.mouse.move(at_marker['x']+at_marker['width']/2,at_marker['y']+at_marker['height']/2)
            page.mouse.down();page.mouse.move(*at(225,125),steps=5);page.mouse.up()
            assert not page.locator('#clusterState').count()
            assert not errors,errors
            b.close()
        print('MAP_BROWSER_OK: 2502 visible, 2501 co-located, keyboard group, pagination, zoom, limit-tail card, pan')
    finally:
        proc.terminate();proc.wait(timeout=10)
