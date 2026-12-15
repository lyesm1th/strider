"""User-scoped Strider runtime, Git polling and validated immutable code releases."""
import contextlib, io, json, os, re, shutil, sqlite3, subprocess, sys, tarfile, tempfile, time, urllib.request, uuid
from pathlib import Path
from cloud_backup import snapshot, atomic_json, verify, database_path

DEFAULT_REPO='https://github.com/lyesm1th/strider.git'
DEFAULT_ROOT=Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'.local/share')))/'Strider'
FILES={'public_updates.py','edessb_details.py','edessb.py','app.py','core.py','demo.py','merge_ops.py','worker.py','inspect_source.py','cloud_backup.py','launcher_engine.py','launcher_ui.py','test_strider.py','test_launcher.py','http_test.py','README.md','ACCEPTANCE.md','SOURCE_AUDIT.md','LAUNCHER.md','sources.example.json','cloud.example.json','version.json','.gitignore','bootstrap.py','install.py','install.cmd','publish-first.ps1','credentials.py','publish_seed.py','browser_test.py','RELEASE.md','integration_launcher_test.py','test_https.py'}
DIRS={'static','assets','examples'}
RUNTIME_FILES={'public_updates.py','edessb_details.py','edessb.py','app.py','core.py','demo.py','merge_ops.py','worker.py','inspect_source.py','cloud_backup.py','launcher_engine.py','launcher_ui.py','sources.example.json','cloud.example.json','version.json','bootstrap.py','credentials.py'}


def runtime_allowed(name):
    return allowed(name) and (name in RUNTIME_FILES or name.split('/')[0] in DIRS)


def read_json(path, default=None):
    path=Path(path)
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def release_id(value):
    if re.fullmatch(r'seed-[0-9]+\.[0-9]+\.[0-9]+|[0-9a-f]{40,64}',str(value)): return value
    raise ValueError('Некоректний ідентифікатор версії')


def allowed(name):
    parts=name.split('/')
    if not all(p not in ('','.','..') and ':' not in p and '\\' not in p for p in parts): return False
    if name in FILES: return True
    if len(parts)<2 or parts[0] not in DIRS or any(p.startswith('.') for p in parts): return False
    if Path(name).suffix.lower() not in {'.js','.css','.html','.json','.tz','.svg','.png','.jpg','.jpeg','.webp','.ico','.woff','.woff2','.txt','.csv'}: return False
    return True


def copy_release(src,dst):
    src=Path(src); dst=Path(dst); dst.mkdir(parents=True,exist_ok=False)
    for f in src.rglob('*'):
        rel=f.relative_to(src).as_posix()
        if f.is_file() and not f.is_symlink() and runtime_allowed(rel):
            target=dst/rel; target.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(f,target)


def install(root,src,repo=DEFAULT_REPO):
    root=Path(root).resolve(); src=Path(src).resolve()
    for folder in ('app/versions','launcher','config','state','data','data/database','data/imports','data/exports','data/documents','data/cache','reports','backups/scheduled','backups/pre-update','backups/restore-test','backups/legacy-layout','logs','updates','runtime'):
        (root/folder).mkdir(parents=True,exist_ok=True)
    if not (root/'state'/'current.json').exists():
        seed_id=release_id('seed-'+read_json(src/'version.json')['version'])
        seed=root/'app'/'versions'/seed_id
        if not seed.exists():
            staging=seed.with_name(seed.name+'.'+uuid.uuid4().hex+'.tmp')
            try:
                copy_release(src,staging)
                os.replace(staging,seed)
            finally: shutil.rmtree(staging,ignore_errors=True)
        atomic_json(root/'state'/'current.json',{'release':seed_id,'previous':None})
    settings=root/'config'/'launcher.json'
    if not settings.exists(): atomic_json(settings,{'repo':repo,'branch':'main','port':8765})
    for a,b in [('sources.example.json','sources.json'),('cloud.example.json','cloud.json')]:
        if not (root/'config'/b).exists(): shutil.copyfile(src/a,root/'config'/b)
    # Unique machine prefix enables recovery of each computer without overwriting others.
    cloud=read_json(root/'config'/'cloud.json',{})
    if cloud.get('prefix') in ('strider/production','strider/production/PC-01'):
        cloud['prefix']='strider/production/'+uuid.uuid4().hex[:16]
        atomic_json(root/'config'/'cloud.json',cloud)
    # Keep a stable bootstrap, including on reinstallation.
    temp=root/'launcher'/('bootstrap-'+uuid.uuid4().hex+'.tmp')
    try:
        shutil.copyfile(src/'bootstrap.py',temp)
        os.replace(temp,root/'launcher'/'bootstrap.py')
    finally: temp.unlink(missing_ok=True)
    icon=src/'assets'/'strider.ico'
    if icon.exists():shutil.copyfile(icon,root/'launcher'/'strider.ico')
    return root


class GitSource:
    def __init__(self,root,repo,branch='main',allow_local=False):
        self.root=Path(root); self.cache=self.root/'app'/'git-cache'; self.repo=repo; self.branch=branch
        if not (re.fullmatch(r'https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\.git',repo) or (allow_local and Path(repo).is_absolute())):
            raise ValueError('Дозволено HTTPS URL GitHub без токена в адресі')
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_./-]*',branch) or '..' in branch: raise ValueError('Некоректна гілка')
    def git(self,*args,timeout=90,binary=False):
        env=os.environ.copy();env.update(GIT_TERMINAL_PROMPT='0',GCM_INTERACTIVE='Never')
        p=subprocess.run(['git',*map(str,args)],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if p.returncode: raise RuntimeError('Git: '+p.stderr.decode('utf-8','replace').strip()[-400:])
        return p.stdout if binary else p.stdout.decode().strip()
    def fetch(self):
        ref=f'refs/heads/{self.branch}'
        remote=self.git('ls-remote','--exit-code',self.repo,ref).split()
        if len(remote)!=2 or remote[1]!=ref: raise RuntimeError('Гілку GitHub не знайдено')
        commit=release_id(remote[0])
        if not (self.cache/'HEAD').exists(): self.git('init','--bare',self.cache)
        try:
            if self.git('-C',self.cache,'rev-parse','FETCH_HEAD')==commit: return commit
        except RuntimeError: pass
        self.git('-C',self.cache,'fetch','--no-tags','--depth=10',self.repo,ref)
        return release_id(self.git('-C',self.cache,'rev-parse','FETCH_HEAD'))
    def stage(self,commit):
        commit=release_id(commit); dest=self.root/'app'/'versions'/commit
        if dest.exists(): return dest
        archive=self.git('-C',self.cache,'archive','--format=tar',commit,binary=True,timeout=90)
        if len(archive)>100*1024*1024: raise ValueError('Занадто великий реліз')
        tmp=dest.with_name(dest.name+'.'+uuid.uuid4().hex+'.tmp');tmp.mkdir(parents=True)
        try:
            with tarfile.open(fileobj=io.BytesIO(archive)) as tf:
                total=0
                for m in tf:
                    if m.isdir(): continue
                    if not m.isfile(): raise ValueError('Реліз містить посилання або спеціальний файл')
                    if not runtime_allowed(m.name): continue
                    total+=m.size
                    if total>100*1024*1024: raise ValueError('Занадто великий реліз')
                    target=tmp/m.name;target.parent.mkdir(parents=True,exist_ok=True)
                    with tf.extractfile(m) as f,target.open('wb') as out: shutil.copyfileobj(f,out)
            validate_release(tmp)
            os.replace(tmp,dest)
            return dest
        finally: shutil.rmtree(tmp,ignore_errors=True)


class HTTPSGitHubSource:
    """Read-only GitHub REST API. No Git executable; archives pinned to a commit."""
    def __init__(self, root, repo=DEFAULT_REPO, branch='main', token=None):
        self.root=Path(root); self.branch=branch; self.token=token
        m=re.fullmatch(r'https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?',repo)
        if not m: raise ValueError('Некоректна адреса GitHub')
        self.base='https://api.github.com/repos/'+m.group(1)
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_./-]*',branch) or '..' in branch: raise ValueError('Некоректна гілка')
    def request(self, path, limit):
        import urllib.error, urllib.parse
        # Never forward credentials across redirects. GitHub archive redirects are signed.
        class SafeRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                u=urllib.parse.urlsplit(newurl)
                if u.scheme!='https' or u.hostname not in ('api.github.com','codeload.github.com'): raise ValueError('Недозволене перенаправлення GitHub')
                return urllib.request.Request(newurl,headers={'User-Agent':'Strider/0.3.2','Accept':'application/vnd.github+json'})
        headers={'User-Agent':'Strider/0.3.2','Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28'}
        if self.token: headers['Authorization']='Bearer '+self.token
        try:
            with urllib.request.build_opener(SafeRedirect()).open(urllib.request.Request(self.base+path,headers=headers),timeout=30) as r:
                data=r.read(limit+1)
                if len(data)>limit: raise ValueError('Перевищено ліміт завантаження')
                return data
        except urllib.error.HTTPError as e:
            if e.code in (401,403,404): raise RuntimeError('GitHub: перевірте доступ токена до приватного репозиторію або наявність збірки') from None
            raise RuntimeError('GitHub: HTTP '+str(e.code)) from None
    def fetch(self):
        import urllib.parse
        if not self.token: raise RuntimeError('Підключіть приватний GitHub у налаштуваннях')
        result=json.loads(self.request('/commits/'+urllib.parse.quote(self.branch,safe=''),1024*1024))
        return release_id(result['sha'])
    def stage(self, commit):
        commit=release_id(commit)
        if not re.fullmatch(r'[0-9a-f]{40}',commit): raise ValueError('Некоректний SHA')
        dest=self.root/'app'/'versions'/commit
        if dest.exists(): return dest
        archive=self.request('/tarball/'+commit,100*1024*1024)
        tmp=dest.with_name(dest.name+'.'+uuid.uuid4().hex+'.tmp');tmp.mkdir(parents=True)
        try:
            total=0; seen=set(); prefix=None
            with tarfile.open(fileobj=io.BytesIO(archive),mode='r:*') as tf:
                for m in tf:
                    if m.isdir(): continue
                    if not m.isfile(): raise ValueError('Архів містить спеціальний файл')
                    top,sep,name=m.name.partition('/')
                    if not sep or not top or (prefix is not None and top!=prefix): raise ValueError('Некоректна структура архіву')
                    prefix=top
                    if not runtime_allowed(name): continue
                    if name.casefold() in seen: raise ValueError('Дубль файлу')
                    seen.add(name.casefold());total+=m.size
                    if total>100*1024*1024: raise ValueError('Занадто великий реліз')
                    target=tmp/name;target.parent.mkdir(parents=True,exist_ok=True)
                    with tf.extractfile(m) as f,target.open('wb') as out: shutil.copyfileobj(f,out)
            validate_release(tmp);os.replace(tmp,dest);return dest
        finally: shutil.rmtree(tmp,ignore_errors=True)


def console_python():
    executable=Path(sys.executable)
    console=executable.with_name('python.exe')
    return str(console if os.name=='nt' and executable.name.lower()=='pythonw.exe' and console.exists() else executable)

def validate_release(path):
    path=Path(path)
    for name in ('app.py','core.py','worker.py','launcher_ui.py','launcher_engine.py','cloud_backup.py','credentials.py','bootstrap.py','version.json','static/index.html','assets/Europe-Kyiv.tz'):
        if not (path/name).is_file(): raise ValueError('У релізі відсутній '+name)
    version=tuple(int(n) for n in read_json(path/'version.json')['version'].split('.'))
    if version>=(0,3,4) and not all((path/f).is_file() for f in ('edessb.py','edessb_details.py')): raise ValueError('У релізі відсутній адаптер ЄДЕССБ')
    if version>=(0,3,2):
        required=['assets/launcher-bg.png','assets/company-logo.png','assets/strider-wordmark.png','assets/strider-icon.png','assets/strider.ico','static/company-logo.webp','static/strider-wordmark.png','static/strider-icon.png','static/strider-icon.svg','static/style.css','static/ui.js']
        required += ['assets/glass-'+kind+'-'+state+'.png' for kind in ('hero','action','small','footer') for state in ('normal','hover','disabled')]
        required += ['assets/glass-panel-normal.png','assets/glass-toolbar-normal.png']
        if version>=(0,3,20):required += ['static/leaflet.js','static/leaflet.css','static/leaflet-license.txt']
        for name in required:
            if not (path/name).is_file():raise ValueError('У релізі відсутній ресурс інтерфейсу '+name)
    for f in path.glob('*.py'): compile(f.read_bytes(),str(f),'exec')
    # Developer test files remain in GitHub; clients run a temporary DB smoke check.
    with tempfile.TemporaryDirectory(prefix='strider-check-') as td:
        env=os.environ.copy();env['STRIDER_DB']=str(Path(td)/'check.sqlite3');env['STRIDER_DEMO_DB']=str(Path(td)/'demo.sqlite3');env['PYTHONUTF8']='1';env.pop('STRIDER_DEMO',None)
        script='import tkinter, ssl, sqlite3, app, worker, launcher_ui; from core import connect,init; c=connect();init(c); assert c.execute("PRAGMA integrity_check").fetchone()[0]=="ok";c.close()'
        if env.get('STRIDER_BUNDLED')=='1':script+='; import boto3, botocore'
        p=subprocess.run([console_python(),'-c',script],cwd=path,env=env,capture_output=True,timeout=120,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if p.returncode: raise RuntimeError('Реліз не пройшов перевірку запуску: '+p.stderr.decode('utf-8','replace')[-900:])


@contextlib.contextmanager
def singleton(root):
    path=Path(root)/'state'/'launcher.lock';path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a+b') as f:
        if os.name=='nt':
            import msvcrt
            f.seek(0); f.write(b'0'); f.flush(); f.seek(0)
            try: msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            except OSError: raise RuntimeError('Strider Launcher вже запущений')
            try: yield
            finally: f.seek(0); msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl
            try: fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except OSError: raise RuntimeError('Strider Launcher вже запущений')
            try: yield
            finally: fcntl.flock(f,fcntl.LOCK_UN)


class Runtime:
    def __init__(self,root):
        self.root=Path(root).resolve(); self.state_path=self.root/'state'/'current.json'; self.settings=read_json(self.root/'config'/'launcher.json'); self.server=None; self.worker=None
        self.port=int(self.settings.get('port',8765))
        self._worker_release=None
        self._worker_started=None
        self._worker_next=None
        self._worker_failures=0
    @property
    def current(self): return release_id(read_json(self.state_path)['release'])
    def folder(self,release=None): return self.root/'app'/'versions'/release_id(release or self.current)
    @property
    def url(self): return f'http://127.0.0.1:{self.port}/'
    @property
    def db(self): return database_path(self.root)
    def env(self):
        env=os.environ.copy();env['STRIDER_ROOT']=str(self.root);env['STRIDER_DB']=str(self.db);env['STRIDER_REPORTS']=str(self.root/'reports');env['STRIDER_DEMO_DB']=str(database_path(self.root,True));env['PYTHONUTF8']='1';env.pop('STRIDER_DEMO',None);return env
    def spawn(self,args,release,log,extra_env=None):
        env=self.env();env.update(extra_env or {})
        with (self.root/'logs'/log).open('ab') as f:
            return subprocess.Popen([console_python(),*args],cwd=self.folder(release),env=env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    def ready(self,token):
        for _ in range(50):
            if self.server.poll() is not None: raise RuntimeError('Сервер завершив роботу; див. logs/server.log')
            try:
                with urllib.request.urlopen(self.url+'healthz',timeout=1) as res:
                    if json.load(res).get('instance')==token: return
            except (OSError,ValueError): pass
            time.sleep(.2)
        raise RuntimeError('Сервер не пройшов перевірку запуску')
    def _spawn_worker(self,release):
        return self.spawn(['worker.py','--config',str(self.root/'config'/'sources.json'),
                           '--backup-dir',str(self.root/'backups'/'daily'),'--no-backup'],release,'worker.log')
    def supervise_worker(self,at=None):
        # Called by the launcher only while it is idle, not during close,
        # update or demo. Never replace a live process (a long import is valid).
        if not self._worker_release or not self.server or self.server.poll() is not None:
            return False
        stamp=time.monotonic() if at is None else at
        if self.worker and self.worker.poll() is None:
            if self._worker_started is not None and stamp-self._worker_started>=90:
                self._worker_failures=0
            self._worker_next=None
            return False
        delays=(3,10,30,60,120)
        if self._worker_failures>=len(delays): return False
        if self._worker_next is None:
            self._worker_next=stamp+delays[self._worker_failures]
        if stamp<self._worker_next: return False
        self._worker_failures+=1
        self._worker_next=None
        try:
            self.worker=self._spawn_worker(self._worker_release)
        except OSError as exc:
            # Keep the application open even if the background process cannot start.
            try:
                with (self.root/'logs'/'worker.log').open('a',encoding='utf-8') as out:
                    out.write(f'\n[launcher] Worker restart failed ({type(exc).__name__}).\n')
            except OSError:
                pass
            return False
        self._worker_started=stamp
        return True
    def start(self,release=None,demo=False):
        if self.server and self.server.poll() is None: return
        self.stop(); release=release or self.current; token=uuid.uuid4().hex
        try:
            args=['app.py','--port',str(self.port)]+(['--demo'] if demo else [])
            team=read_json(self.root/'config'/'team.json',{})
            if team.get('enabled') and not demo:
                args+=['--team-ip',str(team['ip']),'--team-port',str(team.get('port',8766)),
                       '--team-cert',str(team['cert']),'--team-key',str(team['key'])]
            self.server=self.spawn(args,release,'server.log',{'STRIDER_INSTANCE':token})
            self.ready(token)
            if not demo:
                self.worker=self._spawn_worker(release)
                self._worker_release=release
                self._worker_started=time.monotonic()
        except Exception: self.stop(); raise
    def stop(self):
        self._worker_release=None
        self._worker_started=None
        self._worker_next=None
        self._worker_failures=0
        for p in (self.worker,self.server):
            if p and p.poll() is None:
                p.terminate()
                try:p.wait(timeout=15)
                except subprocess.TimeoutExpired:p.kill();p.wait()
        self.server=None;self.worker=None
    def apply(self,commit,demo=False):
        if commit==self.current: return
        release_id(commit); validate_release(self.folder(commit))
        old=self.current
        # Test migration against a snapshot before touching production, preserve live data separately.
        self.stop(); pre=None; live_attempted=False
        try:
            if self.db.exists():
                pre=snapshot(self.db,self.root/'backups'/'pre-update','before-'+commit[:12]);verify(pre)
                probe=self.root/'backups'/'restore-test'/('probe-'+uuid.uuid4().hex+'.sqlite3')
                shutil.copyfile(pre,probe)
                try:
                    env=self.env();env['STRIDER_DB']=str(probe)
                    p=subprocess.run([console_python(),'-c','from core import connect,init;c=connect();init(c);c.close()'],cwd=self.folder(commit),env=env,capture_output=True,timeout=120,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                    if p.returncode: raise RuntimeError('Міграція на тестовій копії не пройшла')
                    verify(probe)
                finally:
                    for suffix in ('','-wal','-shm'):Path(str(probe)+suffix).unlink(missing_ok=True)
            live_attempted=True
            self.start(commit,demo=demo)
            atomic_json(self.state_path,{'release':commit,'previous':old,'pre_update_backup':str(pre) if pre else None})
            temp=self.root/'launcher'/('bootstrap-'+uuid.uuid4().hex+'.tmp')
            try:
                shutil.copyfile(self.folder(commit)/'bootstrap.py',temp)
                os.replace(temp,self.root/'launcher'/'bootstrap.py')
                icon=self.folder(commit)/'assets'/'strider.ico'
                if icon.exists():shutil.copyfile(icon,self.root/'launcher'/'strider.ico')
            except OSError:
                pass  # the stable existing bootstrap still dispatches the new version
            finally: temp.unlink(missing_ok=True)
        except Exception:
            self.stop()
            if not live_attempted:
                self.start(old,demo=demo)
            # Never silently restore or roll back a database after a failed migration.
            # Previous code may not be compatible with a partially applied migration.
            if pre: atomic_json(self.root/'state'/'update-failed.json',{'attempted':commit,'previous':old,'backup':str(pre),'reason':'Перевірте БД перед відновленням; автоматичного перезапису немає'})
            raise

    def adopt_backup(self, restored):
        restored=Path(restored).resolve()
        if restored.parent!=self.root/'backups'/'restore-test':
            raise ValueError('Відновлення дозволено лише з окремої перевіреної копії')
        verify(restored)
        with contextlib.closing(sqlite3.connect(restored.resolve().as_uri()+'?mode=ro',uri=True)) as c:
            tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {'objects','documents','versions','notes','users','actions'}<=tables:
                raise ValueError('Копія не містить необхідних таблиць Strider')
        # Preflight schema/migration on a disposable copy before stopping the working server.
        tmp=self.root/'backups'/'restore-test'/('probe-'+uuid.uuid4().hex+'.sqlite3')
        shutil.copyfile(restored,tmp)
        try:
            env=self.env();env['STRIDER_DB']=str(tmp)
            p=subprocess.run([console_python(),'-c','from core import connect,init;c=connect();init(c);c.close()'],cwd=self.folder(),env=env,capture_output=True,timeout=120,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            if p.returncode: raise RuntimeError('Відновлена база несумісна з поточною версією')
            verify(tmp)
        finally:
            for suffix in ('','-wal','-shm'): Path(str(tmp)+suffix).unlink(missing_ok=True)
        self.stop(); before=None; staging=self.db.with_name('restore-'+uuid.uuid4().hex+'.tmp')
        try:
            if self.db.exists(): before=snapshot(self.db,self.root/'backups'/'pre-update','before-restore')
            shutil.copyfile(restored,staging);verify(staging)
            for suffix in ('-wal','-shm'): Path(str(self.db)+suffix).unlink(missing_ok=True)
            os.replace(staging,self.db)
            self.start()
        except Exception:
            self.stop()
            if before:
                # Keep both versions and require a deliberate recovery, never erase either backup.
                atomic_json(self.root/'state'/'restore-failed.json',{'previous_backup':str(before),'restored':str(restored)})
            raise
        finally: staging.unlink(missing_ok=True)
        return before
