"""Real HTTP integration tests; starts isolated local server."""
import tempfile,subprocess,sys,os,time,json,urllib.request,urllib.error,http.cookiejar,base64,hashlib
from pathlib import Path
from core import connect,init,password,ingest,today
from urllib.parse import urlencode
with tempfile.TemporaryDirectory() as td:
 db=Path(td)/'test.sqlite3';c=connect(db);init(c)
 for name,role in [('admin','admin'),('manager','manager'),('other','manager')]:c.execute('INSERT INTO users(name,password,role) VALUES(?,?,?)',(name,password('Test-password-123'),role))
 c.commit();c.close();env=os.environ|{'STRIDER_DB':str(db)};proc=subprocess.Popen([sys.executable,'app.py','--port','8766'],env=env,stdout=subprocess.DEVNULL)
 try:
  base='http://127.0.0.1:8766';time.sleep(2.5)
  def client(name):
   opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
   def api(path,b=None,status=200,raw=False):
    req=urllib.request.Request(base+path,data=json.dumps(b).encode() if b is not None else None,headers={'Content-Type':'application/json'} if b is not None else {})
    try:r=opener.open(req,timeout=5)
    except urllib.error.HTTPError as e:r=e
    data=r.read();assert r.status==status,(path,r.status,data)
    return data if raw else json.loads(data)
   api('/api/login',{'name':name,'password':'Test-password-123'});return api
  admin=client('admin');manager=client('manager');other=client('other');manager('/api/admin/logs',status=403)
  rows=[{'document_id':'d1','object_id':'o1','title':'Склад A','address':'Львів','modified':'2026-01-01','issued':'2026-01-01','lat':49.8,'lon':24.0,'participants':[{'name':'Тестова компанія','code':'12345678','role':'замовник'}]},{'document_id':'d2','object_id':'o2','title':'Склад Б','participants':[{'name':'Тестова компанія','role':'замовник','entity_type':'company'}]},{}]
  data=json.dumps(rows,ensure_ascii=False).encode();body={'name':'test.json','source':'test','file':base64.b64encode(data).decode(),'checksum':hashlib.sha256(data).hexdigest()}
  p=admin('/api/admin/preview',body);assert (p['valid'],p['rejected'])==(2,1);body['token']=p['token'];assert admin('/api/admin/import',body)['status']=='partial';admin('/api/admin/import',body)
  d=manager('/api/objects');assert (d['total'],d['missing'])==(2,1)
  assert manager('/api/map?viewport=44,22,53,41')['mapped']==1
  assert isinstance(manager('/land.json'),list)
  o=manager('/api/object/1');assert o['companies'][0]['code']=='12345678';assert manager('/api/object/2')['companies'][0]['code'] is None
  o=manager('/api/object/1',{'revision':o['revision'],'action':'take'});other('/api/object/1',{'revision':o['revision'],'action':'status','status':'Опрацьований'},403);o=other('/api/object/1',{'revision':o['revision'],'action':'note','text':'Примітка колеги'});o=manager('/api/object/1',{'revision':o['revision'],'action':'note','text':'Наскрізна перевірка'});o=manager('/api/object/1',{'revision':o['revision'],'action':'schedule','due':today()});manager('/api/object/1',{'revision':0,'action':'note','text':'старе'},409)
  assert manager('/api/objects?queue=today')['total']==1;assert manager('/api/objects?no_coords=1')['total']==1;assert manager('/api/objects?no_contact=1')['total']==2;assert manager('/api/objects?unknown_date=1')['total']==1
  f=manager('/api/export?no_coords=1',raw=True).decode('utf-8-sig');assert 'Склад Б' in f and 'Склад A' not in f
  manager('/api/filters',{'name':'Без точки','query':'no_coords=1'});assert manager('/api/filters')[0]['query']=='no_coords=1'
  manager('/api/logout',{});manager=client('manager');assert manager('/api/object/1')['notes'][0]['text']=='Наскрізна перевірка';assert manager('/api/object/1')['next_action']==today()
  print('PASS: login, admin denial, preview/partial import, duplicate repeat, map/list, exact-code company and unlinked candidate, owner permissions, note, action, stale revision, filters, export, saved filter, re-login')
 finally:proc.terminate();proc.wait(timeout=5)

