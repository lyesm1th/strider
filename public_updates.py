"""Public GitHub Releases transport for Strider. No token is read or sent."""
import hashlib
import io
import json
import os
import re
import shutil
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

REPO='lyesm1th/strider'
META=f'https://api.github.com/repos/{REPO}/releases/latest'
APP='Strider-App.zip'
SUM='Strider-App.sha256'
MAX_BYTES=32*1024**2
ALLOWED_HOSTS={'github.com','api.github.com','release-assets.githubusercontent.com','objects.githubusercontent.com'}

def version(value):
    if not isinstance(value,str) or not re.fullmatch(r'[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}',value):
        raise ValueError('Некоректний номер версії')
    return tuple(map(int,value.split('.')))

def request(url,limit):
    def validate(s):
        p=urlsplit(s)
        if p.scheme!='https' or p.netloc not in ALLOWED_HOSTS:raise ValueError('Недозволене джерело оновлення')
    class Redirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,req,fp,code,msg,headers,newurl):
            validate(newurl)
            return super().redirect_request(req,fp,code,msg,headers,newurl)
    validate(url)
    try:
        with urllib.request.build_opener(Redirect()).open(
                urllib.request.Request(url,headers={'User-Agent':'Strider-Updater','Accept':'application/vnd.github+json' if url==META else '*/*'}),timeout=30) as r:
            data=r.read(limit+1)
            if len(data)>limit:raise ValueError('Файл оновлення перевищує ліміт')
            return data
    except urllib.error.HTTPError as e:
        if e.code in (403,429):raise RuntimeError('GitHub тимчасово обмежив перевірку. Спробуйте пізніше.') from None
        if e.code==404:raise RuntimeError('Публічна збірка Strider поки недоступна') from None
        raise RuntimeError('GitHub: HTTP '+str(e.code)) from None

class PublicReleaseSource:
    def __init__(self,root,reader=None):
        self.root=Path(root)
        self.reader=reader or request
        self.meta=None

    def fetch(self,current_version):
        self.meta=None
        rel=json.loads(self.reader(META,1024**2))
        if rel.get('draft') or rel.get('prerelease'):raise ValueError('Не опубліковано стабільної збірки')
        tag=rel.get('tag_name','')
        if not isinstance(tag,str) or not tag.startswith('v'):raise ValueError('Некоректний тег Strider')
        published=tag[1:]
        if version(published)<=version(current_version):return None
        base=f'https://github.com/{REPO}/releases/download/{tag}/'
        wanted={x['name']:x for x in rel.get('assets',[]) if x.get('name') in (APP,SUM)}
        for name in (APP,SUM):
            if name not in wanted or wanted[name].get('browser_download_url')!=base+name:
                raise ValueError('У релізі немає потрібного пакета Strider')
        raw=self.reader(base+SUM,4096).decode('ascii').strip()
        check=re.fullmatch(r'([0-9a-f]{64})[ \t]+\*?Strider-App\.zip',raw,re.I)
        size=wanted[APP].get('size')
        if not check or type(size) is not int or not 0<size<=MAX_BYTES:raise ValueError('Некоректна контрольна сума або розмір')
        sha=check[1].lower()
        digest=wanted[APP].get('digest')
        if digest is not None and digest!='sha256:'+sha:raise ValueError('GitHub і файл контрольної суми не збігаються')
        self.meta=(published,base+APP,size,sha)
        return sha

    def stage(self,sha,validator=None):
        from launcher_engine import runtime_allowed,validate_release
        if not self.meta or self.meta[3]!=sha:raise ValueError('Версію оновлення не перевірено')
        v,url,size,_=self.meta
        raw=self.reader(url,size)
        if len(raw)!=size or hashlib.sha256(raw).hexdigest()!=sha:raise ValueError('Контрольна сума пакета не збігається')
        dest=self.root/'app'/'versions'/sha
        tmp=dest.with_name(sha+'.'+uuid.uuid4().hex+'.tmp')
        tmp.mkdir(parents=True)
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                total=0;seen=set()
                for f in z.infolist():
                    name=f.filename
                    if f.is_dir() or not runtime_allowed(name) or name.casefold() in seen or ((f.external_attr>>16)&0o170000) not in (0,0o100000):
                        raise ValueError('Недозволений файл у пакеті')
                    total+=f.file_size
                    if total>100*1024**2:raise ValueError('Розпакований пакет перевищує ліміт')
                    seen.add(name.casefold());target=tmp/name;target.parent.mkdir(parents=True,exist_ok=True)
                    with z.open(f) as src,target.open('xb') as out:shutil.copyfileobj(src,out)
            if json.loads((tmp/'version.json').read_text(encoding='utf-8'))['version']!=v:
                raise ValueError('Версія файлів не збігається з GitHub Releases')
            (validator or validate_release)(tmp)
            if dest.exists():
                def files(root):
                    return {x.relative_to(root).as_posix():x for x in root.rglob('*') if x.is_file() and '__pycache__' not in x.parts}
                old=files(dest);new=files(tmp)
                if dest.is_symlink() or old.keys()!=new.keys() or any(old[k].is_symlink() or old[k].read_bytes()!=x.read_bytes() for k,x in new.items()):
                    raise ValueError('Підготовлена копія оновлення відрізняється від перевіреного архіву')
            else:os.replace(tmp,dest)
            return dest
        finally:
            shutil.rmtree(tmp,ignore_errors=True)
