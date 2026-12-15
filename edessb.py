"""Adapter for the official public EDESSB JSON dump, not the paid API."""
import datetime as dt
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

REGIONS = tuple(s.strip() for s in """Вінницька|Волинська|Дніпропетровська|Донецька|Житомирська|Закарпатська|Запорізька|Івано-Франківська|Київська|Кіровоградська|Луганська|Львівська|Миколаївська|Одеська|Полтавська|Рівненська|Сумська|Тернопільська|Харківська|Херсонська|Хмельницька|Черкаська|Чернівецька|Чернігівська|м. Київ|АР Крим|м. Севастополь""".split('|'))
CATALOG = 'https://data.gov.ua/dataset/5255ea7e-6f94-41e4-86eb-ad578aea853c/resource/f33311fa-dc3f-4398-a3f1-88e7d20c8e2b'
HISTORY = ((20,'2023-01-01','2023-12-31'),(38,'2024-01-01','2025-01-01'),(53,'2025-01-01','2025-12-31'))
MAP = 'https://e-construction.gov.ua/map/main'
MAX_ZIP = 250 * 1024**2
MAX_JSON = 2 * 1024**3
PERMIT = re.compile(r'[А-ЯІЇЄҐ]{2}[0-9]{12}')
SPACE = ' \r\n\t'

def text(v):
    return re.sub(r'\s+', ' ', str(v)).strip() if isinstance(v, (str,int)) else ''

def normalize_region(v):
    s=text(v)
    k=s.lower().replace(' ', '')
    if k in ('м.київ','м.київ,','київ','містокиїв'): return 'м. Київ'
    if k in ('м.севастополь','севастополь','містосевастополь'): return 'м. Севастополь'
    if k in ('аркрим','автономнареспублікакрим','крим'): return 'АР Крим'
    s=re.sub(r'\s+(обл\.?|область)$','',s,flags=re.I)
    return next((r for r in REGIONS if r.casefold()==s.casefold()),s)

def zip_rows(path):
    """Yield complete array items without allocating the expanded ZIP in memory."""
    with zipfile.ZipFile(path) as z:
        entries=[m for m in z.infolist() if not m.is_dir()]
        if len(entries)!=1 or not re.fullmatch(r'public_data_[0-9_-]+\.json',entries[0].filename):
            raise ValueError('Невідомий формат архіву ЄДЕССБ')
        if not 0 < entries[0].file_size <= MAX_JSON:
            raise ValueError('Розмір розпакованих даних перевищує ліміт')
        with io.TextIOWrapper(z.open(entries[0]),encoding='utf-8-sig') as f:
            decoder=json.JSONDecoder()
            buf=''; pos=0; eof=False
            def refill():
                nonlocal buf,pos,eof
                chunk=f.read(128*1024)
                eof=not chunk;buf=buf[pos:]+chunk;pos=0
            def peek():
                nonlocal pos
                while True:
                    while pos<len(buf) and buf[pos] in SPACE: pos+=1
                    if pos<len(buf): return buf[pos]
                    if eof: return ''
                    refill()
            if peek()!='[': raise ValueError('Очікується масив документів ЄДЕССБ')
            pos+=1
            if peek()!=']':
                while True:
                    if peek()!='{': raise ValueError('Очікується запис документа ЄДЕССБ')
                    while True:
                        try:
                            row,end=decoder.raw_decode(buf,pos)
                            break
                        except json.JSONDecodeError:
                            if eof or len(buf)-pos>8*1024**2: raise ValueError('Пошкоджений або завеликий запис ЄДЕССБ')
                            refill()
                    pos=end
                    yield row
                    if peek()==']': break
                    if peek()!=',':raise ValueError('Пошкоджений масив ЄДЕССБ')
                    pos+=1
            pos+=1
            if peek():raise ValueError('Зайві дані після масиву ЄДЕССБ')

def recs(v):
    if isinstance(v,dict): return (v,)
    if isinstance(v,list): return (p for p in v if isinstance(p,dict))
    return ()

def date(v):
    try:return dt.date.fromisoformat(text(v)[:10]).isoformat()
    except ValueError:return ''

def code(v):
    s=text(v)
    return s if re.fullmatch(r'[0-9]{8}',s) else ''

def category(title, dk):
    title=title.lower()
    if dk.startswith('1252') or re.search(r'склад(ськ|\b|у\b|ів\b)|логістич|ангар',title):return 'Склад/логістика'
    if dk.startswith('1251') or re.search(r'виробнич|виробництв|промислов|завод|фабрик',title):return 'Промисловість'
    if dk.startswith('11'):return 'Житло'
    if dk.startswith(('121','122','123')):return 'Комерція'
    if dk.startswith('2'):return 'Інфраструктура'
    return ''

def convert(row, regions=(), since='', known=None):
    number=text(row.get('application_id')).upper()
    if not PERMIT.fullmatch(number):return None
    changed=date(row.get('reg_time_last')) or date(row.get('reg_time_first')) or date(row.get('reg_date'))
    if since and (not changed or changed<since):return None
    o=next(iter(recs(row.get('uservices_object'))),{})
    locs=list(recs(row.get('uservices_object_loc')))
    loc=next((l for l in locs if normalize_region(l.get('obj_addr_region')) in regions),{}) if regions else next(iter(locs),{})
    if regions and not loc:return None
    title=text(o.get('object_name'))
    if not title:return None
    region=normalize_region(loc.get('obj_addr_region'))
    locality=text(loc.get('obj_addr_city'))
    address_parts=[region,locality,text(loc.get('obj_street_name')),text(loc.get('obj_house_number')) or text(loc.get('build_num')),text(loc.get('obj_build_number'))]
    address=', '.join(dict.fromkeys(v for v in address_parts if v))
    # Explicit parent only; service_id is reused across unrelated permits.
    key='permit:'+number
    parent=text(row.get('application_id_parent_old')).upper()
    if known:
        key=known(number) or (known(parent) if PERMIT.fullmatch(parent) else None) or key
    participants=[]
    def org(rec,n,k,role):
        name=text(rec.get(n)); edrpou=code(rec.get(k))
        if name and edrpou:
            participants.append({'name':name,'code':edrpou,'role':role,'entity_type':'company'})
    for p in recs(row.get('uservices_applicant')):
        org(p,'ap_organiz_name','ap_edrpou','Замовник')
    for p in recs(row.get('uservices_contractor_doc')):
        org(p,'org_name','org_edrpo','Генпідрядник за документом')
    for p in recs(row.get('uservices_projdoc')):
        org(p,'org_name','org_edrpo','Проєктна організація')
    for p in recs(row.get('uservices_projinv')):
        org(p,'org_name','org_edrpo','Технічна інвентаризація')
    dk=text(o.get('code_dkbs'))
    r={'object_id':key,'document_id':number,'number':number,'title':title,'region':region,'locality':locality,'address':address,'category':category(title,dk),
       'type':('ЄДЕССБ · тип '+text(o['build_doc_type'])) if o.get('build_doc_type') is not None else '',
       'state':('ЄДЕССБ · код '+text(row['reg_status_universal'])) if row.get('reg_status_universal') is not None else '',
       'consequence':{1:'СС1',2:'СС2',3:'СС3'}.get(o.get('obj_edesb_class'),''),
       'issued':date(row.get('reg_date')),'modified':changed,'url':CATALOG,'participants':participants}
    point=re.fullmatch(r'POINT\s*\(\s*(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s*\)',text(o.get('geometry')),flags=re.I)
    if point:
        lon,lat=map(float,point.groups())
        if 22<=lon<=41 and 44<=lat<=53:r.update(lat=lat,lon=lon)
    return r

def process(c,path,regions=(),since='',progress=None):
    from core import ingest
    select=c.execute("SELECT d.official_id,o.official_id FROM documents d JOIN objects o ON o.id=d.object_id WHERE d.source='edessb'")
    keys=dict(select)
    total={'scanned':0,'matched':0,'objects':0,'documents':0,'versions':0,'unchanged':0,'conflicts':0,'rejected':0}
    batch=[]
    def flush():
        if not batch:return
        res=ingest(c,'edessb',batch,period='Офіційний архів ЄДЕССБ')
        for k in ('objects','documents','versions','unchanged','conflicts','rejected'):total[k]+=res[k]
        batch.clear()
        if progress:progress(total)
    for row in zip_rows(path):
        total['scanned']+=1
        r=convert(row,regions,since,keys.get)
        if r:
            total['matched']+=1
            keys[r['document_id']]=r['object_id']
            batch.append(r)
            if len(batch)>=500:flush()
        elif progress and total['scanned']%10000==0:progress(total)
    flush()
    if not total['scanned']:raise ValueError('Порожній архів; не вважаємо успіхом')
    return total

def archive_filename_period(url):
    """Label the period stated by the source, not coverage or download time."""
    from datetime import date
    from urllib.parse import urlsplit
    name=urlsplit(url).path.rsplit('/',1)[-1]
    match=re.fullmatch(r'public_data_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})\.zip',name)
    if match:
        try:
            start,end=map(date.fromisoformat,match.groups())
            if start<=end:return {'from':start.isoformat(),'to':end.isoformat()}
        except ValueError:pass
    return None

def _archive_open(url, timeout=60):
    from urllib.request import Request, build_opener, HTTPRedirectHandler
    from urllib.parse import urlsplit
    def permitted(u):
        p=urlsplit(u)
        if p.scheme!='https' or p.netloc!='data.gov.ua':raise ValueError('Джерело має бути data.gov.ua через HTTPS')
        return u
    class Redirect(HTTPRedirectHandler):
        def redirect_request(self,req,fp,code,msg,headers,newurl):
            return super().redirect_request(req,fp,code,msg,headers,permitted(newurl))
    return build_opener(Redirect).open(Request(permitted(url),headers={'User-Agent':'Strider (open government data importer)'}),timeout=timeout)

def archive_catalog():
    """Check the official resource HTML only; do not open the ZIP."""
    from html.parser import HTMLParser
    from urllib.parse import urlsplit, urljoin
    class Links(HTMLParser):
        current=None
        def __init__(self):
            super().__init__()
            self.parts=[]
        def handle_data(self,data):
            self.parts.append(data)
        def handle_starttag(self,tag,attrs):
            a=dict(attrs)
            if tag=='a' and 'resource-url-analytics' in a.get('class','').split() and not self.current:
                url=urljoin(CATALOG,a.get('href',''))
                p=urlsplit(url)
                if p.scheme=='https' and p.netloc=='data.gov.ua' and '/resource/f33311fa-dc3f-4398-a3f1-88e7d20c8e2b/download/' in p.path and archive_filename_period(url):
                    self.current=url
    with _archive_open(CATALOG,15) as page:
        data=page.read(4*1024**2+1)
    if len(data)>4*1024**2:raise ValueError('Сторінка ресурсу завелика')
    links=Links();links.feed(data.decode('utf-8'))
    if not links.current:raise ValueError('Не знайдено поточний файл ресурсу ЄДЕССБ')
    plain=' '.join(' '.join(links.parts).split())
    version=re.search(r'\b(\d{1,9})\s*[—–-]\s*чинна\b',plain,re.I)
    md5=re.search(r'Контрольна сума файлу\s+([a-f0-9]{32})\b',plain,re.I)
    version=version.group(1) if version else None
    checksum=md5.group(1).lower() if md5 else None
    token=hashlib.sha256(json.dumps([links.current,version,checksum]).encode()).hexdigest()
    return {'url':links.current,'period':archive_filename_period(links.current),'version':version,'token':token,'md5':checksum}

def archive(cache, historical=None, *, candidate=None):
    import os
    cache=Path(cache);cache.mkdir(parents=True,exist_ok=True)
    if historical:
        if historical not in HISTORY:raise ValueError('Невідома архівна версія')
        revision,first,last=historical
        url=f'{CATALOG}/versions/{revision}/download'
        period={'from':first,'to':last}
        stem=f'edessb-historical-{revision}'
    else:
        chosen=candidate or archive_catalog()
        url=chosen['url'];period=chosen['period']
        token=chosen['token']
        stem='edessb-current'
    dest=cache/(stem+'.zip');meta=cache/(stem+'.json')
    try:m=json.loads(meta.read_text(encoding='utf-8'))
    except (ValueError,OSError):m={}
    if dest.is_file() and m.get('url')==url and m.get('size')==dest.stat().st_size and m.get('sha') and (historical or m.get('token')==token):
        return dest,m['sha'],period
    # Upgrade older cache entries without repeating the full download if the
    # public checksum proves the local ZIP is exactly today's publication.
    if not historical and chosen.get('md5') and dest.is_file() and m.get('url')==url and m.get('size')==dest.stat().st_size and dest.stat().st_size<=MAX_ZIP:
        md=hashlib.md5(usedforsecurity=False);sha=hashlib.sha256()
        with dest.open('rb') as f:
            while chunk:=f.read(1024**2):
                md.update(chunk);sha.update(chunk)
        if md.hexdigest()==chosen['md5']:
            meta.write_text(json.dumps({'url':url,'size':dest.stat().st_size,'sha':sha.hexdigest(),'token':token,'version':chosen['version']}),encoding='utf-8')
            return dest,sha.hexdigest(),period
    tmp=cache/(stem+'.tmp')
    try:
        h=hashlib.sha256();md=hashlib.md5(usedforsecurity=False);n=0
        with _archive_open(url) as r,tmp.open('wb') as out:
            expected=r.headers.get('Content-Length')
            while chunk:=r.read(1024**2):
                n+=len(chunk)
                if n>MAX_ZIP:raise ValueError('Архів ЄДЕССБ перевищує ліміт завантаження')
                h.update(chunk);md.update(chunk);out.write(chunk)
            if expected and n!=int(expected):raise ValueError('Архів завантажено не повністю')
        if not historical and chosen.get('md5') and md.hexdigest()!=chosen['md5']:
            raise ValueError('Контрольна сума не збігається з даними порталу')
        with zipfile.ZipFile(tmp) as z:
            if not z.infolist():raise ValueError('Порожній ZIP')
            if historical and z.namelist()!=[f'public_data_{first}_{last}.json']:
                raise ValueError('Назва історичного файлу не відповідає перевіреному періоду')
        os.replace(tmp,dest)
        meta.write_text(json.dumps({'url':url,'size':n,'sha':h.hexdigest(),'token':None if historical else token,'version':None if historical else chosen['version']}),encoding='utf-8')
        return dest,h.hexdigest(),period
    finally:tmp.unlink(missing_ok=True)

CHERNIHIV_MUO = 'https://chernigiv-rada.gov.ua/mistobudivna-documentaciya/id-52201'
CHERNIHIV_MUO_TYPE = 'МУО · не дозвіл'

def parse_chernihiv_muo(html):
    """Normalize the official municipal table without inventing a permit or point."""
    from html.parser import HTMLParser

    class Tables(HTMLParser):
        def __init__(self):
            super().__init__()
            self.tables=[]; self.depth=0; self.row=None; self.cell=None; self.skip=0
        def handle_starttag(self, tag, attrs):
            if tag=='table':
                if not self.depth:self.tables.append([])
                self.depth+=1
            if self.depth!=1:return
            if tag in ('script','style'):self.skip+=1
            if tag=='tr':self.row=[]
            if tag in ('td','th') and self.row is not None:
                self.span=dict(attrs).get('colspan','1'); self.cell=[]
            if tag=='br' and self.cell is not None:self.cell.append(' ')
        def handle_data(self, data):
            if self.depth==1 and self.cell is not None and not self.skip:self.cell.append(data)
        def handle_endtag(self, tag):
            if self.depth==1:
                if tag in ('script','style') and self.skip:self.skip-=1
                if tag in ('td','th') and self.cell is not None:
                    self.row.append((self.span,text(''.join(self.cell)))); self.cell=None
                if tag=='tr' and self.row is not None:
                    self.tables[-1].append(self.row); self.row=None; self.cell=None
            if tag=='table' and self.depth:self.depth-=1

    header=('Затвердження містобудівних умов та обмежень', "Замовник об'єкта будівництва",
            "Назва об'єкта будівництва", "Адреса об'єкта будівництва",
            'Інформація про внесення змін до містобудівних умов та обмежень',
            'Підстава для скасування або зупинення дії містобудівних умов та обмежень',
            'Електронна скан-копія примірника містобудівних умов та обмежень')
    def norm(v):return v.casefold().replace('’',"'").replace('ʼ',"'")
    parser=Tables(); parser.feed(html); parser.close()
    matches=[table[i+1:] for table in parser.tables for i,row in enumerate(table)
             if row and row[0][0]=='2' and tuple(norm(t) for _,t in row)==tuple(norm(t) for t in header)]
    if len(matches)!=1:raise ValueError('Не підтверджено єдину таблицю МУО Чернігова')
    def iso(s):
        try:return dt.datetime.strptime(s.replace(' ',''),'%d.%m.%Y').date()
        except ValueError:return None
    date_pattern=r'\d{1,2}\s*\.\s*\d{1,2}\s*\.\s*20\d{2}'
    registration=re.compile(rf'(\d{{1,5}}[А-ЯІЇЄҐа-яіїєґ]?)\s*[-–−]\s*[МM]\s*від\s*({date_pattern})',re.I)
    short_order=re.compile(rf'(?:№\s*)?(\d{{1,7}})\s*від\s*({date_pattern})',re.I)
    long_order=re.compile(rf'(?:Розпорядження ЧМВА|Рішення виконкому|Рішення ВК)\s*від\s*({date_pattern})\s*№\s*(\d{{1,7}})',re.I)
    work_types=('Нове будівництво','Реконструкція','Реставрація','Капітальний ремонт','Технічне переоснащення','Будівництво')
    company=re.compile(r'^(?:ТОВ|ТДВ|ПрАТ|ПАТ|АТ|КП|ПП|ПрВТП|ДП|ЖБК|ОСББ|товариство з обмеженою відповідальністю|приватне підприємство|комунальне підприємство|державне підприємство|акціонерне товариство)\s+\S',re.I)
    out={}
    for row in matches[0]:
        if len(row)!=8 or any(span!='1' for span,_ in row):continue
        order,reg,applicant,title,address,_,cancellation,_=[v for _,v in row]
        rm=registration.fullmatch(reg)
        sm=short_order.fullmatch(order); lm=long_order.fullmatch(order)
        if not rm or not (sm or lm) or not title or not address:continue
        issued=iso(rm[2]); order_date=iso(sm[2] if sm else lm[1])
        if not issued or not order_date:continue
        number=rm[1].upper()+'-М'
        key=f"chernihiv-muo:{issued.year}:{order_date.isoformat()}:{sm[1] if sm else lm[2]}:{number}"
        participants=[]
        if company.match(applicant) and len(applicant)<=240 and not re.search(r'[;@]|\d{7}|\bФОП\b',applicant,re.I):
            participants=[{'name':applicant,'entity_type':'company','role':'Замовник за МУО'}]
        work=next((v for v in work_types if title.casefold().startswith(v.casefold())), '')
        result={'object_id':key,'document_id':key,'number':f'{number} від {issued:%d.%m.%Y}',
                'title':title,'address':address,'region':'Чернігівська','locality':'Чернігів',
                'category':category(title,''),'type':CHERNIHIV_MUO_TYPE,'work_type':work,
                'state':'Відмітка про скасування або зупинення МУО' if cancellation not in ('','-','—','–')
                         else 'Опубліковано містобудівні умови; початок робіт не підтверджено',
                'issued':issued.isoformat(),'url':CHERNIHIV_MUO,'participants':participants}
        if key in out and out[key]!=result:raise ValueError('Конфлікт записів МУО з однаковим ключем')
        out[key]=result
    if not out:raise ValueError('Таблиця МУО не містить підтверджених записів')
    return list(out.values())
