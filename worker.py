"""Independent scheduler. Only explicitly configured public URLs and mappings are used."""
from core import *
from urllib.request import Request,urlopen
from urllib.parse import urlparse,unquote
from contextlib import contextmanager
import argparse,time

@contextmanager
def lock(name):
 p=DB.parent/'locks'/(hashlib.sha256(name.encode()).hexdigest()+'.lock');p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('a+b') as f:
  if os.name=='nt':
   import msvcrt
   f.seek(0);f.write(b'0');f.flush();f.seek(0)
   try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
   except OSError:raise RuntimeError('Імпорт цього джерела вже виконується')
   try:yield
   finally:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
  else:
   import fcntl
   try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
   except BlockingIOError:raise RuntimeError('Імпорт цього джерела вже виконується')
   try:yield
   finally:fcntl.flock(f,fcntl.LOCK_UN)

def fetch(url,headers=None,limit=100*1024**2):
 if urlparse(url).scheme!='https' or urlparse(url).hostname not in ('data.gov.ua','e-construction.gov.ua'):raise ValueError('Дозволено лише HTTPS офіційних джерел')
 with urlopen(Request(url,headers={'User-Agent':'Strider/0.1 (public data importer)',**(headers or {})}),timeout=30) as r:
  if urlparse(r.url).scheme!='https' or urlparse(r.url).hostname not in ('data.gov.ua','e-construction.gov.ua'):raise ValueError('Перенаправлення за межі джерела')
  raw=r.read(limit+1)
  if len(raw)>limit:raise ValueError('Завантаження перевищує ліміт')
  return raw,r.headers,r.url

def run_source(c,name,config):
 with lock(name):
  c.execute("UPDATE imports SET status='interrupted',finished=? WHERE source=? AND status='running'",(now(),name));c.commit()
  c.execute('UPDATE sources SET last_attempt=? WHERE name=?',(now(),name));c.commit()
  try:
   url=config['url'];md5=None
   if config.get('resource_page'):
    from html import unescape
    html=fetch(config['resource_page'],limit=4*1024**2)[0].decode('utf-8')
    links=re.findall(r'href=[\"\']([^\"\']+/download/[^\"\']+)[\"\']',html)
    from urllib.parse import urljoin
    # Resource page can contain historical versions. Use only current download URL.
    links=[urljoin(config['resource_page'],unescape(s)) for s in links if '/download/' in s and (not config.get('filename_prefix') or Path(urlparse(s).path).name.startswith(config['filename_prefix']))]
    if not links:raise ValueError('На сторінці не знайдено очікуваного посилання')
    url=links[0]
    matches=re.findall(r'Контрольна сума файлу.{0,500}?\b([a-f0-9]{32})\b',html,re.I|re.S)
    md5=matches[0] if matches else None
   old=c.execute('SELECT last_checksum FROM sources WHERE name=?',(name,)).fetchone()
   if md5 and old and old[0]=='md5:'+md5:
    c.execute("INSERT INTO imports(source,started,finished,status,stats,checksum) VALUES(?,?,?,?,?,?)",(name,now(),now(),'unchanged',json.dumps({'reason':'Контрольна сума джерела не змінилась'}),'md5:'+md5));c.commit();return
   raw,headers,resolved=fetch(url);sha=hashlib.sha256(raw).hexdigest()
   if md5 and hashlib.md5(raw).hexdigest()!=md5:raise ValueError('Контрольна сума архіву не збігається')
   marker='md5:'+md5 if md5 else 'sha256:'+sha
   if old and old[0]==marker:
    c.execute("INSERT INTO imports(source,started,finished,status,stats,checksum) VALUES(?,?,?,?,?,?)",(name,now(),now(),'unchanged',json.dumps({'reason':'Вміст незмінний'}),marker));c.commit();return
   rows=parse_file(raw,Path(unquote(urlparse(resolved).path)).name);mapping=config.get('mapping',{})
   if not mapping and not config.get('canonical'):raise ValueError('Потрібне перевірене зіставлення полів')
   if mapping:rows=[{dest:r.get(src) for dest,src in mapping.items()} if isinstance(r,dict) else r for r in rows]
   good,bad=preview(rows)
   if not good:raise ValueError('Жодного валідного рядка; схема не підтверджена')
   stats=ingest(c,name,rows,sha,config.get('period',''))
   if stats['status']=='success':c.execute('UPDATE sources SET last_success=?,last_checksum=? WHERE name=?',(now(),marker,name));c.commit()
  except Exception as e:
   c.rollback();c.execute('INSERT INTO imports(source,started,finished,status,stats) VALUES(?,?,?,?,?)',(name,now(),now(),'failed',json.dumps({'error':type(e).__name__,'reason':str(e)[:300]},ensure_ascii=False)));c.commit()

def reports_dir():
 return Path(os.environ.get('STRIDER_REPORTS',str(DB.parent/'reports')))

def national_status(c):
 row=c.execute("SELECT n.* FROM national_reports n JOIN registry_runs r ON r.id=n.run_id WHERE r.kind='archive' ORDER BY completed DESC,run_id DESC LIMIT 1").fetchone()
 last=dict(row) if row else None
 if last:last['period']=json.loads(last['period'] or 'null')
 due_before=dt.datetime.now(dt.timezone.utc)
 due=dt.datetime.fromisoformat(last['completed'])+dt.timedelta(days=30) if last else None
 import math
 return {'last':last,'due':due.isoformat() if due else None,'days_left':max(0,math.ceil((due-due_before).total_seconds()/86400)) if due else 0}


def archive_check(c):
 from edessb import archive_catalog
 d=archive_catalog()
 last=national_status(c)['last']
 installed=None
 if last:
  row=c.execute('SELECT stats FROM registry_runs WHERE id=?',(last['run_id'],)).fetchone()
  st=json.loads(row['stats'] or '{}') if row else {}
  installed={'period':last['period'],'token':st.get('archive_token'),'version':st.get('archive_version')}
 state='first' if not installed else ('current' if installed['token']==d['token'] else
      'older' if installed['period'] and installed['period'].get('to','')>d['period']['to'] else
      'unverified' if not installed['token'] and installed['period']==d['period'] else 'available')
 return {'state':state,'installed':installed,**{k:d[k] for k in ('period','version','token')}}

def make_report(c, jid, sha, period, coverage,*,sweep=None,regions=None,area_results=None):
 # Append an immutable baseline or delta; each object appears in one report.
 import gzip
 directory=reports_dir()
 directory.mkdir(parents=True,exist_ok=True)
 stamp=now()
 month=kyiv_month(stamp)
 name='strider-ukraine-'+month+'-'+str(jid)+'.jsonl.gz'
 dest=directory/name
 tmp=dest.with_suffix('.tmp')
 c.execute('BEGIN IMMEDIATE')
 try:
  condition=''
  args=()
  if sweep is not None:
   condition=" AND o.id IN (SELECT ld.object_id FROM live_sweep_seen ls JOIN documents ld ON ld.official_id=ls.number AND ld.source='edessb' WHERE ls.sweep=? AND ls.result='new')"
   args=(sweep,)
  cur=c.execute('''SELECT id,official_id,title,address,region,locality,category,work_type,consequence,lat,lon,created,added_month
   FROM objects o WHERE source='edessb' AND merged_into IS NULL
   AND NOT EXISTS(SELECT 1 FROM national_report_objects m WHERE m.object_id=o.id)'''+condition+' ORDER BY id',args)
  count=0
  c.execute('INSERT INTO national_reports VALUES(?,?,?,?,?,?,?)',(jid,stamp,month,name,sha,0,json.dumps(period)))
  with gzip.open(tmp,'wt',encoding='utf-8',newline='\n') as out:
   def line(row):out.write(json.dumps(row,ensure_ascii=False,separators=(',',':'))+'\n')
   line({'schema':'strider/ukraine-v1','run_id':jid,'month':month,'generated':stamp,
    'archive_sha256':sha if sweep is None else None,'archive_period':period if sweep is None else None,
    'source_periods':coverage,'scope':'UA' if regions is None else regions,
    'feed':'archive' if sweep is None else 'public-live','area_results':area_results})
   for row in cur:
    obj=dict(row); oid=obj.pop('id')
    obj['documents']=[json.loads(d[0]) for d in c.execute(
        "SELECT v.payload FROM documents d JOIN versions v ON v.document_id=d.id AND v.hash=d.current_hash WHERE d.object_id=? AND d.source='edessb' ORDER BY d.id",(oid,))]
    line(obj)
    c.execute('INSERT INTO national_report_objects VALUES(?,?)',(oid,jid))
    count+=1
  c.execute('UPDATE national_reports SET count=? WHERE run_id=?',(count,jid))
  os.replace(tmp,dest)
  c.commit()
  return {'month':month,'filename':name,'count':count,'completed':stamp}
 except Exception:
  c.rollback()
  dest.unlink(missing_ok=True)
  raise
 finally:
  tmp.unlink(missing_ok=True)

def queue_initial_archive(c,enabled):
 # One automatic attempt per profile; do not repeatedly download after failure.
 if not enabled or c.execute("SELECT 1 FROM registry_runs WHERE kind='archive' LIMIT 1").fetchone():return
 c.execute('BEGIN IMMEDIATE')
 c.execute("""INSERT INTO registry_runs(regions,state,requested,updated,auto)
              SELECT '[]','queued',?,?,2
              WHERE NOT EXISTS(SELECT 1 FROM registry_runs WHERE kind='archive')
                AND NOT EXISTS(SELECT 1 FROM registry_snapshots WHERE scope='[]')""",(now(),now()))
 c.commit()

def registry_iteration(c,cfg):
 try:queue_initial_archive(c,cfg.get('enabled',True) and bool(os.environ.get('STRIDER_ROOT'))
                           and cfg.get('initial_archive',True))
 except sqlite3.Error:c.rollback()
 # A waiting live sweep gets its first network turn before a large archive import.
 # An independently requested ZIP still gets a turn even when the portal is unavailable.
 live_first=False
 try:
  if c.execute("SELECT 1 FROM live_sweeps WHERE state='queued' LIMIT 1").fetchone():
   live_first=bool(live_schedule(c,cfg.get('enabled',True)))
 except (RuntimeError,sqlite3.Error):c.rollback()
 try:registry_tick(c,False)
 except (RuntimeError,sqlite3.Error):c.rollback()
 if live_first:return True
 try:return live_schedule(c,cfg.get('enabled',True))
 except (RuntimeError,sqlite3.Error):c.rollback();return False

def registry_tick(c,auto,*,history=True):
 from edessb import HISTORY,archive,archive_catalog,process
 with lock('registry:edessb'):
  # Only one worker owns this lock, including across launcher restarts.
  c.execute("UPDATE registry_runs SET state='queued',updated=? WHERE state='running' AND kind='archive'",(now(),));c.commit()
  job=c.execute("SELECT * FROM registry_runs WHERE state='queued' AND kind='archive' ORDER BY id LIMIT 1").fetchone()
  if not job and auto:
   last=c.execute("SELECT updated,state FROM registry_runs WHERE kind='archive' AND regions='[]' ORDER BY id DESC LIMIT 1").fetchone()
   retry_ready=not last or last['state']!='failed' or dt.datetime.fromisoformat(last['updated'])+dt.timedelta(hours=1)<=dt.datetime.now(dt.timezone.utc)
   if not national_status(c)['days_left'] and retry_ready:
    cursor=c.execute("INSERT INTO registry_runs(regions,state,requested,updated,auto) VALUES('[]','queued',?,?,1)",(now(),now()))
    c.commit()
    job=c.execute('SELECT * FROM registry_runs WHERE id=?',(cursor.lastrowid,)).fetchone()
  if not job:return
  jid=job['id'];scope=job['regions']
  pin=json.loads(job['stats'] or '{}').get('requested_archive_token')
  chosen=None
  def write(state,stats=None,error=None):
   stats=(stats or {})|({'requested_archive_token':pin} if pin else {})|({'archive_token':chosen['token'],'archive_version':chosen['version']} if chosen else {})
   c.execute('UPDATE registry_runs SET state=?,updated=?,stats=?,error=? WHERE id=?',(state,now(),json.dumps(stats),error,jid));c.commit()
  try:
   write('running',{'phase':'Завантаження офіційного архіву'})
   prev_report=c.execute('SELECT * FROM national_reports WHERE run_id=?',(jid,)).fetchone()
   if prev_report:
    write('done',{'cached':True,'archive_period':json.loads(prev_report['period']),'report':dict(prev_report)});return
   cache=DB.parent.parent/'cache' if DB.parent.name=='database' else DB.parent/'cache'
   coverage=[]
   if scope=='[]' and history and job['auto']!=2:
    for entry in HISTORY:
     scope_key='history:'+str(entry[0])
     archived=c.execute('SELECT checksum FROM registry_snapshots WHERE scope=?',(scope_key,)).fetchone()
     bounds={'from':entry[1],'to':entry[2]}
     if not archived:
      write('running',{'phase':'Історичний архів '+entry[1][:4]})
      previous,checksum,bounds=archive(cache,entry)
      info=process(c,previous,progress=lambda p:write('running',p|{'phase':'Історичний архів '+entry[1][:4]+' · '+str(p['scanned'])+' записів'}))
      if not info['matched']:raise ValueError('Історичний архів не містить сумісних записів')
      c.execute('INSERT INTO registry_snapshots VALUES(?,?)',(scope_key,checksum));c.commit()
     else:checksum=archived[0]
     coverage.append(bounds|{'sha256':checksum})
   if pin:
    chosen=archive_catalog()
    if chosen['token']!=pin:raise ValueError('Офіційний файл змінився. Перевірте архів знову.')
   path,sha,period=archive(cache,candidate=chosen) if chosen else archive(cache)
   if not chosen and path.name=='edessb-current.zip':
    try:m=json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))
    except (OSError,ValueError):m={}
    if isinstance(m,dict) and m.get('sha')==sha and m.get('token'):
     chosen={'token':m['token'],'version':m.get('version')}
   if period:coverage.append(period|{'sha256':sha})
   old=c.execute('SELECT checksum FROM registry_snapshots WHERE scope=?',(scope,)).fetchone()
   all_regions=c.execute("SELECT checksum FROM registry_snapshots WHERE scope='[]'").fetchone()
   cached=(old and old[0]==sha) or (all_regions and all_regions[0]==sha)
   stats={'cached':True} if cached else process(c,path,tuple(json.loads(scope)),progress=lambda p:write('running',p))
   if not cached and not stats['matched']:raise ValueError('Поточний архів не містить сумісних записів')
   c.execute('INSERT OR REPLACE INTO registry_snapshots VALUES(?,?)',(scope,sha));c.commit()
   if scope=='[]':
    write('running',{'phase':'Збереження загальноукраїнського звіту'})
    stats['report']=make_report(c,jid,sha,period,coverage)
   write('done',{**stats,'archive_period':period})
   from edessb_details import reconcile_archived_sweep_issues,requeue_requested
   try:reconcile_archived_sweep_issues(c);requeue_requested(c)
   except sqlite3.Error:c.rollback()
  except Exception as e:
   c.rollback()
   from urllib.error import HTTPError,URLError
   msg=('Джерело відповіло HTTP '+str(e.code) if isinstance(e,HTTPError) else 'Не вдалося зв’язатися з порталом відкритих даних' if isinstance(e,URLError) else str(e)[:180])
   write('failed',error=msg)

def live_schedule(c,auto):
 from edessb_details import sweep_tick,sweep_status,sweep_request
 with lock('registry:public-pages'):
  d=sweep_status(c)
  if d['due'] is None:
   historical=c.execute("SELECT max(n.completed) FROM national_reports n JOIN registry_runs r ON r.id=n.run_id WHERE r.kind='archive'").fetchone()[0]
   c.execute('INSERT OR IGNORE INTO live_schedule_anchor VALUES(1,?)',(historical or now(),));c.commit()
   d=sweep_status(c)
  job=d['job']
  if job and job['state']=='report':
   if job['retry_after'] and job['retry_after']>now():return False
   jid=job['report_id']
   if jid is None:
    cur=c.execute("INSERT INTO registry_runs(regions,state,requested,updated,kind) VALUES(?,'report',?,?,'live')",
                  (json.dumps(job['regions'],ensure_ascii=False),job['requested'],now()))
    jid=cur.lastrowid
    c.execute('UPDATE live_sweeps SET report_id=? WHERE id=?',(jid,job['id']));c.commit()
   area_info=job['areas']
   try:
    if not c.execute('SELECT 1 FROM national_reports WHERE run_id=?',(jid,)).fetchone():
     period={'from':job['first'],'to':job['last']}
     make_report(c,jid,'',period,[period],sweep=job['id'],regions=job['regions'],area_results=area_info)
    stamp=now()
    c.execute("UPDATE registry_runs SET state='done',updated=? WHERE id=?",(stamp,jid))
    c.execute("UPDATE live_sweeps SET state='done',completed=?,stamped=?,error=NULL,retry_after=NULL WHERE id=?",(stamp,stamp,job['id']))
    c.commit()
   except (OSError,sqlite3.Error) as e:
    c.rollback()
    c.execute("UPDATE live_sweeps SET error=?,stamped=?,retry_after=? WHERE id=?",('Не вдалося зберегти файл звіту: '+type(e).__name__,now(),(dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=5)).isoformat(),job['id']))
    c.commit()
   return True
  if auto and (not job or job['state']=='done'):
   if d['due'] and d['due']<=now():
    sweep_request(c)
  return sweep_tick(c)

def worker_config(path):
 try:
  conf=json.loads(Path(path).read_text(encoding='utf-8-sig'))
  if not isinstance(conf,dict) or any(not isinstance(v,dict) for v in conf.values()):raise ValueError()
  return conf
 except FileNotFoundError:return {}
 except (OSError,ValueError):
  # A malformed optional config cannot stop explicit object requests.
  return {'edessb_registry':{'enabled':False}}

def main():
 p=argparse.ArgumentParser();p.add_argument('--config',default='sources.json');p.add_argument('--once',action='store_true');p.add_argument('--no-backup',action='store_true');p.add_argument('--backup-dir',default='backups');p.add_argument('--retention',type=int,default=30);a=p.parse_args();c=connect();init(c)
 while True:
  conf=worker_config(a.config)
  from edessb_details import fresh_tick,regional_tick,public_company_tick,contact_worker_status
  contact_worker_status(c,now(),'contacts')
  contact_work=False
  try:
   with lock('registry:public-pages'):
    contact_work=regional_tick(c,target_only=True) or public_company_tick(c)
  except (RuntimeError,sqlite3.Error):c.rollback()
  contact_worker_status(c,now(),'registry')
  busy=registry_iteration(c,conf.get('edessb_registry',{}))
  if not busy and not contact_work:
   try:
    with lock('registry:public-pages'):
     if not fresh_tick(c):regional_tick(c)
   except (RuntimeError,sqlite3.Error):c.rollback()
  for name,cfg in conf.items():
   if name=="edessb_registry" or not isinstance(cfg.get('url'),str):continue
   try:interval=max(1,int(cfg.get('interval_hours',24)))
   except (ValueError,TypeError,OverflowError):continue
   c.execute('INSERT INTO sources(name,url,interval_hours,enabled) VALUES(?,?,?,?) ON CONFLICT(name) DO UPDATE SET url=excluded.url,interval_hours=excluded.interval_hours,enabled=excluded.enabled',(name,cfg['url'],interval,int(bool(cfg.get('enabled')))));c.commit()
   r=c.execute('SELECT * FROM sources WHERE name=?',(name,)).fetchone()
   if r['enabled'] and (not r['last_attempt'] or dt.datetime.fromisoformat(r['last_attempt'])+dt.timedelta(hours=r['interval_hours'])<=dt.datetime.now(dt.timezone.utc)):
    try:run_source(c,name,cfg)
    except RuntimeError:pass
  if not a.no_backup:
   out=Path(a.backup_dir)/(DB.stem+'-'+today()+'.sqlite3')
   if not out.exists():
    tmp=out.with_suffix('.tmp');backup(c,tmp);b=sqlite3.connect(tmp);ok=b.execute('PRAGMA integrity_check').fetchone()[0]=='ok';b.close()
    if ok:os.replace(tmp,out)
   for f in Path(a.backup_dir).glob(DB.stem+'-*.sqlite3'):
    if time.time()-f.stat().st_mtime>max(1,a.retention)*86400:f.unlink()
  contact_worker_status(c,now(),'idle')
  if a.once:break
  # Wake near a scheduled card/page retry rather than waiting another polling cycle.
  due=c.execute("""SELECT min(a.retry_due) FROM live_sweep_areas a JOIN live_sweeps s ON s.id=a.sweep
                   WHERE s.state='running' AND a.state IN ('running','queued') AND a.retry_due IS NOT NULL""").fetchone()[0]
  seconds=(dt.datetime.fromisoformat(due)-dt.datetime.now(dt.timezone.utc)).total_seconds() if due else 3
  time.sleep(max(.1,min(3,seconds)))
 c.close()
if __name__=='__main__':main()
