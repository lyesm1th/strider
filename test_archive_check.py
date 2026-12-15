import hashlib
import http.cookiejar
import io
import json
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from urllib.request import Request, build_opener, HTTPCookieProcessor
from unittest.mock import patch

import app, core, edessb, worker

ZIP_URL='https://data.gov.ua/dataset/24c0ce1c-8cc5-4f4c-9847-d713043a6a8a/resource/f33311fa-dc3f-4398-a3f1-88e7d20c8e2b/download/public_data_2026-01-01_2026-11-01.zip'

class ArchiveCheckTest(unittest.TestCase):
    def test_http_check_is_metadata_only_then_explicit_pinned_merge(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); db=root/'strider.sqlite3'; c=core.connect(db);core.init(c)
            c.execute("INSERT INTO users(id,name,password,role) VALUES(1,'operator',?,'admin')",(core.password('Test-password-123'),))
            c.commit()
            # Local user state must survive the cumulative archive merge.
            one={'document_id':'D1','object_id':'O1','title':'Склад','region':'Львівська','modified':'2026-01-05'}
            core.ingest(c,'edessb',[one])
            c.execute("UPDATE objects SET status='В роботі',priority=1,owner=1 WHERE id=1");c.commit()
            archive_io=io.BytesIO()
            with zipfile.ZipFile(archive_io,'w') as z:z.writestr('public_data_2026-01-01_2026-11-01.json','[]')
            raw=archive_io.getvalue();md5=hashlib.md5(raw).hexdigest()
            called=[];revision=['68']
            def source(url,timeout=60):
                called.append(url)
                if url==edessb.CATALOG:
                    return io.BytesIO(f'<a class="resource-url-analytics" href="{ZIP_URL}">Завантажити</a><th>Контрольна сума файлу</th><td>{md5}</td><b>{revision[0]} — чинна</b>'.encode())
                if url==ZIP_URL:
                    p=io.BytesIO(raw);p.headers={'Content-Length':str(len(raw))};return p
                raise AssertionError('Unexpected request '+url)
            def merge(conn,*_,**__):
                return core.ingest(conn,'edessb',[one,{'document_id':'D2','object_id':'O2','title':'Цех','modified':'2026-02-05'}])|{'matched':2}
            server=app.ThreadingHTTPServer(('127.0.0.1',0), app.Handler)
            task=threading.Thread(target=server.serve_forever,daemon=True)
            base='http://127.0.0.1:'+str(server.server_port)
            client=build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
            def api(path,body=None):
                req=Request(base+'/api/'+path,data=None if body is None else json.dumps(body).encode(),headers={'Content-Type':'application/json'})
                with client.open(req,timeout=5) as r:return json.load(r)
            task.start()
            try:
                with patch('core.DB',db),patch('worker.DB',db),patch('worker.reports_dir',return_value=root/'reports'),patch('edessb._archive_open',side_effect=source),patch('edessb.process',side_effect=merge) as apply:
                    api('login',{'name':'operator','password':'Test-password-123'})
                    offer=api('archive-check')
                    self.assertEqual((offer['state'],offer['version'],offer['period']['to']),('first','68','2026-11-01'))
                    self.assertEqual(called,[edessb.CATALOG])
                    self.assertIsNone(api('national')['job'])
                    queued=api('national',{'current_only':True,'archive_token':offer['token']})['job']
                    self.assertEqual(queued['state'],'queued')
                    worker.registry_tick(c,False)
                    status=api('archive-check')
                    self.assertEqual(status['state'],'current')
                    self.assertEqual(status['installed']['version'],'68')
                    self.assertEqual(dict(c.execute('SELECT status,priority,owner FROM objects WHERE id=1').fetchone()),{'status':'В роботі','priority':1,'owner':1})
                    self.assertEqual(c.execute('SELECT count(*) FROM objects').fetchone()[0],2)
                    self.assertEqual(apply.call_count,1)
                    self.assertEqual(called.count(ZIP_URL),1)
                    api('national',{'current_only':True,'archive_token':offer['token']})
                    revision[0]='69'
                    worker.registry_tick(c,False)
                    self.assertEqual(api('national')['job']['state'],'failed')
                    self.assertEqual(api('archive-check')['state'],'available')
                    self.assertEqual(called.count(ZIP_URL),1)
            finally:
                server.shutdown();server.server_close();task.join();c.close()
