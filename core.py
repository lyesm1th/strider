import sqlite3,json,hashlib,datetime as dt,io,csv,zipfile,os,re,unicodedata,secrets,hmac
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
DB=Path(os.environ.get('STRIDER_DB','data/real.sqlite3'))
STATES=['Новий','В роботі','Чекаємо','Опрацьований','Нецікавий','Передано в Bitrix']
STAGES=['Невідомо','Роботи не почались — підтверджено','Підготовчі роботи','Будується','Призупинено','Завершено/введено']
def now(): return dt.datetime.now(dt.timezone.utc).isoformat()
def kyiv_zone():
 try:return ZoneInfo('Europe/Kyiv')
 except ZoneInfoNotFoundError:
  with (Path(__file__).resolve().parent/'assets/Europe-Kyiv.tz').open('rb') as f:return ZoneInfo.from_file(f,key='Europe/Kyiv')
KYIV=kyiv_zone()
def today():return dt.datetime.now(KYIV).date().isoformat()
def kyiv_month(value):
 if value:
  d=dt.datetime.fromisoformat(value)
  if d.tzinfo is None:d=d.replace(tzinfo=dt.timezone.utc)
  return d.astimezone(KYIV).strftime('%Y-%m')

def digest(x): return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def norm(x): return ' '.join(unicodedata.normalize('NFKC',str(x or '')).lower().replace('’',"'").replace('ʼ',"'").split())
PARCEL_RE=re.compile(r'(?<![0-9])[0-9]{10}:[0-9]{2}:[0-9]{3}:[0-9]{4}(?![0-9])')

def strong_project_key(row):
 # Full name retains phase/building numbers. Parcel, site and legal entity are
 # independent checks; neither a common address nor proximity is sufficient.
 title=norm(row.get('title'));region=norm(row.get('region'))
 parcels=sorted(set(PARCEL_RE.findall(title)))
 owners=sorted({p['code'] for p in row.get('participants',[])
                if norm(p.get('role'))=='замовник' and re.fullmatch(r'(?!0{8})[0-9]{8}',p.get('code',''))})
 if not title or not region or len(parcels)!=1 or not owners or 'lat' not in row or 'lon' not in row:return None
 a,b=row['lat'],row['lon']
 if not isinstance(a,(int,float)) or not isinstance(b,(int,float)) or not (44<=a<=53 and 22<=b<=41):return None
 return digest([title,region,parcels,owners,round(a,4),round(b,4)])

def refresh_project_key(c,oid):
 keys={strong_project_key(json.loads(r[0])) if r[0] else None
       for r in c.execute("SELECT v.payload FROM documents d LEFT JOIN versions v ON v.document_id=d.id AND v.hash=d.current_hash WHERE d.object_id=? AND d.source='edessb'",(oid,))}
 key=next(iter(keys)) if len(keys)==1 else None
 c.execute('UPDATE objects SET project_key=? WHERE id=? AND project_key IS NOT ?', (key,oid,key))

# Editable records remain independent when multiple variants have working
# history. Untouched copies use the oldest assigned/edited card as anchor.
PROJECT_ANCHOR="""(SELECT peer.id FROM objects peer
 WHERE peer.project_key=o.project_key AND peer.merged_into IS NULL
 ORDER BY (peer.revision>0 OR peer.project_pinned) DESC,peer.id LIMIT 1)"""
PROJECT_ID=f"CASE WHEN o.project_key IS NULL OR o.revision>0 OR o.project_pinned THEN o.id ELSE {PROJECT_ANCHOR} END"

def project_members(c,oid):
 target=c.execute('SELECT project_key,merged_into FROM objects WHERE id=?',(oid,)).fetchone()
 if not target or not target['project_key'] or target['merged_into']:return [oid]
 anchor=c.execute(f'SELECT {PROJECT_ANCHOR} FROM objects o WHERE o.id=?',(oid,)).fetchone()[0]
 if anchor!=oid:return [oid]
 return [r[0] for r in c.execute('SELECT id FROM objects WHERE project_key=? AND merged_into IS NULL AND ((revision=0 AND NOT project_pinned) OR id=?) ORDER BY id',(target['project_key'],oid))]

def connect(path=None):
 p=Path(path or DB);p.parent.mkdir(parents=True,exist_ok=True);c=sqlite3.connect(p,timeout=30);c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON');c.execute('PRAGMA journal_mode=WAL');c.create_function('norm',1,norm);c.create_function('kyiv_month',1,kyiv_month);return c
def init(c):
 c.executescript('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT UNIQUE, password TEXT, role TEXT);
 CREATE TABLE IF NOT EXISTS team_identity(id INTEGER PRIMARY KEY CHECK(id=1),uuid TEXT NOT NULL);
 INSERT OR IGNORE INTO team_identity VALUES(1,lower(hex(randomblob(16))));
 CREATE TABLE IF NOT EXISTS team_note_receipts(actor INTEGER NOT NULL,nonce TEXT NOT NULL,source TEXT NOT NULL,official_id TEXT NOT NULL,PRIMARY KEY(actor,nonce));
 CREATE TABLE IF NOT EXISTS team_settings(id INTEGER PRIMARY KEY CHECK(id=1),regions TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS team_disabled(user_id INTEGER PRIMARY KEY REFERENCES users(id));
 CREATE TABLE IF NOT EXISTS crm_previews(token TEXT PRIMARY KEY,actor INTEGER NOT NULL,oid INTEGER NOT NULL,slot TEXT NOT NULL,expires TEXT NOT NULL,payload TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS crm_handoffs(oid INTEGER NOT NULL,slot TEXT NOT NULL,state TEXT NOT NULL,lead_id INTEGER,summary TEXT NOT NULL,photo_ids TEXT NOT NULL,photo_count INTEGER NOT NULL,marker TEXT NOT NULL,updated TEXT NOT NULL,remote_note INTEGER,PRIMARY KEY(oid,slot));
 CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id INTEGER REFERENCES users(id),expires TEXT);
 CREATE TABLE IF NOT EXISTS objects(id INTEGER PRIMARY KEY,source TEXT NOT NULL,official_id TEXT NOT NULL,title TEXT,address TEXT,region TEXT,locality TEXT,category TEXT,work_type TEXT,consequence TEXT,lat REAL,lon REAL,manual_lat REAL,manual_lon REAL,manual_reason TEXT,stage TEXT DEFAULT 'Невідомо',stage_date TEXT,stage_note TEXT,stage_author INTEGER,start_date TEXT,status TEXT DEFAULT 'Новий',reason TEXT,owner INTEGER REFERENCES users(id),next_action TEXT,archived INTEGER DEFAULT 0,tags TEXT DEFAULT '',created TEXT,checked TEXT,changed TEXT,revision INTEGER DEFAULT 0,UNIQUE(source,official_id));
 CREATE TABLE IF NOT EXISTS documents(id INTEGER PRIMARY KEY,source TEXT,official_id TEXT,object_id INTEGER REFERENCES objects(id),number TEXT,type TEXT,state TEXT,issued TEXT,modified TEXT,url TEXT,current_hash TEXT,UNIQUE(source,official_id));
 CREATE TABLE IF NOT EXISTS versions(id INTEGER PRIMARY KEY,document_id INTEGER REFERENCES documents(id),hash TEXT,modified TEXT,payload TEXT,received TEXT,UNIQUE(document_id,hash));
 CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY,object_id INTEGER REFERENCES objects(id),author INTEGER REFERENCES users(id),text TEXT,created TEXT);
 CREATE TABLE IF NOT EXISTS actions(id INTEGER PRIMARY KEY,object_id INTEGER REFERENCES objects(id),author INTEGER,due TEXT,result TEXT,closed TEXT);
 CREATE TABLE IF NOT EXISTS companies(id INTEGER PRIMARY KEY,code TEXT UNIQUE,name TEXT);
 CREATE TABLE IF NOT EXISTS participants(id INTEGER PRIMARY KEY,document_id INTEGER REFERENCES documents(id),version_id INTEGER REFERENCES versions(id),company_id INTEGER REFERENCES companies(id),name TEXT,role TEXT,UNIQUE(version_id,name,role));
 CREATE TABLE IF NOT EXISTS contacts(id INTEGER PRIMARY KEY,company_id INTEGER REFERENCES companies(id),kind TEXT,value TEXT,url TEXT,checked TEXT,state TEXT,UNIQUE(company_id,kind,value));
 CREATE TABLE IF NOT EXISTS imports(id INTEGER PRIMARY KEY,source TEXT,started TEXT,finished TEXT,status TEXT,stats TEXT,checksum TEXT,period TEXT,schema_version TEXT);
 CREATE TABLE IF NOT EXISTS quarantine(id INTEGER PRIMARY KEY,import_id INTEGER REFERENCES imports(id),reason TEXT,record_hash TEXT);
 CREATE TABLE IF NOT EXISTS conflicts(id INTEGER PRIMARY KEY,object_id INTEGER,document_id INTEGER,reason TEXT,payload TEXT,resolved INTEGER DEFAULT 0);
 CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,object_id INTEGER,actor INTEGER,at TEXT,kind TEXT,before TEXT,after TEXT);
 CREATE TABLE IF NOT EXISTS import_previews(token TEXT PRIMARY KEY,user_id INTEGER,fingerprint TEXT,expires TEXT);
 CREATE TABLE IF NOT EXISTS sources(name TEXT PRIMARY KEY,url TEXT,interval_hours INTEGER DEFAULT 24,enabled INTEGER DEFAULT 0,last_success TEXT,last_checksum TEXT,last_attempt TEXT);
 CREATE TABLE IF NOT EXISTS public_permit_cards(document_id INTEGER PRIMARY KEY REFERENCES documents(id),checked TEXT NOT NULL,payload TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS registry_runs(id INTEGER PRIMARY KEY,regions TEXT NOT NULL,state TEXT NOT NULL, requested TEXT NOT NULL,updated TEXT NOT NULL,stats TEXT,error TEXT,auto INTEGER NOT NULL DEFAULT 0);
 CREATE TABLE IF NOT EXISTS registry_snapshots(scope TEXT PRIMARY KEY,checksum TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS national_reports(run_id INTEGER PRIMARY KEY REFERENCES registry_runs(id),completed TEXT NOT NULL,month TEXT NOT NULL,filename TEXT NOT NULL,checksum TEXT NOT NULL,count INTEGER NOT NULL,period TEXT);
 CREATE TABLE IF NOT EXISTS national_report_objects(object_id INTEGER PRIMARY KEY REFERENCES objects(id),run_id INTEGER NOT NULL REFERENCES national_reports(run_id));
 CREATE TABLE IF NOT EXISTS filters(id INTEGER PRIMARY KEY,user_id INTEGER,name TEXT,query TEXT);
 CREATE TABLE IF NOT EXISTS object_fact_state(object_id INTEGER REFERENCES objects(id),field TEXT,version_id INTEGER REFERENCES versions(id),observed TEXT,value TEXT,PRIMARY KEY(object_id,field));
 CREATE TABLE IF NOT EXISTS note_versions(id INTEGER PRIMARY KEY,note_id INTEGER REFERENCES notes(id),editor INTEGER REFERENCES users(id),at TEXT,old_text TEXT,new_text TEXT);
 CREATE TABLE IF NOT EXISTS contact_batch_baselines(actor INTEGER NOT NULL, oid INTEGER NOT NULL, stamp TEXT NOT NULL, baseline TEXT NOT NULL, PRIMARY KEY(actor,oid));
 CREATE TABLE IF NOT EXISTS contact_evidence(oid INTEGER NOT NULL,url TEXT NOT NULL,checked TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(oid,url));
 CREATE TABLE IF NOT EXISTS contact_jobs(company_id INTEGER PRIMARY KEY REFERENCES companies(id),requested TEXT,requested_by INTEGER REFERENCES users(id),status TEXT DEFAULT 'pending',checked TEXT,error TEXT);
 CREATE TABLE IF NOT EXISTS company_checks(id INTEGER PRIMARY KEY,company_id INTEGER REFERENCES companies(id),actor INTEGER REFERENCES users(id),legal_name TEXT,url TEXT,checked TEXT,state TEXT);
 CREATE TABLE IF NOT EXISTS object_aliases(source TEXT,official_id TEXT,object_id INTEGER REFERENCES objects(id),PRIMARY KEY(source,official_id));
 CREATE TABLE IF NOT EXISTS merges(id INTEGER PRIMARY KEY,source_id INTEGER REFERENCES objects(id),target_id INTEGER REFERENCES objects(id),actor INTEGER REFERENCES users(id),at TEXT,snapshot TEXT,undone TEXT);
 CREATE TABLE IF NOT EXISTS dictionaries(kind TEXT,value TEXT,PRIMARY KEY(kind,value));
 CREATE INDEX IF NOT EXISTS idx_objects_effective_coords ON objects(coalesce(manual_lat,lat),coalesce(manual_lon,lon));CREATE INDEX IF NOT EXISTS idx_objects_address ON objects(address);CREATE INDEX IF NOT EXISTS idx_docs_object ON documents(object_id);CREATE INDEX IF NOT EXISTS idx_objects_queue ON objects(status,owner,next_action);''');
 cols={r[1] for r in c.execute('PRAGMA table_info(objects)')}
 for k,t in [('manual_category','TEXT'),('manual_category_reason','TEXT'),('merged_into','INTEGER REFERENCES objects(id)'),('priority','INTEGER NOT NULL DEFAULT 0'),('added_month','TEXT'),('project_key','TEXT'),('project_pinned','INTEGER NOT NULL DEFAULT 0')]:
  if k not in cols:c.execute(f'ALTER TABLE objects ADD COLUMN {k} {t}')
 action_cols={r[1] for r in c.execute('PRAGMA table_info(actions)')}
 for k,t in [('title',"TEXT NOT NULL DEFAULT 'Наступна дія'"),('assignee','INTEGER REFERENCES users(id)')]:
  if k not in action_cols:c.execute(f'ALTER TABLE actions ADD COLUMN {k} {t}')
 c.execute('CREATE INDEX IF NOT EXISTS idx_actions_open ON actions(object_id,due) WHERE closed IS NULL')
 c.execute('CREATE INDEX IF NOT EXISTS idx_actions_assignee ON actions(assignee,object_id) WHERE closed IS NULL')
 c.execute('UPDATE objects SET next_action=(SELECT min(due) FROM actions WHERE object_id=objects.id AND closed IS NULL) WHERE EXISTS (SELECT 1 FROM actions WHERE object_id=objects.id AND closed IS NULL) AND next_action IS NOT (SELECT min(due) FROM actions WHERE object_id=objects.id AND closed IS NULL)')
 c.execute('UPDATE objects SET added_month=kyiv_month(created) WHERE added_month IS NULL AND created IS NOT NULL')
 c.execute('CREATE INDEX IF NOT EXISTS idx_objects_added_month ON objects(added_month)')
 c.execute('CREATE INDEX IF NOT EXISTS idx_objects_region ON objects(region)')
 c.execute('CREATE INDEX IF NOT EXISTS idx_participants_document ON participants(document_id,version_id)')
 # Cover MAX(issued) and the document-date predicates without touching wide detail rows.
 c.execute('CREATE INDEX IF NOT EXISTS idx_docs_object_issued ON documents(object_id,issued)')
 # Keep dictionaries cheap after a nationwide import; SQLite can walk covering indexes.
 for col in ('locality','category','work_type','consequence','source'):
  c.execute(f'CREATE INDEX IF NOT EXISTS idx_objects_options_{col} ON objects({col}) WHERE {col} IS NOT NULL')
 for category in ('Склад/логістика','Промисловість','Комерція','Житло','Інфраструктура','Інше','Невідомо'):
  c.execute('INSERT OR IGNORE INTO dictionaries VALUES(?,?)',('category',category))
 if 'kind' not in {r[1] for r in c.execute('PRAGMA table_info(registry_runs)')}:
  c.execute("ALTER TABLE registry_runs ADD COLUMN kind TEXT NOT NULL DEFAULT 'archive'")
 from edessb_details import fresh_schema,sweep_schema,_init as regional_schema,company_job_schema
 fresh_schema(c);sweep_schema(c);regional_schema(c);company_job_schema(c)
 c.execute("CREATE TABLE IF NOT EXISTS app_migrations(name TEXT PRIMARY KEY)")
 if c.execute("INSERT OR IGNORE INTO app_migrations VALUES('website_contact_review')").rowcount:
  c.execute("UPDATE public_company_jobs SET due=? WHERE state IN ('done','error') AND company_id IN (SELECT id FROM companies WHERE code IN ('23269791','40670306','32461721','32126676'))",(now(),))

 c.execute('CREATE INDEX IF NOT EXISTS idx_project_anchor ON objects(project_key,(revision>0 OR project_pinned) DESC,id) WHERE project_key IS NOT NULL AND merged_into IS NULL')
 if c.execute('PRAGMA user_version').fetchone()[0]<7:
  candidates=c.execute("SELECT id FROM objects WHERE source='edessb' AND title GLOB '*:*:*:*' AND lat IS NOT NULL AND lon IS NOT NULL")
  for (oid,) in candidates:refresh_project_key(c,oid)
 c.execute('PRAGMA user_version=7');c.commit()
def password(p,salt=None):
 salt=salt or secrets.token_hex(16);return salt+'$'+hashlib.pbkdf2_hmac('sha256',p.encode(),salt.encode(),250000).hex()
def check_password(p,stored):return hmac.compare_digest(password(p,stored.split('$')[0]),stored)
def parse_file(raw,name):
 if len(raw)>100*1024**2:raise ValueError('Файл завеликий')
 if name.lower().endswith('.zip'):
  with zipfile.ZipFile(io.BytesIO(raw)) as z:
   entries=[i for i in z.infolist() if not i.is_dir()];
   if sum(i.file_size for i in entries)>400*1024**2:raise ValueError('Архів завеликий')
   if not entries or any(not i.filename.lower().endswith(('.json','.csv')) for i in entries):raise ValueError('Непідтримувана структура архіву')
   return [r for i in entries for r in parse_file(z.read(i),i.filename)]
 text=raw.decode('utf-8-sig')
 if name.lower().endswith('.csv'):
  reader=csv.DictReader(io.StringIO(text))
  if not reader.fieldnames or any(not k for k in reader.fieldnames) or len(set(reader.fieldnames))!=len(reader.fieldnames):raise ValueError('Пошкоджена структура CSV')
  rows=list(reader)
  if any(None in r for r in rows):raise ValueError('Рядок CSV має зайві колонки')
  return rows
 if name.lower().endswith('.json'):
  data=json.loads(text)
  if isinstance(data,list):return data
 raise ValueError('Очікується масив JSON або CSV; невідома схема не імпортується')
FIELDS=['document_id','object_id','number','type','state','issued','modified','url','title','address','region','locality','category','work_type','consequence','lat','lon','participants']
def validate(r):
 if not isinstance(r,dict):raise ValueError('Рядок не є об’єктом')
 if not str(r.get('document_id') or '').strip() or not str(r.get('object_id') or '').strip():raise ValueError('Немає підтверджених ключів документа та об’єкта')
 x={k:r[k] for k in FIELDS if k in r and r[k] not in ('',None)}
 for k in list(x):
  if k in ('participants','lat','lon'):continue
  if not isinstance(x[k],(str,int,float)):raise ValueError('Невірний тип поля '+k)
  x[k]=str(x[k]).strip()
  if len(x[k])>16000:raise ValueError('Завелике поле '+k)
 for k in ('document_id','object_id'):
  if not x[k] or len(x[k])>300:raise ValueError('Некоректний ключ')
 for k in ('issued','modified'):
  if k in x:x[k]=dt.date.fromisoformat(str(x[k])[:10]).isoformat()
 if ('lat' in x)!=('lon' in x):raise ValueError('Неповна геопозиція')
 if 'lat' in x:
  x['lat'],x['lon']=float(x['lat']),float(x['lon'])
  if not -90<=x['lat']<=90 or not -180<=x['lon']<=180:raise ValueError('Некоректні координати')
 ps=x.get('participants',[])
 if not isinstance(ps,list):raise ValueError('Невірний формат учасників')
 x['participants']=[{k:str(p[k]) for k in ('name','code','role','entity_type') if p.get(k) and (k!='code' or re.fullmatch(r'\d{8}',str(p[k])))} for p in ps if isinstance(p,dict) and p.get('name') and p.get('role') and (re.fullmatch(r'\d{8}',str(p.get('code',''))) or p.get('entity_type')=='company')]
 return x
def preview(rows):
 good=[];bad=[]
 for r in rows:
  try:good.append(validate(r))
  except (ValueError,TypeError,OverflowError) as e:bad.append((str(e),digest(r)))
 return good,bad
def audit(c,oid,actor,kind,before,after):c.execute('INSERT INTO audit(object_id,actor,at,kind,before,after) VALUES(?,?,?,?,?,?)',(oid,actor,now(),kind,json.dumps(before,ensure_ascii=False),json.dumps(after,ensure_ascii=False)))
def ingest(c,source,rows,checksum='',period='',fail=False):
 good,bad=preview(rows);stats=dict(objects=0,documents=0,versions=0,unchanged=0,conflicts=0,rejected=len(bad));c.execute('BEGIN IMMEDIATE');iid=c.execute('INSERT INTO imports(source,started,status,checksum,period,schema_version) VALUES(?,?,?,?,?,?)',(source,now(),'running',checksum,period,'canonical-1')).lastrowid;c.commit()
 try:
  c.execute('BEGIN IMMEDIATE')
  for reason,h in bad:c.execute('INSERT INTO quarantine(import_id,reason,record_hash) VALUES(?,?,?)',(iid,reason,h))
  for x in good:
   old=c.execute('SELECT * FROM documents WHERE source=? AND official_id=?',(source,x['document_id'])).fetchone();obj=c.execute('SELECT * FROM objects WHERE id=coalesce((SELECT object_id FROM object_aliases WHERE source=? AND official_id=?),(SELECT id FROM objects WHERE source=? AND official_id=?))',(source,x['object_id'],source,x['object_id'])).fetchone();h=digest(x)
   if old and (not obj or old['object_id']!=obj['id']):
    c.execute('INSERT INTO conflicts(object_id,document_id,reason,payload) VALUES(?,?,?,?)',(old['object_id'],old['id'],'Документ посилається на інший об’єкт',json.dumps(x,ensure_ascii=False)));stats['conflicts']+=1;continue
   if not obj:
    oid=c.execute('INSERT INTO objects(source,official_id,created,checked,changed,added_month) VALUES(?,?,?,?,?,?)',(source,x['object_id'],now(),now(),now(),today()[:7])).lastrowid;stats['objects']+=1
   else:oid=obj['id']
   if not obj and x.get('address') and (source!='edessb' or x['address'].count(',')>=3):
    for candidate in c.execute('SELECT id FROM objects WHERE id!=? AND merged_into IS NULL AND address=? LIMIT 20',(oid,x['address'])).fetchall():
     c.execute('INSERT INTO conflicts(object_id,reason,payload) VALUES(?,?,?)',(oid,'Однакова адреса; автоматичне злиття заборонене',json.dumps({'candidate_id':candidate['id'],'address':x['address']},ensure_ascii=False)));stats['conflicts']+=1
   if old and c.execute('SELECT 1 FROM versions WHERE document_id=? AND hash=?',(old['id'],h)).fetchone():stats['unchanged']+=1;continue
   c.execute('UPDATE objects SET checked=? WHERE id=?',(now(),oid))
   if not old:
    did=c.execute('INSERT INTO documents(source,official_id,object_id) VALUES(?,?,?)',(source,x['document_id'],oid)).lastrowid;stats['documents']+=1
   else:did=old['id']
   vid=c.execute('INSERT INTO versions(document_id,hash,modified,payload,received) VALUES(?,?,?,?,?)',(did,h,x.get('modified'),json.dumps(x,ensure_ascii=False),now())).lastrowid;stats['versions']+=1
   for p in x['participants']:
    cid=None
    if re.fullmatch(r'\d{8}',p.get('code','')):
     c.execute('INSERT OR IGNORE INTO companies(code,name) VALUES(?,?)',(p['code'],p['name']));cid=c.execute('SELECT id FROM companies WHERE code=?',(p['code'],)).fetchone()[0]
    c.execute('INSERT OR IGNORE INTO participants(document_id,version_id,company_id,name,role) VALUES(?,?,?,?,?)',(did,vid,cid,p['name'],p['role']))
   archive_promotes_live=(source=='edessb' and old and str(old['url']).startswith('https://e-construction.gov.ua/document_detail/')
                          and str(x.get('url','')).startswith('https://data.gov.ua/') and bool(x.get('modified'))
                          and x['modified']>=(old['modified'] or ''))
   if old and not archive_promotes_live and (not old['modified'] or not x.get('modified') or old['modified']==x.get('modified')):
    c.execute('INSERT INTO conflicts(object_id,document_id,reason,payload) VALUES(?,?,?,?)',(oid,did,'Неясний порядок версій',json.dumps(x,ensure_ascii=False)));stats['conflicts']+=1;continue
   if old and x['modified']<old['modified']:continue
   for k in ('number','type','state','issued','modified','url'):
    if k in x:c.execute(f'UPDATE documents SET {k}=? WHERE id=?',(x[k],did))
   c.execute('UPDATE documents SET current_hash=? WHERE id=?',(h,did))
   # Non-empty, ordered official facts only. Manual fields are never touched.
   for k in ('title','address','region','locality','category','work_type','consequence','lat','lon'):
    if k not in x:continue
    f=c.execute('SELECT * FROM object_fact_state WHERE object_id=? AND field=?',(oid,k)).fetchone();v=json.dumps(x[k],ensure_ascii=False);date=x.get('modified')
    if not f or f['value']==v or (date and f['observed'] and (date>f['observed'] or (archive_promotes_live and date==f['observed']))):
     if f and f['value']==v and f['observed'] and (not date or date<f['observed']):continue
     c.execute(f'UPDATE objects SET {k}=? WHERE id=?',(x[k],oid));c.execute('INSERT INTO object_fact_state VALUES(?,?,?,?,?) ON CONFLICT(object_id,field) DO UPDATE SET version_id=excluded.version_id,observed=excluded.observed,value=excluded.value',(oid,k,vid,date,v))
    elif not date or not f['observed'] or date==f['observed']:
     c.execute('INSERT INTO conflicts(object_id,document_id,reason,payload) VALUES(?,?,?,?)',(oid,did,'Конфлікт офіційного факту',json.dumps({'field':k,'old':json.loads(f['value']),'new':x[k]},ensure_ascii=False)));stats['conflicts']+=1
   if source=='edessb' and (PARCEL_RE.search(x.get('title','')) or (obj and obj['project_key'])):refresh_project_key(c,oid)
   c.execute('UPDATE objects SET changed=? WHERE id=?',(now(),oid));audit(c,oid,None,'import',dict(old) if old else {},x)
  if fail:raise RuntimeError('Тестовий обрив')
  status='partial' if bad or stats['conflicts'] else 'success';c.execute('UPDATE imports SET finished=?,status=?,stats=? WHERE id=?',(now(),status,json.dumps(stats),iid));c.commit();return stats|{'status':status}
 except Exception:
  c.rollback();c.execute('UPDATE imports SET finished=?,status=? WHERE id=?',(now(),'failed',iid));c.commit();raise

def backup(c,dest):
 dest=Path(dest);dest.parent.mkdir(parents=True,exist_ok=True);b=sqlite3.connect(dest);c.backup(b);b.close()

