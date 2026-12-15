"""Real integrated road map with intercepted tiles; no automated probing of public tile servers."""
import base64,os,socket,subprocess,sys,tempfile,time,urllib.request
from contextlib import closing
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from core import connect,init,password

PNG=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jf2sAAAAASUVORK5CYII=')
with tempfile.TemporaryDirectory() as tmp:
    db=Path(tmp)/'road.sqlite3'
    with closing(connect(db)) as c:
        init(c)
        c.execute("INSERT INTO users(name,password,role) VALUES('manager',?,'manager')",(password('road-test-password-long'),))
        c.executemany("INSERT INTO objects(source,official_id,title,region,category,lat,lon) VALUES('test',?,?,'Львівська','Комерція',49.83,24.02)",
                      [('one','Місцевий об’єкт один'),('two','Місцевий об’єкт два')])
        c.commit()
    with socket.socket() as probe:
        probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
    base=f'http://127.0.0.1:{port}'
    env=os.environ|{'STRIDER_DB':str(db)};env.pop('STRIDER_OFFLINE_MAP',None)
    proc=subprocess.Popen([sys.executable,'app.py','--port',str(port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:urllib.request.urlopen(base+'/healthz',timeout=1).close();break
            except OSError:time.sleep(.1)
        else:raise RuntimeError('Server did not start')
        with sync_playwright() as p:
            b=p.chromium.launch(executable_path=os.environ.get('STRIDER_TEST_CHROMIUM'),headless=True,args=['--no-sandbox'])
            context=b.new_context(viewport={'width':1440,'height':960})
            seen=[];broken=[False]
            def tiles(r):
                seen.append((r.request.url,r.request.all_headers().get('referer')))
                if broken[0]:r.abort()
                else:r.fulfill(status=200,content_type='image/png',headers={'Cache-Control':'public, max-age=604800'},body=PNG)
            context.route('https://tile.openstreetmap.org/**',tiles)
            page=context.new_page();errors=[];page.on('pageerror',lambda exc:errors.append(str(exc)))
            page.goto(base+'/?desktop=1#map_view=49.35,23.35,50.25,24.70')
            page.locator('[name=name]').fill('manager');page.locator('[name=password]').fill('road-test-password-long')
            page.get_by_role('button',name='Увійти').click()
            expect(page.locator('#roadMap')).to_be_visible()
            expect(page.locator('#mapModeStatus')).to_have_text('Дорожня карта · дороги й вулиці')
            expect(page.locator('#roadMap .leaflet-control-attribution')).to_contain_text('OpenStreetMap')
            assert seen and all(ref==base+'/' for _,ref in seen),seen
            assert all('?' not in u and 'manager' not in u and '49.83' not in u for u,_ in seen)
            root=page.locator('.workspace .split')
            page.locator('#mapExpand').click()
            expect(root).to_have_class('split map-extended')
            expect(root.locator('section.list')).not_to_be_visible()
            page.locator('#mapExpand').click()
            expect(root.locator('section.list')).to_be_visible()
            zoom=page.evaluate('roadMap.getZoom()')
            pixel_ratio=page.evaluate('devicePixelRatio')
            box=page.locator('#roadMap').bounding_box()
            page.mouse.move(box['x']+box['width']*.52,box['y']+box['height']*.52)
            page.mouse.wheel(0,-174)
            page.wait_for_function('z=>roadMap.getZoom()>z',arg=zoom)
            assert page.evaluate('devicePixelRatio')==pixel_ratio
            g=page.get_by_role('button',name='2 об’єктів')
            g.click()
            expect(page.locator('#clusterState')).to_have_text('Показано 2 із 2')
            page.locator('#clusterRows').get_by_role('button',name='Місцевий об’єкт один').click()
            expect(page.locator('#objectDialog')).to_be_visible()
            current_extent=page.evaluate('JSON.stringify(readRoadExtent(roadMap))')
            expect(page.locator('#picker-road .leaflet-control-attribution')).to_contain_text('OpenStreetMap')
            expect(page.locator('#picker-state')).to_have_text('')
            expect(page.locator('#picker-osm')).to_have_attribute('href','https://www.openstreetmap.org/?mlat=49.83&mlon=24.02#map=17/49.83/24.02')
            picker=page.locator('#picker-road')
            picker.scroll_into_view_if_needed()
            expect(picker.locator('.leaflet-overlay-pane path')).to_have_count(1)
            picker.click(position={'x':215,'y':145})
            expect(page.locator('#picker-note')).to_contain_text('ще не збережена')
            expect(picker.locator('.leaflet-overlay-pane path')).to_have_count(2)
            assert page.locator('#pointform input[name=lat]').input_value()!='49.83'
            assert current_extent==page.evaluate('JSON.stringify(readRoadExtent(roadMap))')
            page.on('dialog',lambda d:d.accept())
            page.keyboard.press('Escape')
            expect(page.locator('#picker-road')).to_have_count(0)
            expect(page.locator('#clusterState')).to_have_text('Показано 2 із 2')
            page.get_by_role('button',name='Офлайн-схема').click()
            expect(page.locator('#mapcanvas .interactive-map')).to_be_visible()
            broken[0]=True
            # Fresh context avoids decoded image cache serving successful test tiles.
            outage=b.new_context(storage_state=context.storage_state(),viewport={'width':1440,'height':960})
            outage.add_init_script("localStorage.setItem('strider.basemap','road')")
            outage.route('https://tile.openstreetmap.org/**',tiles)
            failing=outage.new_page()
            failing.on('pageerror',lambda exc:errors.append(str(exc)))
            failing.goto(base+'/?desktop=1#map_view=49.35,23.35,50.25,24.70')
            expect(failing.locator('#mapModeStatus')).to_contain_text('Дорожня карта недоступна',timeout=12000)
            expect(failing.locator('#mapcanvas .interactive-map')).to_be_visible()
            expect(failing.locator('#viewportStatus')).to_contain_text('Об’єктів у видимій ділянці:')
            failing.locator('section.list button[data-id]').first.click()
            expect(failing.locator('#picker-state')).to_contain_text('Дорожня карта не завантажилась',timeout=12000)
            expect(failing.locator('#picker-road')).not_to_be_visible()
            expect(failing.locator('#picker-osm')).to_be_visible()
            assert not errors,errors
            b.close()
            print('ROAD_BROWSER_OK: tiles, origin attribution/privacy, wheel zoom, local cluster, object dialog, auto offline fallback')
    finally:
        proc.terminate();proc.wait(timeout=10)
