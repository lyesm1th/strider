"""Pilot workspace over HTTPS, private media and credential-free recovery."""
import base64, contextlib, http.cookiejar, json, os, shutil, socket, ssl, subprocess, sys, tempfile, time, unittest, urllib.error, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from threading import Thread
import app,core,ipaddress
from cloud_backup import database_path, export_portable, restore_portable_profile
from core import connect, init, password
from test_object_photos import JPEG

def available_port(ip):
    with socket.socket() as s:
        s.bind((ip,0))
        return s.getsockname()[1]

class TeamPilotTest(unittest.TestCase):
    def test_six_participants_shared_card_and_restore(self):
        if not shutil.which('openssl'):self.skipTest('openssl unavailable')
        self.assertFalse(app.pilot_address_allowed(ipaddress.ip_address('127.0.0.1')))
        self.assertFalse(app.pilot_address_allowed(ipaddress.ip_address('8.8.8.8')))
        self.assertTrue(app.pilot_address_allowed(ipaddress.ip_address('192.168.0.20')))
        ip='127.0.0.1'
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);home=root/'host';db=database_path(home);cert=root/'cert.pem';key=root/'key.pem'
            env=os.environ|{'STRIDER_DB':str(db)}
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=Strider Test','-addext','subjectAltName=IP:'+ip,'-keyout',str(key),'-out',str(cert)],check=True,capture_output=True)
            with contextlib.closing(connect(db)) as c:
                init(c)
                c.execute("INSERT INTO users(name,password,role) VALUES('pilot-admin',?,'admin')",(password('fixture-password-2026'),))
                for i,region in enumerate(('Львівська','Вінницька','Київська'),1):
                    c.execute("INSERT INTO objects(id,source,official_id,title,region,lat,lon) VALUES(?,'test',?, ?, ?, ?,?)",(i,str(i),f'Об’єкт {i}',region,48+i/3,24+i))
                c.commit()
            db_patch=patch.object(core,'DB',db);db_patch.start();self.addCleanup(db_patch.stop)
            with patch.object(app,'pilot_address_allowed',return_value=True):
                server=app.TeamServer((ip,0),str(cert),str(key))
            runner=Thread(target=server.serve_forever,daemon=True);runner.start()
            url=f'https://{server.host}'
            context=ssl.create_default_context(cafile=str(cert))
            def client():
                return urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=context),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            def api(cl,path,data=None,want=200):
                request=urllib.request.Request(url+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json','Origin':url} if data is not None else {})
                try:res=cl.open(request,timeout=7)
                except urllib.error.HTTPError as e:res=e
                with res:
                    raw=res.read()
                    self.assertEqual(res.code,want,raw)
                    return json.loads(raw) if 'application/json' in res.headers['Content-Type'] else raw
            def logged(name):
                cl=client()
                api(cl,'/api/login',{'name':name,'password':'fixture-password-2026'})
                return cl
            try:
                api(client(),'/healthz')
                admin=logged('pilot-admin')
                for i in range(1,6):
                    api(admin,'/api/admin/team',{'action':'create','name':f'manager{i}','password':'fixture-password-2026'})
                api(admin,'/api/admin/team',{'action':'create','name':'manager6','password':'fixture-password-2026'},400)
                people=[logged(f'manager{i}') for i in range(1,6)]
                for cl in people:
                    self.assertEqual(len(api(cl,'/api/team-scope')['regions']),3)
                    self.assertEqual(api(cl,'/api/map?viewport=44,22,53,41')['mapped'],3)
                api(people[0],'/api/admin/team',want=403)
                api(people[0],'/api/object/1',{'action':'take','revision':0})
                def send_note(x):
                    idx,cl=x
                    message={'action':'note','revision':0,'nonce':f'{idx+1:032x}','source':'test','official_id':'1','text':f'Коментар {idx+1}'}
                    api(cl,'/api/object/1',message);api(cl,'/api/object/1',message)
                with ThreadPoolExecutor(max_workers=5) as pool:list(pool.map(send_note,enumerate(people)))
                obj=api(admin,'/api/object/1')
                self.assertEqual(len(obj['notes']),5)
                a=api(admin,'/api/object/1',{'revision':obj['revision'],'action':'schedule','due':'2026-12-16','title':'Перевірити ворота','assignee':3})
                a=api(admin,'/api/object/1',{'revision':a['revision'],'action':'schedule','due':'2026-12-22','title':'Контакт','assignee':4})
                self.assertEqual(a['next_action'],'2026-12-16')
                self.assertEqual(api(people[1],'/api/my-actions')['items'][0]['title'],'Перевірити ворота')
                api(people[1],'/api/object/1',{'revision':a['revision'],'action':'close','action_id':next(x['id'] for x in a['actions'] if x['assignee']==3),'result':'Перевірено'})
                pic=api(people[0],'/api/object-photos/1',{'action':'upload','image':base64.b64encode(JPEG).decode()},201)['id']
                self.assertTrue(api(people[4],'/api/object-photos/1/'+pic).startswith(b'\xff\xd8'))
                api(admin,'/api/admin/team',{'action':'disable','id':6})
                api(people[4],'/api/me',want=401)
                api(client(),'/api/object-photos/1/'+pic,want=401)
                dest=root/'copy.zip';export_portable(home,dest)
                out=root/'new-profile'
                self.assertTrue(restore_portable_profile(dest,out)['media'])
                with contextlib.closing(connect(out/'data'/'media.sqlite3')) as copy_media:
                    self.assertEqual(copy_media.execute('SELECT count(*) FROM photos').fetchone()[0],1)
                with contextlib.closing(connect(database_path(out))) as copy:
                    self.assertEqual(copy.execute('SELECT count(*) FROM notes').fetchone()[0],5)
                    self.assertNotEqual(copy.execute('SELECT uuid FROM team_identity').fetchone()[0],api(admin,'/api/me')['workspace'])
                    self.assertEqual(copy.execute("SELECT count(*) FROM users WHERE password!=''").fetchone()[0],0)
                with zipfile.ZipFile(root/'bad.zip','w') as z:
                    z.writestr('../bad','oops')
                with self.assertRaises(ValueError):restore_portable_profile(root/'bad.zip',root/'bad-profile')
                self.assertFalse((root/'bad-profile').exists())
            finally:
                server.shutdown();server.server_close();runner.join(timeout=5)
