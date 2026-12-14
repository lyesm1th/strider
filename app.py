from core import *
from edessb import REGIONS
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from urllib.parse import urlparse,parse_qs
from http.cookies import SimpleCookie
import argparse,traceback,math
ROOT=Path(__file__).resolve().parent

def query(c,p,user):
 clauses=['o.merged_into IS NULL'];args=[]
 def add(s,*a):clauses.append(s);args.extend(a)
 def vals(k):return p.get(k,[])
 if not vals('archived'):add('o.archived=0')
 if not vals('status'):add("o.status!='Нецікавий'")
 for k in ['region','locality','category','work_type','stage','status','consequence','source','owner']:
  expr='coalesce(o.manual_category,o.category)' if k=='category' else 'o.'+k
  v=vals(k)
  if v:
   known=[i for i in v if i!='Невідомо'];parts=[]
   if known:parts.append(f'{expr} IN ('+','.join('?' for i in known)+')');args.extend(known)
   if 'Невідомо' in v:parts.append(f"({expr} IS NULL OR {expr}='' OR {expr}='Невідомо')")
   clauses.append('('+' OR '.join(parts)+')')
  v=vals('exclude_'+k)
  if v:add(f'({expr} IS NULL OR {expr} NOT IN ('+','.join('?' for i in v)+'))',*v)
 if vals('feed')==['portal']:add("EXISTS(SELECT 1 FROM documents fd JOIN fresh_documents ff ON ff.source=fd.source AND ff.number=fd.official_id WHERE fd.object_id=o.id)")
 if vals('priority'):add('o.priority=1')
 months=vals('added_month')
 if months:
  if len(months)>120 or any(not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',m) for m in months):raise ValueError('Невірний місяць додавання')
  add('o.added_month IN ('+','.join('?' for _ in months)+')',*months)
 if vals('q'):
  q='%'+norm(vals('q')[0])+'%';add("(norm(coalesce(o.title,'')||' '||coalesce(o.address,'')||' '||coalesce(o.locality,'')) LIKE ? OR EXISTS(SELECT 1 FROM documents d WHERE d.object_id=o.id AND norm(d.number) LIKE ?) OR EXISTS(SELECT 1 FROM documents d JOIN participants p ON p.document_id=d.id LEFT JOIN companies co ON co.id=p.company_id WHERE d.object_id=o.id AND norm(p.name||' '||coalesce(co.code,'')) LIKE ?))",q,q,q)
 for k in ['start_date','changed','next_action']:
  for suff,op in [('from','>='),('to','<=')]:
   if vals(k+'_'+suff):add(f'substr(o.{k},1,10){op}?',vals(k+'_'+suff)[0])
 for k in ['issued','type','state']:
  if k=='issued':
   ds=[];da=[]
   for suff,op in [('from','>='),('to','<=')]:
    if vals(k+'_'+suff):ds.append('d.issued'+op+'?');da.append(vals(k+'_'+suff)[0])
   if ds:add('EXISTS(SELECT 1 FROM documents d WHERE d.object_id=o.id AND '+' AND '.join(ds)+')',*da)
  elif vals(k):add(f'EXISTS(SELECT 1 FROM documents d WHERE d.object_id=o.id AND d.{k} IN ('+','.join('?' for i in vals(k))+'))',*vals(k))
 if vals('no_coords'):add('(coalesce(o.manual_lat,o.lat) IS NULL OR coalesce(o.manual_lon,o.lon) IS NULL)')
 if vals('no_contact'):add('NOT EXISTS(SELECT 1 FROM documents d JOIN participants p ON p.document_id=d.id JOIN contacts t ON t.company_id=p.company_id WHERE d.object_id=o.id)')
 if vals('unknown_date'):add('NOT EXISTS(SELECT 1 FROM documents d WHERE d.object_id=o.id AND d.issued IS NOT NULL)')
 if vals('queue'):
  q=vals('queue')[0]
  if q=='priority':add('o.priority=1')
  if q=='new':add("o.status='Новий'")
  if q=='mine':add("o.owner=? AND o.status IN ('В роботі','Чекаємо')",user['id'])
  if q=='today':add('o.next_action=?',today())
  if q=='late':add('o.next_action<?',today())
  if q=='changes':add('o.owner=? AND o.changed>=?',user['id'],(dt.date.fromisoformat(today())-dt.timedelta(days=7)).isoformat())
 if vals('bbox'):
  a=list(map(float,vals('bbox')[0].split(',')))
  if len(a)!=4:raise ValueError('Невірні межі карти')
  add('coalesce(o.manual_lat,o.lat) BETWEEN ? AND ? AND coalesce(o.manual_lon,o.lon) BETWEEN ? AND ?',a[0],a[2],a[1],a[3])
 base=' FROM objects o LEFT JOIN users u ON u.id=o.owner WHERE '+(' AND '.join(clauses) or '1=1')
 order={'added':'o.created DESC NULLS LAST','priority':'o.priority DESC,o.created DESC NULLS LAST','issued':'issued DESC NULLS LAST','changed':'o.changed DESC NULLS LAST','next':'o.next_action ASC NULLS LAST','name':'o.title COLLATE NOCASE'}.get((vals('sort') or ['issued'])[0],'issued DESC NULLS LAST')
 select="SELECT o.*,u.name AS owner_name,(SELECT max(issued) FROM documents WHERE object_id=o.id) AS issued,coalesce(o.manual_lat,o.lat) AS map_lat,coalesce(o.manual_lon,o.lon) AS map_lon"
 return base,args,select,order+',o.id'

MAP_COLS,MAP_ROWS=24,16
LAT="coalesce(o.manual_lat,o.lat)"
LON="coalesce(o.manual_lon,o.lon)"
def map_results(c,p,user):
 try:s,w,n,e=map(float,(p.get('viewport') or [''])[0].split(','))
 except ValueError:raise ValueError('Невірні межі карти')
 if not all(map(math.isfinite,(s,w,n,e))) or not (-90<=s<n<=90 and -180<=w<e<=180) or n-s<1e-7 or e-w<1e-7:
  raise ValueError('Невірні межі карти')
 base,a,_,_=query(c,p,user)
 # Inclusive outer boundaries; max-edge points belong to the last cell.
 cte=f"""WITH visible AS (
   SELECT o.id,o.title,o.status,o.priority,{LAT} AS lat,{LON} AS lon,
    min({MAP_COLS-1},max(0,cast(({LON}-?)*{MAP_COLS}/? AS integer))) AS gx,
    min({MAP_ROWS-1},max(0,cast(({LAT}-?)*{MAP_ROWS}/? AS integer))) AS gy
   {base} AND {LAT} BETWEEN ? AND ? AND {LON} BETWEEN ? AND ?
 ) """
 args=(w,e-w,s,n-s,*a,s,n,w,e)
 if p.get('cell'):
  try:x,y=map(int,p['cell'][0].split(','))
  except ValueError:raise ValueError('Невірна група карти')
  if not (0<=x<MAP_COLS and 0<=y<MAP_ROWS):raise ValueError('Невірна група карти')
  cursor=max(0,int((p.get('after') or ['0'])[0]))
  if cursor>2**63-1:raise ValueError('Невірна сторінка групи')
  rows=[dict(r) for r in c.execute(cte+'SELECT id,title,status,priority FROM visible WHERE gx=? AND gy=? AND id>? ORDER BY id LIMIT 51',(*args,x,y,cursor))]
  return {'items':rows[:50],'next':rows[49]['id'] if len(rows)>50 else None}
 groups=[dict(r) for r in c.execute(cte+'''SELECT gx,gy,count(*) AS size,avg(lat) AS lat,avg(lon) AS lon,
    CASE WHEN count(*)=1 THEN max(id) END AS id,
    CASE WHEN count(*)=1 THEN max(title) END AS title,
    CASE WHEN count(*)=1 THEN max(status) END AS status, sum(priority) AS priority
    FROM visible GROUP BY gx,gy ORDER BY gy,gx''',args)]
 return {'groups':groups,'mapped':sum(g['size'] for g in groups)}

def obj_detail(c,oid):
 o=c.execute('SELECT o.*,u.name owner_name FROM objects o LEFT JOIN users u ON u.id=o.owner WHERE o.id=?',(oid,)).fetchone()
 if not o:raise LookupError('Об’єкт не знайдено')
 out=dict(o);out['category_effective']=o['manual_category'] or o['category']
 for k,sql in {'documents':'SELECT * FROM documents WHERE object_id=?','versions':'SELECT v.*,d.number FROM versions v JOIN documents d ON d.id=v.document_id WHERE d.object_id=? ORDER BY v.received DESC','notes':'SELECT n.*,u.name author_name FROM notes n LEFT JOIN users u ON u.id=n.author WHERE object_id=? ORDER BY n.id DESC','actions':'SELECT * FROM actions WHERE object_id=? ORDER BY id DESC','companies':'SELECT DISTINCT p.name,p.role,co.code,co.id FROM participants p JOIN documents d ON d.id=p.document_id LEFT JOIN companies co ON co.id=p.company_id WHERE d.object_id=?','contacts':'SELECT DISTINCT t.* FROM contacts t JOIN participants p ON p.company_id=t.company_id JOIN documents d ON d.id=p.document_id WHERE d.object_id=?','audit':'SELECT id,at,kind,actor FROM audit WHERE object_id=? ORDER BY id DESC'}.items():out[k]=[dict(r) for r in c.execute(sql,(oid,))]
 out['note_versions']=[dict(r) for r in c.execute('SELECT v.* FROM note_versions v JOIN notes n ON n.id=v.note_id WHERE n.object_id=? ORDER BY v.id DESC',(oid,))]
 out['contact_jobs']=[dict(r) for r in c.execute('SELECT DISTINCT j.* FROM contact_jobs j JOIN participants p ON p.company_id=j.company_id JOIN documents d ON d.id=p.document_id WHERE d.object_id=?',(oid,))]
 out['company_checks']=[dict(r) for r in c.execute('SELECT DISTINCT j.* FROM company_checks j JOIN participants p ON p.company_id=j.company_id JOIN documents d ON d.id=p.document_id WHERE d.object_id=?',(oid,))]
 return out

def update(c,oid,u,b):
 c.execute('BEGIN IMMEDIATE');o=c.execute('SELECT * FROM objects WHERE id=?',(oid,)).fetchone()
 if not o:raise LookupError('Об’єкт не знайдено')
 if o['merged_into']:raise ValueError('Картку об’єднано; відкрийте об’єкт '+str(o['merged_into']))
 if o['revision']!=b.get('revision'):raise RuntimeError('Картку змінив колега. Оновіть її перед збереженням.')
 if u['role']=='manager' and o['owner'] not in (None,u['id']):raise PermissionError('Картка іншого менеджера')
 fields={};action=b.get('action')
 if action=='priority':
  if not isinstance(b.get('priority'),bool):raise ValueError('Невірний пріоритет')
  fields={'priority':int(b['priority'])}
 elif action=='take':fields={'owner':u['id'],'status':'В роботі'}
 elif action=='note':
  text=str(b.get('text','')).strip()
  if not text:raise ValueError('Введіть примітку')
  c.execute('INSERT INTO notes(object_id,author,text,created) VALUES(?,?,?,?)',(oid,u['id'],text[:10000],now()))
 elif action=='edit_note':
  n=c.execute('SELECT * FROM notes WHERE id=? AND object_id=?',(b['note_id'],oid)).fetchone();text=str(b.get('text','')).strip()[:10000]
  if not n or not text:raise ValueError('Не знайдено примітку або текст порожній')
  if u['role']=='manager' and n['author']!=u['id']:raise PermissionError('Можна редагувати лише власні примітки')
  c.execute('INSERT INTO note_versions(note_id,editor,at,old_text,new_text) VALUES(?,?,?,?,?)',(n['id'],u['id'],now(),n['text'],text));c.execute('UPDATE notes SET text=? WHERE id=?',(text,n['id']))
 elif action=='category':
  if not c.execute("SELECT 1 FROM dictionaries WHERE kind='category' AND value=?",(b.get('category'),)).fetchone() or not str(b.get('reason','')).strip():raise ValueError('Вкажіть тип і причину уточнення')
  fields={'manual_category':b['category'],'manual_category_reason':b['reason']}
 elif action=='contact_request':
  cid=int(b['company_id'])
  if not c.execute('SELECT 1 FROM participants p JOIN documents d ON d.id=p.document_id WHERE d.object_id=? AND p.company_id=?',(oid,cid)).fetchone():raise ValueError('Компанія не належить до об’єкта')
  c.execute("INSERT INTO contact_jobs(company_id,requested,requested_by,status) VALUES(?,?,?,'pending') ON CONFLICT(company_id) DO UPDATE SET requested=excluded.requested,requested_by=excluded.requested_by,status='pending'",(cid,now(),u['id']))
 elif action=='status':
  s=b.get('status');reason=str(b.get('reason','')).strip();due=b.get('next_action')
  if s not in STATES:raise ValueError('Невідомий статус')
  if s=='Нецікавий' and not reason:raise ValueError('Вкажіть причину')
  if s=='Чекаємо' and not due:raise ValueError('Вкажіть дату перевірки')
  fields={'status':s,'reason':reason}
  if due:fields['next_action']=dt.date.fromisoformat(due).isoformat();c.execute('INSERT INTO actions(object_id,author,due) VALUES(?,?,?)',(oid,u['id'],due))
 elif action=='schedule':
  due=dt.date.fromisoformat(b['due']).isoformat();fields={'next_action':due};c.execute('INSERT INTO actions(object_id,author,due) VALUES(?,?,?)',(oid,u['id'],due))
 elif action=='reschedule':
  due=dt.date.fromisoformat(b['due']).isoformat();cur=c.execute('UPDATE actions SET due=? WHERE id=? AND object_id=? AND closed IS NULL',(due,b['action_id'],oid))
  if cur.rowcount!=1:raise ValueError('Дію не знайдено')
  fields={'next_action':c.execute('SELECT min(due) FROM actions WHERE object_id=? AND closed IS NULL',(oid,)).fetchone()[0]}
 elif action=='close':
  result=str(b.get('result','')).strip()
  if not result:raise ValueError('Вкажіть результат')
  cur=c.execute('UPDATE actions SET closed=?,result=? WHERE id=? AND object_id=? AND closed IS NULL',(now(),result,b['action_id'],oid))
  if cur.rowcount!=1:raise ValueError('Дію вже закрито')
  fields={'next_action':c.execute('SELECT min(due) FROM actions WHERE object_id=? AND closed IS NULL',(oid,)).fetchone()[0]}
 elif action=='stage':
  if b.get('stage') not in STAGES or not str(b.get('note','')).strip():raise ValueError('Вкажіть стадію та підтвердження')
  fields={'stage':b['stage'],'stage_date':dt.date.fromisoformat(b['date']).isoformat(),'stage_note':b['note'],'stage_author':u['id']}
  if b.get('start_date'):fields['start_date']=dt.date.fromisoformat(b['start_date']).isoformat()
 elif action=='point':
  lat,lon=float(b['lat']),float(b['lon']);reason=str(b.get('reason','')).strip()
  if not -90<=lat<=90 or not -180<=lon<=180 or not reason:raise ValueError('Вкажіть коректну точку та причину')
  fields={'manual_lat':lat,'manual_lon':lon,'manual_reason':reason}
 elif action=='assign':
  if u['role']=='manager':raise PermissionError('Потрібні права керівника')
  fields={'owner':int(b['owner']) if b.get('owner') else None}
 elif action=='archive':fields={'archived':int(bool(b.get('archived')))}
 elif action=='tags':fields={'tags':str(b.get('tags',''))[:1000]}
 else:raise ValueError('Невідома дія')
 if fields:c.execute('UPDATE objects SET '+','.join(k+'=?' for k in fields)+' WHERE id=?',(*fields.values(),oid))
 c.execute('UPDATE objects SET revision=revision+1 WHERE id=?',(oid,));audit(c,oid,u['id'],action,{k:o[k] for k in fields},fields if fields else {'action':action});c.commit();return obj_detail(c,oid)

class Handler(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def send(self,status,data,kind='application/json; charset=utf-8',headers=None):
  raw=data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=False).encode() if kind.startswith('application/json') else data.encode();self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('X-Frame-Options','DENY');self.send_header('Referrer-Policy','no-referrer');self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")
  for k,v in (headers or {}).items():self.send_header(k,v)
  self.end_headers();self.wfile.write(raw)
 def body(self):
  n=int(self.headers.get('Content-Length','0'))
  if n>140*1024**2:raise ValueError('Запит завеликий')
  return json.loads(self.rfile.read(n))
 def user(self,c):
  ck=SimpleCookie(self.headers.get('Cookie',''));token=ck.get('sid');return c.execute('SELECT u.id,u.name,u.role FROM sessions s JOIN users u ON u.id=s.user_id WHERE token=? AND expires>?',(token.value,now())).fetchone() if token else None
 def do_GET(self):self.handle_request(False)
 def do_POST(self):self.handle_request(True)
 def handle_request(self,post):
  c=connect();p=urlparse(self.path);path=p.path;qs=parse_qs(p.query)
  try:
   if not post and path=='/healthz':return self.send(200,{'status':'ok','instance':os.environ.get('STRIDER_INSTANCE','standalone')})
   static={'/':('index.html','text/html; charset=utf-8'),'/ui.js':('ui.js','application/javascript; charset=utf-8'),'/style.css':('style.css','text/css; charset=utf-8'),'/land.json':('land.json','application/json; charset=utf-8'),'/company-logo.webp':('company-logo.webp','image/webp'),'/strider-icon.png':('strider-icon.png','image/png'),'/strider-wordmark.png':('strider-wordmark.png','image/png'),'/strider-icon.svg':('strider-icon.svg','image/svg+xml')}
   if not post and path in static:
    f,mime=static[path];return self.send(200,(ROOT/'static'/f).read_bytes(),mime)
   if post and self.headers.get('Content-Type','').split(';')[0]!='application/json':raise ValueError('Потрібен JSON')
   if post and self.headers.get('Origin') and urlparse(self.headers['Origin']).netloc!=self.headers.get('Host'):raise PermissionError('Недозволене джерело запиту')
   if path=='/api/login' and post:
    b=self.body();u=c.execute('SELECT * FROM users WHERE name=?',(b.get('name'),)).fetchone()
    if not u or not check_password(str(b.get('password','')),u['password']):return self.send(401,{'error':'Неправильний логін або пароль'})
    token=secrets.token_urlsafe(32);c.execute('INSERT INTO sessions VALUES(?,?,?)',(token,u['id'],(dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=12)).isoformat()));c.commit();return self.send(200,{'ok':True},headers={'Set-Cookie':f'sid={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=43200'})
   u=self.user(c)
   if not u:return self.send(401,{'error':'Увійдіть у систему'})
   if path=='/api/logout' and post:
    token=SimpleCookie(self.headers.get('Cookie',''))['sid'].value;c.execute('DELETE FROM sessions WHERE token=?',(token,));c.commit();return self.send(200,{'ok':True},headers={'Set-Cookie':'sid=; Max-Age=0; Path=/'})
   if path=='/api/me':return self.send(200,dict(u)|{'demo':os.environ.get('STRIDER_DEMO')=='1','today':today()})
   if path in ('/api/sweep-issues','/api/sweep-issues.csv'):
    from edessb_details import sweep_issue_list,sweep_issue_action
    if os.environ.get('STRIDER_DEMO')=='1':
     if post:raise PermissionError('Ручна звірка недоступна в деморежимі')
     return self.send(200,{'items':[],'next':None})
    if path.endswith('.csv') and not post:
     buf=io.StringIO();csvout=csv.writer(buf)
     csvout.writerow(['Номер документа','Область перевірки','Дата пошуку','Тип проблеми','Проблема','Стан','Спроб','Назва','Адреса','Посилання'])
     for row in c.execute("""SELECT number,region,day,error_kind,error,state,attempts,title,address,url
                             FROM live_sweep_issues i WHERE state!='resolved'
                             AND NOT EXISTS(SELECT 1 FROM live_sweep_issues later WHERE later.region=i.region AND later.number=i.number AND later.id>i.id) ORDER BY id"""):
      csvout.writerow([("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v) for v in row])
     return self.send(200,'\ufeff'+buf.getvalue(),'text/csv; charset=utf-8',{'Content-Disposition':'attachment; filename=strider-sweep-issues.csv'})
    if path=='/api/sweep-issues' and post:return self.send(200,sweep_issue_action(c,u,self.body()))
    if path=='/api/sweep-issues':
     cursor=int(qs.get('after',['0'])[0])
     if not 0<=cursor<=2**63-1:raise ValueError('Некоректна сторінка')
     return self.send(200,sweep_issue_list(c,cursor))
   if path=='/api/live-sweep':
    from edessb_details import sweep_request,sweep_status
    if os.environ.get('STRIDER_DEMO')=='1':return self.send(200,{'demo':True})
    if post:
     b=self.body()
     return self.send(202,sweep_request(c,b.get('regions',[]),b.get('first'),b.get('last'),
                exhaustive=b.get('exhaustive',False),resume=b.get('resume') is True))
    return self.send(200,sweep_status(c))
   if path=='/api/fresh':
    from edessb_details import fresh_request,fresh_status
    if os.environ.get('STRIDER_DEMO')=='1':return self.send(200,{'demo':True})
    if post:
     b=self.body()
     return self.send(202,fresh_request(c,b.get('provider'),b.get('start',''),b.get('end',''),b.get('continue') is True))
    return self.send(200,{name:fresh_status(c,name) for name in ('portal','chernihiv')})
   if path=='/api/national':
    from worker import national_status
    state=national_status(c)
    if os.environ.get('STRIDER_DEMO')=='1':return self.send(200,{'demo':True})
    if post:
     self.body()
     c.execute('BEGIN IMMEDIATE')
     pending=c.execute("SELECT id FROM registry_runs WHERE kind='archive' AND regions='[]' AND state IN ('queued','running') ORDER BY id DESC LIMIT 1").fetchone()
     if not pending:
      c.execute("INSERT INTO registry_runs(regions,state,requested,updated) VALUES('[]','queued',?,?)",(now(),now()))
     c.commit()
    job=c.execute("SELECT * FROM registry_runs WHERE kind='archive' AND regions='[]' ORDER BY id DESC LIMIT 1").fetchone()
    state['job']=dict(job)|{'stats':json.loads(job['stats'] or '{}')} if job else None
    rows=c.execute('SELECT n.run_id,n.month,n.filename,n.count,n.completed,r.kind,r.regions FROM national_reports n JOIN registry_runs r ON r.id=n.run_id ORDER BY completed DESC,run_id DESC')
    state['reports']=[dict(r) for r in rows]
    return self.send(200,state)
   if path.startswith('/api/national-report/') and not post:
    from worker import reports_dir
    raw_id=path.rsplit('/',1)[-1]
    if not re.fullmatch(r'[0-9]{1,10}',raw_id):raise ValueError('Невірний звіт')
    r=c.execute('SELECT filename FROM national_reports WHERE run_id=?',(int(raw_id),)).fetchone()
    if not r or not re.fullmatch(r'strider-ukraine-[0-9]{4}-[0-9]{2}-[0-9]+\.jsonl\.gz',r[0]):
     return self.send(404,{'error':'Звіт не знайдено'})
    file=reports_dir()/r[0]
    if not file.is_file() or file.is_symlink():return self.send(404,{'error':'Файл звіту відсутній у reports'})
    from shutil import copyfileobj
    with file.open('rb') as fp:
     self.send_response(200)
     self.send_header('Content-Type','application/gzip')
     self.send_header('Content-Length',str(os.fstat(fp.fileno()).st_size))
     self.send_header('Content-Disposition','attachment; filename="'+r[0]+'"')
     self.send_header('Cache-Control','no-store')
     self.send_header('X-Content-Type-Options','nosniff')
     self.end_headers();copyfileobj(fp,self.wfile)
    return
   if path=='/api/regional-contacts':
    from edessb_details import enqueue_regions,regional_status
    if os.environ.get('STRIDER_DEMO')=='1':return self.send(200,{'demo':True})
    regions=self.body().get('regions') if post else qs.get('region',[])
    return self.send(200,enqueue_regions(c,regions) if post else regional_status(c,regions))
   if path=='/api/registry':
    if os.environ.get('STRIDER_DEMO')=='1':return self.send(200,{'demo':True})
    if post:
     b=self.body();regions=b.get('regions')
     if not isinstance(regions,list) or len(regions)>len(REGIONS) or any(not isinstance(r,str) or r not in REGIONS for r in regions):raise ValueError('Виберіть області зі списку')
     scope=json.dumps(sorted(set(regions)),ensure_ascii=False)
     c.execute('BEGIN IMMEDIATE')
     r=c.execute("SELECT id FROM registry_runs WHERE kind='archive' AND regions=? AND state IN ('queued','running') ORDER BY id DESC LIMIT 1",(scope,)).fetchone()
     if not r:r={'id':c.execute("INSERT INTO registry_runs(regions,state,requested,updated) VALUES(?,'queued',?,?)",(scope,now(),now())).lastrowid}
     c.commit()
     return self.send(202,dict(r))
    ident=qs.get('id',[None])[0]
    r=c.execute("SELECT * FROM registry_runs WHERE kind='archive' AND id=?",(ident,)).fetchone() if ident else c.execute("SELECT * FROM registry_runs WHERE kind='archive' ORDER BY id DESC LIMIT 1").fetchone()
    return self.send(200,dict(r)|{'stats':json.loads(r['stats'] or '{}')} if r else {})
   if path=='/api/map' and not post:return self.send(200,map_results(c,qs,u))
   if path in ('/api/objects','/api/export') and not post:
    base,a,sel,order=query(c,qs,u)
    if path.endswith('export'):
     f=io.StringIO();w=csv.writer(f);w.writerow(['ID','Назва','Адреса','Регіон','Опрацювання','Стадія','Дата дозволу','Наступна дія']);
     for r in c.execute(sel+base+' ORDER BY '+order,a):w.writerow([(' '+str(r[k]) if str(r[k] or '').startswith(('=','+','-','@')) else r[k]) for k in ('id','title','address','region','status','stage','issued','next_action')])
     return self.send(200,'\ufeff'+f.getvalue(),'text/csv; charset=utf-8',{'Content-Disposition':'attachment; filename=strider.csv'})
    total=c.execute('SELECT count(*)'+base,a).fetchone()[0];missing=c.execute('SELECT count(*)'+base+' AND ('+LAT+' IS NULL OR '+LON+' IS NULL)',a).fetchone()[0]
    page=max(1,int(qs.get('page',['1'])[0]))
    items=[dict(r) for r in c.execute(sel+base+' ORDER BY '+order+' LIMIT 30 OFFSET ?',(*a,(page-1)*30))]
    return self.send(200,{'items':items,'total':total,'missing':missing,'page':page,'months':[r[0] for r in c.execute('SELECT DISTINCT added_month FROM objects WHERE added_month IS NOT NULL ORDER BY added_month DESC')]})
   if path=='/api/options':
    out={k:[r[0] for r in c.execute(f'SELECT DISTINCT {k} FROM objects WHERE {k} IS NOT NULL ORDER BY {k}')] for k in ('region','locality','category','work_type','consequence','source')};out['category']=sorted(set(out['category']+[r[0] for r in c.execute("SELECT value FROM dictionaries WHERE kind='category'")]));out['type']=[r[0] for r in c.execute('SELECT DISTINCT type FROM documents WHERE type IS NOT NULL ORDER BY type')];out['state']=[r[0] for r in c.execute('SELECT DISTINCT state FROM documents WHERE state IS NOT NULL ORDER BY state')];out['users']=[dict(r) for r in c.execute('SELECT id,name FROM users')];out['region']=sorted(set(out['region'])|set(REGIONS));out['registryRegions']=REGIONS;out['added_month']=[r[0] for r in c.execute('SELECT DISTINCT added_month FROM objects WHERE added_month IS NOT NULL ORDER BY added_month DESC')];out['stage']=STAGES;out['status']=STATES;return self.send(200,out)
   if path.startswith('/api/permit-card/'):
    ident=int(path.rsplit('/',1)[1])
    d=c.execute("SELECT * FROM documents WHERE id=? AND source='edessb'",(ident,)).fetchone()
    if not d:return self.send(404,{'error':'Документ ЄДЕССБ не знайдено'})
    from edessb_details import search_url, fetch as fetch_card
    h=c.execute('SELECT * FROM public_permit_cards WHERE document_id=?',(ident,)).fetchone()
    if h and (not post or (dt.datetime.now(dt.timezone.utc)-dt.datetime.fromisoformat(h['checked'])).total_seconds()<86400):
     return self.send(200,json.loads(h['payload'])|{'checked':h['checked']})
    if not post:return self.send(200,{'search':search_url(d['number'])})
    ps=[dict(x) for x in c.execute('SELECT DISTINCT p.name,p.role,co.code FROM participants p JOIN companies co ON co.id=p.company_id WHERE p.document_id=?',(ident,))]
    try:x=fetch_card(d['number'],ps)
    except (OSError,ValueError) as e:return self.send(502,{'error':str(e) if isinstance(e,ValueError) else 'Портал ЄДЕССБ тимчасово не відповідає'})
    t=now()
    c.execute('INSERT OR REPLACE INTO public_permit_cards VALUES(?,?,?)',(ident,t,json.dumps(x,ensure_ascii=False)));c.commit()
    return self.send(200,x|{'checked':t})
   if path.startswith('/api/object/'):
    oid=int(path.rsplit('/',1)[1]);return self.send(200,update(c,oid,u,self.body()) if post else obj_detail(c,oid))
   if path=='/api/filters':
    if post:
     b=self.body();c.execute('INSERT INTO filters(user_id,name,query) VALUES(?,?,?)',(u['id'],str(b['name'])[:100],str(b['query'])[:4000]));c.commit()
    return self.send(200,[dict(r) for r in c.execute('SELECT * FROM filters WHERE user_id=?',(u['id'],))])
   if path.startswith('/api/admin/'):
    if u['role']!='admin':raise PermissionError('Потрібні права адміністратора')
    if path=='/api/admin/sources':return self.send(200,[dict(r) for r in c.execute('SELECT * FROM sources ORDER BY name')])
    if path=='/api/admin/quarantine':return self.send(200,[dict(r) for r in c.execute('SELECT * FROM quarantine ORDER BY id DESC LIMIT 100')])
    if path=='/api/admin/contact-jobs':return self.send(200,[dict(r) for r in c.execute('SELECT j.*,co.name,co.code FROM contact_jobs j JOIN companies co ON co.id=j.company_id ORDER BY j.requested DESC')])
    if path=='/api/admin/contact-check' and post:
     b=self.body();cid=int(b['company_id']);state=b.get('state');url=str(b.get('url','')).strip();legal=str(b.get('legal_name','')).strip()
     if state not in ('Підтверджено','Потребує звірки','Не знайдено'):raise ValueError('Некоректний стан')
     if not c.execute('SELECT 1 FROM companies WHERE id=?',(cid,)).fetchone():raise LookupError('Компанія не знайдена')
     if state=='Підтверджено' and (not legal or urlparse(url).scheme!='https' or not urlparse(url).hostname):raise ValueError('Для підтвердження потрібна юридична назва та HTTPS-джерело')
     c.execute('INSERT INTO company_checks(company_id,actor,legal_name,url,checked,state) VALUES(?,?,?,?,?,?)',(cid,u['id'],legal,url,now(),state))
     for kind in ('website','phone','email'):
      value=str(b.get(kind,'')).strip()
      if value:
       if not urlparse(url).scheme in ('http','https'):raise ValueError('Контакт потребує джерела')
       if kind=='email' and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',value):raise ValueError('Некоректний email')
       if kind=='website' and urlparse(value).scheme not in ('http','https'):raise ValueError('Некоректний сайт')
       c.execute('INSERT INTO contacts(company_id,kind,value,url,checked,state) VALUES(?,?,?,?,?,?) ON CONFLICT(company_id,kind,value) DO UPDATE SET url=excluded.url,checked=excluded.checked,state=excluded.state',(cid,kind,value[:300],url[:1000],now(),state))
     c.execute("INSERT INTO contact_jobs(company_id,requested,status,checked) VALUES(?,?,'reviewed',?) ON CONFLICT(company_id) DO UPDATE SET status='reviewed',checked=excluded.checked",(cid,now(),now()));c.commit();return self.send(200,{'ok':True})
    if path=='/api/admin/dictionary' and post:
     b=self.body();value=str(b['value']).strip()[:100]
     if not value:raise ValueError('Порожнє значення')
     c.execute("INSERT OR IGNORE INTO dictionaries VALUES('category',?)",(value,));c.commit();return self.send(200,{'ok':True})
    if path=='/api/admin/merges':return self.send(200,[dict(r) for r in c.execute('SELECT id,source_id,target_id,actor,at,undone FROM merges ORDER BY id DESC')])
    if path in ('/api/admin/merge-preview','/api/admin/merge','/api/admin/merge-undo') and post:
     from merge_ops import preview_merge,merge,undo
     b=self.body()
     if path.endswith('merge-preview'):return self.send(200,preview_merge(c,int(b['source']),int(b['target'])))
     if path.endswith('merge-undo'):return self.send(200,undo(c,u,int(b['merge_id'])))
     return self.send(200,merge(c,u,int(b['source']),int(b['target']),b.get('choices',{}),b['preview_hash']))
    if path=='/api/admin/conflict-resolve' and post:
     b=self.body();r=c.execute('SELECT * FROM conflicts WHERE id=? AND resolved=0',(int(b['id']),)).fetchone()
     if not r or not str(b.get('reason','')).strip():raise ValueError('Конфлікт не знайдено або немає причини')
     c.execute('UPDATE conflicts SET resolved=1 WHERE id=?',(r['id'],));audit(c,r['object_id'],u['id'],'conflict_resolve',dict(r),{'reason':b['reason'],'resolution':'keep_separate_or_current'});c.commit();return self.send(200,{'ok':True})
    if path=='/api/admin/logs':return self.send(200,[dict(r) for r in c.execute('SELECT * FROM imports ORDER BY id DESC LIMIT 100')])
    if path=='/api/admin/conflicts':return self.send(200,[dict(r) for r in c.execute('SELECT * FROM conflicts WHERE resolved=0 ORDER BY id DESC LIMIT 100')])
    if path in ('/api/admin/preview','/api/admin/import') and post:
     import base64
     b=self.body();raw=base64.b64decode(b['file'],validate=True);rows=parse_file(raw,b['name']);mapping=b.get('mapping') or {}
     if mapping:rows=[{dest:r.get(src) for dest,src in mapping.items()} if isinstance(r,dict) else r for r in rows]
     if path.endswith('preview'):
      good,bad=preview(rows);token=secrets.token_urlsafe(24);fingerprint=digest({'sha':hashlib.sha256(raw).hexdigest(),'mapping':mapping,'source':b.get('source','edessb'),'period':b.get('period','')});c.execute('CREATE TABLE IF NOT EXISTS import_previews(token TEXT PRIMARY KEY,user_id INTEGER,fingerprint TEXT,expires TEXT)');c.execute('DELETE FROM import_previews WHERE expires<?',(now(),));c.execute('INSERT INTO import_previews VALUES(?,?,?,?)',(token,u['id'],fingerprint,(dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=30)).isoformat()));c.commit();return self.send(200,{'token':token,'total':len(rows),'valid':len(good),'rejected':len(bad),'keys':list(rows[0]) if rows and isinstance(rows[0],dict) else [],'sample':good[:3],'errors':[x[0] for x in bad[:5]]})
     fingerprint=digest({'sha':hashlib.sha256(raw).hexdigest(),'mapping':mapping,'source':b.get('source','edessb'),'period':b.get('period','')});p=c.execute('SELECT 1 FROM import_previews WHERE token=? AND user_id=? AND fingerprint=? AND expires>?',(b.get('token'),u['id'],fingerprint,now())).fetchone()
     if not p or b.get('checksum')!=hashlib.sha256(raw).hexdigest():raise ValueError('Спочатку підтвердьте попередній перегляд')
     from worker import lock
     source=str(b.get('source','edessb'))[:100]
     if not preview(rows)[0]:raise ValueError('Жодного валідного рядка')
     with lock(source):
      c.execute("UPDATE imports SET status='interrupted',finished=? WHERE source=? AND status='running'",(now(),source));c.commit()
      return self.send(200,ingest(c,source,rows,hashlib.sha256(raw).hexdigest(),str(b.get('period',''))[:100]))
   return self.send(404,{'error':'Сторінку не знайдено'})
  except PermissionError as e:c.rollback();self.send(403,{'error':str(e)})
  except LookupError as e:c.rollback();self.send(404,{'error':str(e)})
  except RuntimeError as e:c.rollback();self.send(409,{'error':str(e)})
  except (ValueError,KeyError,TypeError,sqlite3.IntegrityError,zipfile.BadZipFile) as e:c.rollback();self.send(400,{'error':str(e)})
  except Exception:c.rollback();self.send(500,{'error':'Внутрішня помилка сервера'})
  finally:c.close()

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8765);parser.add_argument('--demo',action='store_true');parser.add_argument('--init-user',nargs=2,metavar=('NAME','ROLE'));a=parser.parse_args()
 if a.demo:os.environ['STRIDER_DEMO']='1';core.DB=Path(os.environ.get('STRIDER_DEMO_DB','data/demo.sqlite3'));os.environ['STRIDER_DB']=str(core.DB)
 c=connect();init(c)
 if a.init_user:
  import getpass
  name,role=a.init_user
  if role not in ('admin','manager','leader'):raise SystemExit('role: admin/manager/leader')
  pw=getpass.getpass('Пароль (мінімум 12 символів): ')
  if len(pw)<12:raise SystemExit('Закороткий пароль')
  c.execute('INSERT INTO users(name,password,role) VALUES(?,?,?)',(name,password(pw),role));c.commit();return
 if a.demo:
  from demo import seed
  seed(c)
 c.close();print(f'Strider: http://127.0.0.1:{a.port}',flush=True);ThreadingHTTPServer(('127.0.0.1',a.port),Handler).serve_forever()
if __name__=='__main__':
 import core
 main()

