"""Consistent, immutable SQLite snapshots and private R2 backup.
Only the local credential store or an explicitly selected AWS profile is used.
"""
import datetime as dt
import gzip
import hashlib
import json
import os
import re
import shutil
import sqlite3
import time
import uuid
from contextlib import closing
from pathlib import Path


def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with tmp.open('w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def read_json(path, default=None):
    path = Path(path)
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default


def verify(path):
    uri = Path(path).resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True, timeout=30)) as c:
        c.execute('PRAGMA trusted_schema=OFF')
        if c.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise ValueError('Перевірка цілісності SQLite не пройшла')


def logical_digest(path):
    """Streaming logical digest, excluding ephemeral tokens already removed from snapshot."""
    h = hashlib.sha256()
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)) as c:
        h.update(str(c.execute('PRAGMA user_version').fetchone()[0]).encode())
        for line in c.iterdump():
            h.update(line.encode('utf-8'))
            h.update(b'\n')
    return h.hexdigest()


def snapshot(db, directory, label='scheduled'):
    db, directory = Path(db), Path(directory)
    if not db.is_file():
        raise FileNotFoundError('Базу ще не створено')
    directory.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    result = directory / f'{db.stem}-{stamp}-{label}.sqlite3'
    tmp = result.with_suffix('.tmp')
    try:
        with closing(sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True, timeout=30)) as src, closing(sqlite3.connect(tmp, timeout=30)) as dst:
            deadline=time.monotonic()+300
            def progress(status, remaining, total):
                if time.monotonic()>deadline: raise TimeoutError('Резервування перевищило ліміт часу')
            src.backup(dst, pages=256, sleep=.05, progress=progress)
            dst.execute('PRAGMA journal_mode=DELETE')
            for table in ('sessions', 'import_previews'):
                if dst.execute('SELECT 1 FROM sqlite_master WHERE type=? AND name=?', ('table', table)).fetchone():
                    dst.execute('DELETE FROM ' + table)
            dst.commit()
            dst.execute('VACUUM')  # remove ephemeral tokens even from free pages
        verify(tmp)
        os.replace(tmp, result)
        atomic_json(result.with_suffix('.json'), {'file': result.name, 'sha256': sha256(result), 'logical_sha256': logical_digest(result), 'bytes': result.stat().st_size, 'created_utc': stamp})
        return result
    finally:
        tmp.unlink(missing_ok=True)


def validated_endpoint(cfg):
    endpoint = str(cfg['endpoint_url']).rstrip('/')
    if not re.fullmatch(r'https://[a-f0-9]{32}(?:\.(?:eu|fedramp))?\.r2\.cloudflarestorage\.com', endpoint):
        raise ValueError('Некоректний HTTPS endpoint Cloudflare R2')
    if cfg.get('bucket') != 'strider-backups':
        raise ValueError('Дозволено лише сховище strider-backups')
    return endpoint


def client(cfg, root=None, key_pair=None):
    import boto3
    from botocore.config import Config
    from credentials import load
    endpoint = validated_endpoint(cfg)
    pair = key_pair or (load(root) if root is not None else None)
    if pair:
        session = boto3.Session(aws_access_key_id=pair[0], aws_secret_access_key=pair[1])
    elif cfg.get('profile'):
        session = boto3.Session(profile_name=cfg['profile'])
    else:
        raise RuntimeError('Ключі R2 ще не налаштовані')
    return session.client('s3', endpoint_url=endpoint, region_name=cfg.get('region', 'auto'), config=Config(connect_timeout=10, read_timeout=60, retries={'max_attempts': 2, 'mode': 'standard'}, signature_version='s3v4'))


def prefix_for(cfg):
    prefix = str(cfg.get('prefix', '')).strip('/')
    if not re.fullmatch(r'strider/production/[a-zA-Z0-9_-]{1,64}', prefix):
        raise ValueError('Некоректний префікс робочої бази')
    return prefix


def error_label(exc):
    code = getattr(exc, 'response', {}).get('Error', {}).get('Code')
    if code:
        return type(exc).__name__ + ' (' + re.sub(r'[^a-zA-Z0-9_-]', '', str(code))[:60] + ')'
    if isinstance(exc, (ValueError, FileNotFoundError, RuntimeError, ImportError)):
        # Do not display arbitrary exception text from provider libraries (may contain credentials).
        if type(exc).__module__ == 'builtins':
            return type(exc).__name__
    return type(exc).__name__


def test_connection(cfg, root=None, key_pair=None, s3=None):
    s3 = s3 or client(cfg, root, key_pair)
    key = prefix_for(cfg) + '/checks/' + uuid.uuid4().hex
    bucket = cfg['bucket']
    body = os.urandom(32)
    s3.put_object(Bucket=bucket, Key=key, Body=body)
    try:
        with closing(s3.get_object(Bucket=bucket, Key=key)['Body']) as response:
            if response.read() != body:
                raise ValueError('Тест читання R2 не пройшов')
    finally:
        s3.delete_object(Bucket=bucket, Key=key)
    return True


def upload(path, cfg, s3=None, root=None):
    """Upload one gzip-compressed snapshot, verify metadata and publish latest only on success."""
    path = Path(path)
    manifest = read_json(path.with_suffix('.json'), {})
    checksum = sha256(path)
    logical = manifest.get('logical_sha256') or logical_digest(path)
    if manifest.get('sha256', checksum) != checksum:
        raise ValueError('Локальна копія пошкоджена')
    bucket, prefix = cfg['bucket'], prefix_for(cfg)
    key = f'{prefix}/snapshots/{path.stem}-{checksum}.sqlite3.gz'
    s3 = s3 or client(cfg, root)
    compressed = path.with_name(path.name + '.' + uuid.uuid4().hex + '.gz.tmp')
    try:
        with path.open('rb') as src, compressed.open('wb') as out, gzip.GzipFile(fileobj=out, mode='wb', filename='', mtime=0, compresslevel=6) as gz:
            shutil.copyfileobj(src, gz, length=1024 * 1024)
        size = compressed.stat().st_size
        packed_hash = sha256(compressed)
        metadata = {'sha256': checksum, 'packed-sha256': packed_hash, 'logical-sha256': logical, 'raw-bytes': str(path.stat().st_size)}
        try:
            meta = s3.head_object(Bucket=bucket, Key=key)
        except Exception as exc:
            if str(getattr(exc, 'response', {}).get('Error', {}).get('Code')) not in ('404', 'NoSuchKey', 'NotFound'):
                raise
            s3.upload_file(str(compressed), bucket, key, ExtraArgs={'Metadata': metadata, 'ContentType': 'application/gzip'})
            meta = s3.head_object(Bucket=bucket, Key=key)
        if meta.get('ContentLength') != size or any(meta.get('Metadata', {}).get(k) != v for k, v in metadata.items()):
            raise ValueError('Хмарна копія: метадані не збігаються')
        receipt = {'key': key, 'sha256': checksum, 'logical_sha256': logical, 'bytes': size, 'raw_bytes': path.stat().st_size, 'verified_utc': utc()}
        s3.put_object(Bucket=bucket, Key=prefix + '/latest.json', Body=json.dumps(receipt).encode('utf-8'), ContentType='application/json')
        return receipt
    finally:
        compressed.unlink(missing_ok=True)


def list_backups(cfg, root=None, s3=None, limit=2000):
    """List all machine prefixes, enabling recovery on a replacement PC."""
    s3 = s3 or client(cfg, root)
    result = []
    paginator = s3.get_paginator('list_objects_v2')
    for page in paginator.paginate(Bucket=cfg['bucket'], Prefix='strider/production/'):
        for item in page.get('Contents', []):
            key = item['Key']
            if '/snapshots/' in key and key.endswith('.sqlite3.gz'):
                result.append({'key': key, 'bytes': item['Size'], 'date': str(item['LastModified'])})
        if len(result) > limit:
            result = sorted(result, key=lambda x: x['date'], reverse=True)[:limit]
    return sorted(result, key=lambda x: x['date'], reverse=True)[:limit]


def download(cfg, key, dest, s3=None, root=None):
    """Download into an independent new file, validate packed and unpacked data."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        raise FileExistsError('Файл відновлення вже існує')
    if not re.fullmatch(r'strider/production/[a-zA-Z0-9_-]{1,64}/snapshots/[^/]+\.sqlite3\.gz', key):
        raise ValueError('Ключ поза префіксом резервних копій Strider')
    s3 = s3 or client(cfg, root)
    bucket = cfg['bucket']
    meta = s3.head_object(Bucket=bucket, Key=key)
    m = meta.get('Metadata', {})
    raw_size = int(m['raw-bytes'])
    if not 0 < raw_size <= 100 * 1024**3 or meta.get('ContentLength', 0) <= 0:
        raise ValueError('Некоректний розмір відновлення')
    token = uuid.uuid4().hex
    packed = dest.with_name(dest.name + '.' + token + '.gz.tmp')
    tmp = dest.with_name(dest.name + '.' + token + '.tmp')
    try:
        s3.download_file(bucket, key, str(packed))
        if packed.stat().st_size != meta['ContentLength'] or sha256(packed) != m['packed-sha256']:
            raise ValueError('Пошкоджена стиснена копія')
        total = 0
        with gzip.open(packed, 'rb') as src, tmp.open('wb') as out:
            while chunk := src.read(1024 * 1024):
                total += len(chunk)
                if total > raw_size:
                    raise ValueError('Розпакований вміст перевищує заявлений розмір')
                out.write(chunk)
        if total != raw_size or sha256(tmp) != m['sha256']:
            raise ValueError('Хеш відновленої копії не збігається')
        verify(tmp)
        # No overwriting of an existing or live database.
        os.link(tmp, dest)
        return dest
    finally:
        tmp.unlink(missing_ok=True)
        packed.unlink(missing_ok=True)


def mirror(path, cfg):
    folder = Path(cfg['folder']).expanduser()
    if not folder.is_dir():
        raise FileNotFoundError('Папка синхронізації не існує')
    dest = folder / Path(path).name
    if dest.exists():
        if sha256(dest) != sha256(path):
            raise ValueError('Конфлікт копії у папці синхронізації')
    else:
        tmp = folder / (dest.name + '.' + uuid.uuid4().hex + '.tmp')
        try:
            shutil.copyfile(path, tmp)
            if sha256(tmp) != sha256(path):
                raise ValueError('Помилка копіювання')
            os.replace(tmp, dest)
        finally:
            tmp.unlink(missing_ok=True)
    return {'path': str(dest), 'sha256': sha256(dest), 'status': 'copied_to_sync_folder_not_cloud_verified'}


def database_path(root, demo=False):
    """Prefer the structured layout, but keep older installations readable."""
    root=Path(root)
    name='demo.sqlite3' if demo else 'real.sqlite3'
    canonical=root/'data'/'database'/name
    legacy=root/'data'/name
    return legacy if legacy.is_file() and not canonical.exists() else canonical


def migrate_database_layout(root):
    """Call only while the launcher and workers are stopped and locked.

    Checkpoint WAL, retain a checked backup, then move the complete database
    atomically on the same volume. Never overwrite an existing destination.
    """
    root=Path(root)
    for name in ('real.sqlite3','demo.sqlite3'):
        old=root/'data'/name
        new=root/'data'/'database'/name
        new.parent.mkdir(parents=True,exist_ok=True)
        if not old.exists(): continue
        if new.exists(): raise RuntimeError('Знайдено дві бази '+name+'; потрібна ручна перевірка, жодну не перезаписано')
        with closing(sqlite3.connect(old,timeout=5)) as c:
            busy,_,_=c.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()
            if busy: raise RuntimeError('Закрийте Strider перед перенесенням бази')
            if c.execute('PRAGMA journal_mode=DELETE').fetchone()[0].lower()!='delete':
                raise RuntimeError('Не вдалося закрити WAL; перенесення зупинено')
        verify(old)
        snapshot(old,root/'backups'/'legacy-layout','before-layout')
        if new.exists(): raise RuntimeError('Цільова база вже існує')
        os.replace(old,new)
        verify(new)


def run_once(root, force=False, s3=None):
    root = Path(root)
    cfg = read_json(root / 'config' / 'cloud.json', {'provider': 'none'})
    backups = root / 'backups' / 'scheduled'
    status_path = root / 'state' / 'backup.json'
    state = dict(read_json(status_path, {}))
    mode = cfg.get('provider', 'none')
    now = time.time()
    # A nationwide import is reconstructible and can add gigabytes. Never
    # start copying every intermediate batch implicitly, locally or to R2.
    db=database_path(root)
    footprint=0
    for part in (db,Path(str(db)+'-wal')):
        try:footprint+=part.stat().st_size
        except FileNotFoundError:pass
    if not force and footprint > 512*1024**2:
        state['cloud_status']='large_db_paused'
        state['error']=None
        atomic_json(status_path,state)
        return state
    if not force and state.get('retry_after', 0) > now:
        return state
    try:
        latest = Path(state['local_path']) if state.get('local_path') else None
        interval = max(1, float(cfg.get('interval_hours', 6))) * 3600
        if force or not latest or not latest.is_file() or now - state.get('last_snapshot_check', 0) >= interval:
            new = snapshot(database_path(root), backups)
            new_meta = read_json(new.with_suffix('.json'), {})
            old_meta = read_json(latest.with_suffix('.json'), {}) if latest and latest.is_file() else {}
            if new_meta['logical_sha256'] == old_meta.get('logical_sha256'):
                new.unlink()
                new.with_suffix('.json').unlink(missing_ok=True)
            else:
                latest = new
                state.update(local_path=str(latest), local_sha256=new_meta['sha256'], local_utc=utc())
            state['last_snapshot_check'] = now
            atomic_json(status_path, state)
        if mode == 's3':
            uploaded = state.setdefault('uploaded', {})
            # Keep receipts associated with this specific configured destination.
            destination = cfg['endpoint_url'] + '/' + cfg['bucket'] + '/' + cfg['prefix']
            if state.get('destination') != destination:
                uploaded = state['uploaded'] = {}
                state['destination'] = destination
                state.pop('cloud_receipt', None)
            for path in sorted(backups.glob('*.sqlite3')):
                meta = read_json(path.with_suffix('.json'), {})
                if not meta:
                    continue
                if uploaded.get(path.name) != meta['sha256']:
                    receipt = upload(path, cfg, s3=s3, root=root)
                    uploaded[path.name] = meta['sha256']
                    state['cloud_receipt'] = receipt
                    atomic_json(status_path, state)
            state['cloud_status'] = 'verified' if latest and uploaded.get(latest.name) == state.get('local_sha256') else 'pending'
        elif mode == 'folder':
            state['cloud_receipt'] = mirror(latest, cfg)
            state['cloud_status'] = 'sync_folder_unverified'
        elif mode == 'none':
            state['cloud_status'] = 'not_configured'
        else:
            raise ValueError('Невідомий тип резервування')
        state['error'] = None
        state.pop('retry_after', None)
        retention = max(30, int(cfg.get('local_retention_days', 30)))
        for path in backups.glob('*.sqlite3'):
            if path == latest or now - path.stat().st_mtime <= retention * 86400:
                continue
            if mode == 's3' and state.get('uploaded', {}).get(path.name) != read_json(path.with_suffix('.json'), {}).get('sha256'):
                continue  # never erase a pending cloud snapshot
            path.unlink()
            path.with_suffix('.json').unlink(missing_ok=True)
            state.get('uploaded', {}).pop(path.name, None)
    except Exception as exc:
        state['error'] = error_label(exc)
        state['retry_after'] = now + max(5, float(cfg.get('retry_minutes', 5))) * 60
        if mode != 'none':
            state['cloud_status'] = 'error'
    atomic_json(status_path, state)
    return state


if __name__ == '__main__':
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument('root', type=Path)
    p.add_argument('--force', action='store_true')
    p.add_argument('--restore-key')
    p.add_argument('--output', type=Path)
    a = p.parse_args()
    if a.restore_key:
        if not a.output:
            p.error('--output потрібен')
        print(download(read_json(a.root / 'config' / 'cloud.json'), a.restore_key, a.output, root=a.root))
    else:
        print(json.dumps(run_once(a.root, a.force), ensure_ascii=False, indent=2))


def export_portable(root, destination, *, sync_folder=False):
    """A versioned offline ZIP; no credentials, live WAL, caches or settings."""
    import tempfile
    import zipfile
    root = Path(root).resolve()
    db = database_path(root)
    if not db.is_file():
        raise FileNotFoundError('Робочу базу ще не створено')
    stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    unique = uuid.uuid4().hex[:12]
    dest = Path(destination).resolve()
    if sync_folder:
        if not dest.is_dir() or dest == root or root in dest.parents or dest in root.parents:
            raise ValueError('Виберіть окрему наявну папку синхронізації поза каталогом Strider')
        dest = dest / f'Strider-{stamp}-{unique}.zip'
    if dest.suffix.lower() != '.zip' or not dest.parent.is_dir() or dest.exists():
        raise ValueError('Виберіть новий ZIP-файл у наявній папці')
    stage = root/'backups'
    stage.mkdir(parents=True,exist_ok=True)
    db_size=db.stat().st_size
    wal=Path(str(db)+'-wal')
    try:db_size+=wal.stat().st_size
    except FileNotFoundError:pass
    media=root/'data'/'media.sqlite3'
    if media.is_file():
        db_size+=media.stat().st_size
        media_wal=Path(str(media)+'-wal')
        if media_wal.is_file():db_size+=media_wal.stat().st_size
    # Conservative preflight; avoid creating a half-written transfer during low disk.
    if shutil.disk_usage(stage).free < 2*db_size:
        raise OSError('Замало місця для перевіреної SQLite-копії')
    with tempfile.TemporaryDirectory(prefix='portable-',dir=stage) as td:
        snapshot_path=Path(td)/'real.sqlite3'
        deadline=time.monotonic()+600
        def progress(status,remaining,total):
            if time.monotonic()>deadline:
                raise TimeoutError('Знімок SQLite не завершився за 10 хвилин')
        with closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True,timeout=30)) as src, \
             closing(sqlite3.connect(snapshot_path,timeout=30)) as copy:
            src.backup(copy,pages=256,sleep=.05,progress=progress)
            copy.execute('PRAGMA journal_mode=DELETE')
            copy.execute('PRAGMA secure_delete=ON')
            tables={r[0] for r in copy.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for table in ('sessions','import_previews','crm_previews'):
                if table in tables:copy.execute('DELETE FROM '+table)
            if 'crm_handoffs' in tables:copy.execute("DELETE FROM crm_handoffs WHERE slot='test'")
            if 'users' in tables:copy.execute("UPDATE users SET password=''")
            reports=[r[0] for r in copy.execute('SELECT filename FROM national_reports ORDER BY run_id')] if 'national_reports' in tables else []
            copy.commit()
            copy.execute('VACUUM')
        verify(snapshot_path)
        members=[('data/database/real.sqlite3',snapshot_path)]
        if media.is_file():
            media_copy=Path(td)/'media.sqlite3'
            with closing(sqlite3.connect(media.resolve().as_uri()+'?mode=ro',uri=True,timeout=30)) as src, \
                 closing(sqlite3.connect(media_copy,timeout=30)) as out:
                src.backup(out,pages=128,sleep=.05,progress=progress)
                out.execute('PRAGMA journal_mode=DELETE')
            verify(media_copy)
            members.append(('data/media.sqlite3',media_copy))
        for name in reports:
            if not re.fullmatch(r'strider-ukraine-\d{4}-\d{2}-\d+\.jsonl\.gz',name):
                raise ValueError('Невірне ім’я файлу звіту')
            path=root/'reports'/name
            if not path.is_file() or path.is_symlink():
                raise FileNotFoundError('У базі є звіт, але його файл відсутній: '+name)
            members.append(('reports/'+name,path))
        # Include a ZIP overhead margin; compression only decreases these usual payloads.
        if shutil.disk_usage(dest.parent).free < sum(p.stat().st_size for _,p in members)+16*1024**2:
            raise OSError('Замало місця у папці призначення')
        tmp=dest.parent/('.strider-export-'+unique+'.tmp')
        manifest={'schema':'strider/portable-v1','created_utc':utc(),'accounts':'passwords_removed','files':[]}
        try:
            with zipfile.ZipFile(tmp,'x',allowZip64=True) as z:
                for name,path in members:
                    info=zipfile.ZipInfo(name)
                    info.compress_type=zipfile.ZIP_STORED if name.endswith('.gz') or name=='data/media.sqlite3' else zipfile.ZIP_DEFLATED
                    h=hashlib.sha256()
                    size=0
                    with path.open('rb') as f,z.open(info,'w',force_zip64=True) as out:
                        for chunk in iter(lambda:f.read(1024*1024),b''):
                            h.update(chunk)
                            size+=len(chunk)
                            out.write(chunk)
                    manifest['files'].append({'path':name,'bytes':size,'sha256':h.hexdigest()})
                z.writestr('manifest.json',json.dumps(manifest,ensure_ascii=False,indent=2))
                z.writestr('RESTORE.txt',
                    'Зупиніть Strider. Розпакуйте data і reports в окремий профіль Strider. '
                    'Перед заміною наявної бази збережіть її та не залишайте старі WAL/SHM. '
                    'Створіть нового адміністратора з новим іменем у лаунчері. '
                    'Старі паролі та сесії не переносяться. ZIP містить робочі дані; зберігайте приватно.')
            with tmp.open('rb+') as f:os.fsync(f.fileno())
            if dest.exists():
                raise FileExistsError('Файл призначення вже існує')
            if os.name=='nt':
                os.rename(tmp,dest) # Windows rename fails if destination already exists
            else:
                os.link(tmp,dest) # atomic no-clobber on local/POSIX filesystems
            return {'path':str(dest),'reports':len(reports),'bytes':dest.stat().st_size,'sync_folder':sync_folder}
        finally:
            tmp.unlink(missing_ok=True)


def restore_portable_profile(archive, destination):
    """Verify a password-free portable bundle and restore only into a new profile."""
    import tempfile
    import zipfile
    target=Path(destination).resolve()
    if target.exists() or not target.parent.is_dir():
        raise ValueError('Ціль має бути новим профілем у наявній папці')
    main='data/database/real.sqlite3'
    media='data/media.sqlite3'
    def allowed(n):
        return n in (main,media) or re.fullmatch(r'reports/strider-ukraine-\d{4}-\d{2}-\d+\.jsonl\.gz',n)
    with zipfile.ZipFile(archive) as z:
        files=z.infolist(); by={f.filename:f for f in files}
        if len(by)!=len(files) or len(by)>5000 or not {'manifest.json',main}<=set(by):
            raise ValueError('ZIP не є однозначною переносною копією Strider')
        if by['manifest.json'].file_size>1024*1024 or any(n not in ('manifest.json','RESTORE.txt') and not allowed(n) for n in by):
            raise ValueError('ZIP містить непередбачені файли')
        manifest=json.loads(z.read('manifest.json'))
        if not isinstance(manifest,dict) or manifest.get('schema')!='strider/portable-v1' or manifest.get('accounts')!='passwords_removed' or not isinstance(manifest.get('files'),list):
            raise ValueError('Непідтримувана версія резервної копії')
        members={}
        for row in manifest['files']:
            if not isinstance(row,dict) or not isinstance(row.get('path'),str) or not allowed(row['path']) or row['path'] in members:
                raise ValueError('Невірний маніфест копії')
            members[row['path']]=row
        if set(members)!=set(by)-{'manifest.json','RESTORE.txt'} or any(by[n].file_size!=row.get('bytes') or not isinstance(row.get('sha256'),str) or not re.fullmatch(r'[0-9a-f]{64}',row['sha256']) for n,row in members.items()):
            raise ValueError('Маніфест не відповідає ZIP')
        size=sum(by[n].file_size for n in members)
        if size>32*1024**3 or shutil.disk_usage(target.parent).free<size+64*1024**2:
            raise OSError('Копія завелика або замало місця для перевіреного відновлення')
        stage=Path(tempfile.mkdtemp(prefix='.strider-restore-',dir=target.parent))
        try:
            for name,row in members.items():
                dest=stage/name;dest.parent.mkdir(parents=True,exist_ok=True)
                h=hashlib.sha256();count=0
                with z.open(by[name]) as source,dest.open('xb') as out:
                    for chunk in iter(lambda:source.read(1024**2),b''):
                        count+=len(chunk)
                        if count>row['bytes']:raise ValueError('Розмір файлу не відповідає маніфесту')
                        h.update(chunk);out.write(chunk)
                if count!=row['bytes'] or h.hexdigest()!=row['sha256']:
                    raise ValueError(f"Файл пошкоджений: {name}")
            verify(stage/main)
            with closing(sqlite3.connect((stage/main).as_uri()+'?mode=ro',uri=True)) as c:
                c.execute('PRAGMA trusted_schema=OFF')
                names={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if not {'users','objects','notes','documents','sessions'}<=names or c.execute("SELECT 1 FROM users WHERE coalesce(password,'')!='' LIMIT 1").fetchone() or c.execute('SELECT 1 FROM sessions LIMIT 1').fetchone():
                    raise ValueError('Копія не пройшла перевірку бази та вилучення паролів')
                if 'national_reports' in names:
                    if {'reports/'+r[0] for r in c.execute('SELECT filename FROM national_reports')}!={n for n in members if n.startswith('reports/')}:
                        raise ValueError('Перелік звітів не відповідає базі')
            # The independent profile is not a continuation of the original browser workspace.
            with closing(sqlite3.connect(stage/main)) as c:
                c.execute('PRAGMA trusted_schema=OFF')
                if 'team_identity' in names:
                    c.execute('UPDATE team_identity SET uuid=? WHERE id=1',(uuid.uuid4().hex,))
                c.commit()
            if media in members:verify(stage/media)
            if target.exists():raise FileExistsError('Профіль уже існує')
            os.rename(stage,target)
        finally:
            shutil.rmtree(stage,ignore_errors=True)
    return {'path':str(target),'bytes':size,'media':media in members}
