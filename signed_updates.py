"""Authenticated release packages kept separate from backup objects."""
import base64
import hashlib
import io
import json
import os
import re
import shutil
import uuid
import zipfile
from contextlib import closing
from pathlib import Path

PREFIX='strider/software-updates/v1/'
MANIFEST=PREFIX+'stable.json'
KEY_PATH='assets/update-key.txt'
MAX_PACKAGE=100*1024**2

def canonical(m):
    return json.dumps(m,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode('ascii')

def public_bytes(s):
    try:
        b=bytes.fromhex(s.strip())
        if len(b)!=32:raise ValueError
        return b
    except (ValueError,AttributeError):
        raise ValueError('Некоректний публічний ключ оновлень') from None

def release_meta(signed,key):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.exceptions import InvalidSignature
    try:
        m=signed['release'];sig=base64.b64decode(signed['signature'],validate=True)
        Ed25519PublicKey.from_public_bytes(key).verify(sig,canonical(m))
        if set(m)!={'product','version','sha256','size'} or m['product']!='Strider':raise ValueError
        if not re.fullmatch(r'[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}',m['version']):raise ValueError
        if not re.fullmatch(r'[0-9a-f]{64}',m['sha256']):raise ValueError
        if type(m['size']) is not int or not 0<m['size']<=MAX_PACKAGE:raise ValueError
        return m
    except (InvalidSignature,ValueError,TypeError,KeyError):
        raise ValueError('Маніфест оновлення не пройшов перевірку підпису або формату') from None

def version(v):
    return tuple(int(n) for n in v.split('.'))

class R2ReleaseSource:
    def __init__(self,root,active,reader=None):
        self.root=Path(root);self.active=Path(active)
        self.key=public_bytes((self.active/KEY_PATH).read_text(encoding='ascii'))
        self.reader=reader or self.read_r2
        self.meta=None

    def read_r2(self,key,limit):
        from cloud_backup import client,read_json
        cfg=read_json(self.root/'config'/'cloud.json',{})
        if not cfg or 'endpoint_url' not in cfg:raise RuntimeError('Приватний канал оновлень не підключено')
        try:
            s3=client(cfg,self.root)
            with closing(s3.get_object(Bucket=cfg['bucket'],Key=key)['Body']) as body:
                blob=body.read(limit+1)
        except Exception as exc:
            response=getattr(exc,'response',{})
            code=response.get('Error',{}).get('Code')
            if code in ('NoSuchKey','404','NotFound'):
                raise RuntimeError('У приватному каналі ще немає опублікованої збірки') from None
            raise RuntimeError('Приватний канал оновлень недоступний') from None
        if len(blob)>limit:raise ValueError('Оновлення перевищує ліміт розміру')
        return blob

    def fetch(self):
        self.meta=release_meta(json.loads(self.reader(MANIFEST,16384)),self.key)
        local=json.loads((self.active/'version.json').read_text(encoding='utf-8'))['version']
        if version(self.meta['version'])<=version(local):
            return None
        return self.meta['sha256']

    def stage(self,commit,validator=None):
        from launcher_engine import runtime_allowed,validate_release
        m=self.meta
        if not m or commit!=m['sha256']:raise ValueError('Оновлення не було перевірено')
        dest=self.root/'app'/'versions'/commit
        raw=self.reader(PREFIX+'packages/'+commit+'.zip',m['size'])
        if len(raw)!=m['size'] or hashlib.sha256(raw).hexdigest()!=commit:raise ValueError('Пакет оновлення пошкоджено')
        tmp=dest.with_name(commit+'.'+uuid.uuid4().hex+'.tmp')
        tmp.mkdir(parents=True)
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                total=0;seen=set()
                for entry in z.infolist():
                    name=entry.filename
                    if entry.is_dir() or not runtime_allowed(name) or name.casefold() in seen or ((entry.external_attr>>16)&0o170000) not in (0,0o100000):
                        raise ValueError('Недозволений файл в оновленні')
                    total+=entry.file_size
                    if total>MAX_PACKAGE:raise ValueError('Пакет завеликий')
                    seen.add(name.casefold())
                    target=tmp/name;target.parent.mkdir(parents=True,exist_ok=True)
                    with z.open(entry) as f,target.open('xb') as out:shutil.copyfileobj(f,out)
            if public_bytes((tmp/KEY_PATH).read_text(encoding='ascii'))!=self.key:raise ValueError('Неочікувана зміна ключа підпису')
            if json.loads((tmp/'version.json').read_text(encoding='utf-8'))['version']!=m['version']:
                raise ValueError('Версія пакета не збігається з маніфестом')
            (validator or validate_release)(tmp)
            if dest.exists():
                # Never reuse an earlier staged folder without comparing its files.
                existing={x.relative_to(dest).as_posix():x for x in dest.rglob('*') if x.is_file() and '__pycache__' not in x.parts}
                fresh={x.relative_to(tmp).as_posix():x for x in tmp.rglob('*') if x.is_file() and '__pycache__' not in x.parts}
                if existing.keys()!=fresh.keys() or any(existing[k].is_symlink() or existing[k].read_bytes()!=v.read_bytes() for k,v in fresh.items()):
                    raise ValueError('Збережена копія оновлення не збігається з підписаним пакетом')
            else:
                os.replace(tmp,dest)
            return dest
        finally:
            shutil.rmtree(tmp,ignore_errors=True)
