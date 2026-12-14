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

def registry_tick(c,auto):
 from edessb import archive,process
 with lock('registry:edessb'):
  # Only one worker owns this lock, including across launcher restarts.
  c.execute("UPDATE registry_runs SET state='queued',updated=? WHERE state='running'",(now(),));c.commit()
  job=c.execute("SELECT * FROM registry_runs WHERE state='queued' ORDER BY id LIMIT 1").fetchone()
  if not job and auto:
   last=c.execute("SELECT updated,state FROM registry_runs WHERE auto=1 ORDER BY id DESC LIMIT 1").fetchone()
   delay=24 if last and last['state']=='done' else 1
   if not last or dt.datetime.fromisoformat(last['updated'])+dt.timedelta(hours=delay)<=dt.datetime.now(dt.timezone.utc):
    cursor=c.execute("INSERT INTO registry_runs(regions,state,requested,updated,auto) VALUES('[]','queued',?,?,1)",(now(),now()))
    c.commit()
    job=c.execute('SELECT * FROM registry_runs WHERE id=?',(cursor.lastrowid,)).fetchone()
  if not job:return
  jid=job['id'];scope=job['regions']
  def write(state,stats=None,error=None):
   c.execute('UPDATE registry_runs SET state=?,updated=?,stats=?,error=? WHERE id=?',(state,now(),json.dumps(stats) if stats is not None else None,error,jid));c.commit()
  try:
   write('running',{'phase':'Завантаження офіційного архіву'})
   path,sha=archive(DB.parent.parent/'cache' if DB.parent.name=='database' else DB.parent/'cache')
   old=c.execute('SELECT checksum FROM registry_snapshots WHERE scope=?',(scope,)).fetchone()
   all_regions=c.execute("SELECT checksum FROM registry_snapshots WHERE scope='[]'").fetchone()
   if (old and old[0]==sha) or (all_regions and all_regions[0]==sha):
    write('done',{'cached':True});return
   stats=process(c,path,tuple(json.loads(scope)),progress=lambda p:write('running',p))
   c.execute('INSERT OR REPLACE INTO registry_snapshots VALUES(?,?)',(scope,sha));c.commit()
   write('done',stats)
  except Exception as e:
   c.rollback()
   from urllib.error import HTTPError,URLError
   msg=('Джерело відповіло HTTP '+str(e.code) if isinstance(e,HTTPError) else 'Не вдалося зв’язатися з порталом відкритих даних' if isinstance(e,URLError) else str(e)[:180])
   write('failed',error=msg)

def main():
 p=argparse.ArgumentParser();p.add_argument('--config',default='sources.json');p.add_argument('--once',action='store_true');p.add_argument('--no-backup',action='store_true');p.add_argument('--backup-dir',default='backups');p.add_argument('--retention',type=int,default=30);a=p.parse_args();c=connect();init(c)
 while True:
  conf=json.loads(Path(a.config).read_text(encoding='utf-8')) if Path(a.config).exists() else {}
  try:registry_tick(c,conf.get("edessb_registry",{}).get("enabled",True))
  except RuntimeError:pass
  for name,cfg in conf.items():
   if name=="edessb_registry":continue
   c.execute('INSERT INTO sources(name,url,interval_hours,enabled) VALUES(?,?,?,?) ON CONFLICT(name) DO UPDATE SET url=excluded.url,interval_hours=excluded.interval_hours,enabled=excluded.enabled',(name,cfg['url'],max(1,int(cfg.get('interval_hours',24))),int(bool(cfg.get('enabled')))));c.commit()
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
  if a.once:break
  time.sleep(3)
 c.close()
if __name__=='__main__':main()
