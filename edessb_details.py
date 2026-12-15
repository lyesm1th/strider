"""Look up an exact permit and parse only its public participant tables."""
import json,re
from html.parser import HTMLParser
from urllib.parse import urlencode,urljoin,urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler
from edessb import PERMIT,text
BASE='https://e-construction.gov.ua/'
DETAIL=re.compile(r'/(?:document_detail/doc_id=\d+/optype=\d+|permits_doc_detail/\d+)')
SECTIONS={'applicants_info','general_contractor','responsible_for_work','subcontractors'}

def search_url(number):
    if not PERMIT.fullmatch(number):raise ValueError('Невірний номер документа ЄДЕССБ')
    return BASE+'search_in_registers?'+urlencode({'search':number})

class Links(HTMLParser):
    href=None
    def __init__(self,number):
        super().__init__()
        self.number=number;self.candidate=None;self.label=[];self.matches=set()
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='a' and 'search__result-link' in a.get('class','').split():
            self.candidate=a.get('href','');self.label=[]
    def handle_data(self,data):
        if self.candidate is not None:self.label.append(data)
    def handle_endtag(self,tag):
        if tag=='a' and self.candidate is not None:
            url=urljoin(BASE,self.candidate);p=urlsplit(url)
            if text(''.join(self.label))==self.number and p.scheme=='https' and p.netloc=='e-construction.gov.ua' and DETAIL.fullmatch(p.path) and not p.query:
                self.matches.add(url)
            self.candidate=None
    @property
    def single(self):
        return next(iter(self.matches)) if len(self.matches)==1 else None

class Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.section=None;self.header=False;self.h=[];self.row=None;self.cell=None
        self.tables={k:[] for k in SECTIONS}
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='h3':self.section=a.get('id') if a.get('data-title-nav')!='disabled' else None
        if tag=='h2':self.header=True
        if self.section in SECTIONS:
            if tag=='tr':self.row=[]
            if tag in ('td','th') and self.row is not None:self.cell=[]
            if tag=='br' and self.cell is not None:self.cell.append(' ')
    def handle_data(self,data):
        if self.header:self.h.append(data)
        if self.cell is not None:self.cell.append(data)
    def handle_endtag(self,tag):
        if tag=='h2':self.header=False
        if self.section not in SECTIONS:return
        if tag in ('td','th') and self.cell is not None:
            self.row.append(text(' '.join(self.cell)));self.cell=None
        if tag=='tr' and self.row is not None:
            self.tables[self.section].append(self.row);self.row=None

def _business_phones(value):
    # Do not accept embedded fragments of longer numbers.
    phones=set()
    for part in re.findall(r'(?<![0-9])(?:\+?38[\s.()–-]*)?\(?0[0-9]{2}\)?[\s.–-]*[0-9]{3}[\s.–-]*[0-9]{2}[\s.–-]*[0-9]{2}(?![0-9])',value):
        d=re.sub(r'\D','',part)
        if len(d)==10:d='38'+d
        if len(d)==12:phones.add('+'+d)
    return sorted(phones)

def extract(number,markup,participants):
    p=Tables();p.feed(markup)
    if number not in {text(h) for h in p.h}:raise ValueError('Портал повернув картку іншого документа')
    def key(s):return text(s).casefold().translate(str.maketrans('«»“”','""""'))
    by_name={}
    for x in participants:
        if x['role']=='Замовник' and x['code']:by_name.setdefault(key(x['name']),set()).add(x['code'])
    rows=[]
    for section,role in [('applicants_info','Замовник'),('general_contractor','Генпідрядник'),('subcontractors','Субпідрядник')]:
        table=p.tables[section]
        if not table:continue
        headers=[key(v) for v in table[0]]
        names={'Замовник':{'назва','організація'},'Генпідрядник':{'організація генеральний підрядник','генеральний підрядник'},'Субпідрядник':{'субпідрядник'}}
        field=next((i for i,h in enumerate(headers) if h in names[role]),None)
        org_contact=next((i for i,h in enumerate(headers) if h in ('контакти','контакти організації','телефон організації','контактний телефон організації')),None)
        code_field=next((i for i,h in enumerate(headers) if h in ('єдрпоу','код єдрпоу')),None)
        if field is None:continue
        for row in table[1:]:
            if len(row)<=field:continue
            name=row[field]
            if not name:continue
            m=re.fullmatch(r'(.+?)\s*\(([0-9]{8})\)',name)
            code=''
            if m:name,code=m.groups()
            elif code_field is not None and len(row)>code_field:code=row[code_field]
            if not code and role=='Замовник':
                candidates=by_name.get(key(name),set())
                if len(candidates)==1:code=next(iter(candidates))
            if not re.fullmatch(r'(?!0{8})[0-9]{8}',code):continue
            # Applicant email often names an individual. Staff and foreman
            # cells are never used as company contact sources.
            phone_cell=row[org_contact] if org_contact is not None and len(row)>org_contact else ''
            phones=_business_phones(phone_cell)
            rows.append({'name':name,'code':code,'role':role,'phones':phones,'emails':_emails(phone_cell),
                         'proof':'exact_document_role' if m or code_field is not None else 'matched_archive_name'})
    return {'companies':rows,'people':[]}

def fetch(number,participants):
    def page(url):return open_public(url,{'e-construction.gov.ua'},limit=3*1024**2)
    x=Links(number);x.feed(page(search_url(number)))
    if not x.single:raise ValueError('Портал не повернув однозначну публічну картку')
    return extract(number,page(x.single),participants)|{'url':x.single}


# Persistent, rate-limited business contact discovery.
import datetime as dt
from urllib.error import HTTPError,URLError
from core import now,today
from edessb import REGIONS

ROLES = ('Замовник', 'Забудовник', 'Підрядник', 'Генпідрядник', 'Генпідрядник за документом', 'Субпідрядник')
PHONE = re.compile(r'\+380[0-9]{9}')
CODE = re.compile(r'[0-9]{8}')
TERMINAL = ('done','no_phone','no_card','failed')
MIN_SECONDS = 5


def _after(stamp, seconds):
    return (dt.datetime.fromisoformat(stamp)+dt.timedelta(seconds=seconds)).isoformat()


def _regions(regions):
    if not isinstance(regions,(tuple,list)) or any(not isinstance(r,str) or r not in REGIONS for r in regions):
        raise ValueError('Виберіть коректну область')
    return sorted(set(regions))


def _init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS regional_lookups(
              number TEXT PRIMARY KEY, document_id INTEGER NOT NULL,
              version TEXT NOT NULL, state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
              due TEXT NOT NULL, phones INTEGER NOT NULL DEFAULT 0, error TEXT)""")
    c.execute("CREATE INDEX IF NOT EXISTS regional_lookups_due ON regional_lookups(state,due)")
    c.execute("CREATE INDEX IF NOT EXISTS regional_lookups_document ON regional_lookups(document_id)")
    c.execute("CREATE TABLE IF NOT EXISTS regional_lookup_clock(id INTEGER PRIMARY KEY CHECK(id=1), due TEXT NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS regional_requested(region TEXT PRIMARY KEY)")
    c.execute("CREATE TABLE IF NOT EXISTS object_contact_requests(number TEXT PRIMARY KEY, requested TEXT NOT NULL)")


def _scope(regions):
    return 'o.region IN ('+','.join('?' for _ in regions)+')'


def regional_status(c, regions):
    regions = _regions(regions)
    _init(c)
    out = dict.fromkeys(('queued','running',*TERMINAL,'phones'),0)
    out.update(regions=regions, retry_at=None, error=None)
    if regions:
        scope = _scope(regions)
        joined = f'FROM objects o INDEXED BY idx_objects_region CROSS JOIN documents d ON d.object_id=o.id CROSS JOIN regional_lookups j ON j.document_id=d.id WHERE {scope} AND o.merged_into IS NULL AND o.archived=0'
        for state,n,p in c.execute('SELECT j.state,count(*),sum(j.phones) '+joined+' GROUP BY j.state',regions):
            out[state] = n
            out['phones'] += p
        recent = c.execute('SELECT j.error '+joined+' AND j.error IS NOT NULL ORDER BY j.due DESC LIMIT 1',regions).fetchone()
        if recent:out['error']=recent[0]
        wait=c.execute('SELECT due FROM regional_lookup_clock WHERE id=1 AND due>?',(now(),)).fetchone()
        if wait:out['retry_at']=wait[0]
    return out


def enqueue_regions(c, regions):
    regions = _regions(regions)
    _init(c)
    if regions:
        c.executemany('INSERT OR IGNORE INTO regional_requested VALUES(?)',((r,) for r in regions))
        c.create_function('valid_regional_permit',1,lambda n:bool(n and PERMIT.fullmatch(n)))
        c.execute(f"""INSERT INTO regional_lookups(number,document_id,version,state,due)
             SELECT d.number,d.id,coalesce(d.current_hash,''),'queued',?
             FROM objects o INDEXED BY idx_objects_region CROSS JOIN documents d ON d.object_id=o.id
             WHERE {_scope(regions)} AND o.archived=0 AND o.merged_into IS NULL
             AND d.source='edessb' AND valid_regional_permit(d.number)
             ON CONFLICT(number) DO UPDATE SET document_id=excluded.document_id,version=excluded.version,
                state='queued',due=excluded.due,attempts=0,phones=0,error=NULL
             WHERE regional_lookups.version<>excluded.version AND regional_lookups.state<>'running'
                   AND regional_lookups.document_id=excluded.document_id""",(now(),*regions))
    c.commit()
    return regional_status(c,regions)


OBJECT_CONTACT_LIMIT=24

def object_contact_documents(c,members):
    slots=','.join('?' for _ in members)
    return [r for r in c.execute(f"""SELECT d.id,d.number,d.current_hash,d.issued,j.state,j.due,card.checked,card.payload, EXISTS(SELECT 1 FROM object_contact_requests r WHERE r.number=d.number) targeted
        FROM documents d LEFT JOIN regional_lookups j ON j.document_id=d.id AND j.version=coalesce(d.current_hash,'')
        LEFT JOIN public_permit_cards card ON card.document_id=d.id
        WHERE d.object_id IN ({slots}) AND d.source='edessb' ORDER BY d.issued DESC,d.id DESC""",members)
        if r['number'] and PERMIT.fullmatch(r['number'])]

def _recent_card(row,stamp):
    if not row['checked'] or row['checked']<_after(stamp,-86400):return False
    try:data=json.loads(row['payload'])
    except (ValueError,TypeError):return False
    return isinstance(data,dict) and data.get('_format')==2 and data.get('_hash')==row['current_hash']

def contact_worker_status(c,stamp,phase=None):
    c.execute("CREATE TABLE IF NOT EXISTS contact_worker_state(id INTEGER PRIMARY KEY CHECK(id=1), phase TEXT NOT NULL, stamp TEXT NOT NULL)")
    if phase is not None:
        with c:c.execute("INSERT OR REPLACE INTO contact_worker_state VALUES(1,?,?)",(phase,stamp))
        return
    row=c.execute('SELECT phase,stamp FROM contact_worker_state WHERE id=1').fetchone()
    if not row:return {'worker_state':'unavailable','worker_phase':None}
    age=(dt.datetime.fromisoformat(stamp)-dt.datetime.fromisoformat(row['stamp'])).total_seconds()
    phase=row['phase']
    # Public lookups can wait on network and imports can take minutes.
    return {'worker_state':'unavailable' if age>180 and phase=='idle' else
            'delayed' if age>90 else 'active','worker_phase':phase,'worker_updated':row['stamp']}

def object_contact_lookup(c,members,request=False):
    stamp=now()
    if request:c.execute('BEGIN IMMEDIATE')
    _init(c)
    docs=object_contact_documents(c,members)
    if request:
        # A repeated click cannot create additional requests. Keep search
        # bounded and reuse the region worker's public rate limits.
        outstanding=c.execute("""SELECT count(*) FROM object_contact_requests r
             JOIN regional_lookups j USING(number) WHERE j.state IN ('queued','running')""").fetchone()[0]
        capacity=max(0,min(OBJECT_CONTACT_LIMIT,100-outstanding))
        for d in docs:
            if _recent_card(d,stamp):continue
            if d['state'] in ('no_card','failed') and d['due']>_after(stamp,-3600):continue
            exists=c.execute('SELECT 1 FROM object_contact_requests WHERE number=?',(d['number'],)).fetchone()
            if d['state'] in ('queued','running') and exists:continue
            if not capacity:break
            if d['state'] not in ('queued','running'):c.execute("""INSERT INTO regional_lookups(number,document_id,version,state,due) VALUES(?,?,?,'queued',?)
                ON CONFLICT(number) DO UPDATE SET version=excluded.version,state='queued',
                 attempts=0,due=excluded.due,phones=0,error=NULL WHERE regional_lookups.state!='running'""",
                 (d['number'],d['id'],d['current_hash'] or '',stamp))
            c.execute('INSERT OR REPLACE INTO object_contact_requests VALUES(?,?)',(d['number'],stamp))
            capacity-=1
        c.commit()
        docs=object_contact_documents(c,members)
    known=checked=pending=failed=running=targeted=0
    waits=[]
    for d in docs:
        fresh=_recent_card(d,stamp)
        checked+=bool(fresh)
        if fresh:continue
        if d['state'] in ('queued','running'):
            pending+=1
            targeted+=bool(d['targeted'])
            if d['state']=='running':running+=1
            elif d['due']>stamp:waits.append(d['due'])
            else:waits.append(stamp)
        elif d['state'] in ('no_card','failed'):failed+=1
        else:known+=1
    clock=c.execute('SELECT due FROM regional_lookup_clock WHERE id=1 AND due>?',(stamp,)).fetchone()
    retry=max(clock[0] if clock else stamp,min(waits) if waits else stamp)
    return {'total':len(docs),'checked':checked,'pending':pending,'running':running,'targeted':targeted,'failed':failed,'unsearched':known,
            'retry_at':retry if retry>stamp else None,'waiting_for_portal':bool(clock and clock[0]>_after(stamp,90)),
            **contact_worker_status(c,stamp)}

def _pause(c, stamp):
    c.execute('INSERT INTO regional_lookup_clock VALUES(1,?) ON CONFLICT(id) DO UPDATE SET due=max(due,excluded.due)',(stamp,))


def store_permit_result(c,doc,result,parties,stamp):
    url=urlsplit(result.get('url',''))
    if url.scheme!='https' or url.netloc!='e-construction.gov.ua' or not DETAIL.fullmatch(url.path) or url.query or url.fragment:
        raise ValueError('Не підтверджено адресу картки')
    # If a refresh changed the document during lookup, discard the old result.
    current=c.execute('SELECT current_hash FROM documents WHERE id=?',(doc['id'],)).fetchone()
    if not current or current[0]!=doc['current_hash']:return 0
    known={(p['code'],p['role']) for p in parties}
    allowed=[];phones=set();emails=set();targeted=c.execute("SELECT 1 FROM object_contact_requests WHERE number=(SELECT number FROM documents WHERE id=?)",(doc['id'],)).fetchone()
    for p in result['companies']:
        code=p.get('code') or '';role=p.get('role');name=str(p.get('name') or '').strip()
        if not CODE.fullmatch(code) or code=='00000000' or role not in ROLES:continue
        if p.get('proof')!='exact_document_role' and (code,role) not in known:continue
        if name:c.execute('INSERT OR IGNORE INTO companies(code,name) VALUES(?,?)',(code,name))
        co=c.execute('SELECT id,name FROM companies WHERE code=?',(code,)).fetchone()
        if not co:continue
        allowed.append({'code':code,'role':role,'name':name or co['name'],'phones':[],'emails':[]})
        phones.update((co['id'],v) for v in p.get('phones',()) if isinstance(v,str) and PHONE.fullmatch(v))
        emails.update((co['id'],v) for v in p.get('emails',()) if isinstance(v,str) and v in _emails(v))
        if targeted:
            company_job_schema(c)
            c.execute("INSERT OR IGNORE INTO public_company_jobs VALUES(?,'queued',?,0)",(co['id'],stamp))

    for company_id,phone in sorted(phones):
        c.execute("""INSERT OR IGNORE INTO contacts(company_id,kind,value,url,checked,state)
                   VALUES(?,'phone',?,?,?,'Публічний контакт з картки ЄДЕССБ')""",
                  (company_id,phone,result['url'],stamp))
    for company_id,email in sorted(emails):
        c.execute("""INSERT OR IGNORE INTO contacts(company_id,kind,value,url,checked,state)
                   VALUES(?,'email',?,?,?,'ЄДЕССБ · дані документа')""",(company_id,email,result['url'],stamp))
    c.execute('INSERT OR REPLACE INTO public_permit_cards VALUES(?,?,?)',(doc['id'],stamp,
              json.dumps({'companies':allowed,'url':result['url'],'_hash':doc['current_hash'],'_format':2},ensure_ascii=False)))
    return len(phones)

def regional_tick(c,target_only=False):
    """Call serially under the worker lock; processes at most one permit."""
    _init(c)
    stamp=now()
    with c:
        c.execute("UPDATE regional_lookups SET state='queued' WHERE state='running' AND due<=?",(stamp,))
        if c.execute('SELECT 1 FROM regional_lookup_clock WHERE due>?',(stamp,)).fetchone():
            return False
        job=c.execute("""SELECT j.* FROM object_contact_requests r
            JOIN regional_lookups j USING(number) JOIN documents d ON d.id=j.document_id
            JOIN objects o ON o.id=d.object_id WHERE j.state='queued' AND j.due<=?
            AND o.merged_into IS NULL AND o.archived=0 ORDER BY r.requested DESC,j.number LIMIT 1""",(stamp,)).fetchone()
        if not job and not target_only:
            job=c.execute("""SELECT j.* FROM regional_lookups j JOIN documents d ON d.id=j.document_id
            JOIN objects o ON o.id=d.object_id WHERE j.state='queued' AND j.due<=?
            AND o.merged_into IS NULL AND o.archived=0 ORDER BY o.priority DESC,j.due,j.number LIMIT 1""",(stamp,)).fetchone()
        if not job:return False
        c.execute("UPDATE regional_lookups SET state='running',due=?,attempts=attempts+1 WHERE number=?",(_after(stamp,120),job['number']))
    current="""SELECT DISTINCT p.name,p.role,co.code,co.id FROM participants p JOIN companies co ON co.id=p.company_id
              JOIN versions v ON v.id=p.version_id JOIN documents d ON d.id=p.document_id
              WHERE p.document_id=? AND v.hash=d.current_hash"""
    parties=[dict(r) for r in c.execute(current,(job['document_id'],)) if r['role'] in ROLES and CODE.fullmatch(r['code'] or '')]
    state,error,delay,phones='no_phone',None,MIN_SECONDS,0
    try:
        result=fetch(job['number'],parties)
        with c:
            phones=store_permit_result(c,{'id':job['document_id'],'current_hash':job['version'] or None},result,parties,now())
        if phones:state='done'
    except ValueError:
        state,error='no_card','Не підтверджено публічну картку'
    except OSError as e:
        blocked=isinstance(e,HTTPError) and e.code in (403,429)
        delay=3600 if blocked else 60
        state='queued' if job['attempts']<2 else 'failed'
        error=('Портал обмежив запити' if blocked else 'Портал тимчасово не відповідає')
    finished=now()
    with c:
        _pause(c,_after(finished,delay))
        if state in TERMINAL:c.execute('DELETE FROM object_contact_requests WHERE number=?',(job['number'],))
        c.execute('UPDATE regional_lookups SET state=?,due=?,phones=?,error=? WHERE number=?',
                  (state,_after(finished,delay if state=='queued' else 0),phones,error,job['number']))
    return True


def requeue_requested(c):
    _init(c)
    regions=[r[0] for r in c.execute("SELECT region FROM regional_requested")]
    enqueue_regions(c,regions)

# Public HTML register: ordinary GET URLs generated by the portal date and paging controls.
# This is a bounded, explicitly requested supplement, not the documented paid bulk API.
LIVE_BASE=BASE+'document/optype=100'
LIVE_PAGE_LIMIT=10
LIVE_DETAIL_PATH=re.compile(r'/document_detail/doc_id=[0-9]+/optype=100')

def live_url(first,last,page=1):
    first,last=dt.date.fromisoformat(first),dt.date.fromisoformat(last)
    if not 0 <= (last-first).days <= 30 or last > dt.date.fromisoformat(today()):
        raise ValueError('Виберіть період до 31 дня, не в майбутньому')
    if type(page) is not int or not 1<=page<=10000:
        raise ValueError('Некоректна сторінка')
    return f'{LIVE_BASE}/filter=306_{first}_{last}'+(f'/page={page}' if page!=1 else '')

def open_public(url,hosts,limit=2*1024**2,reader=None):
    def allowed(value):
        p=urlsplit(value)
        if p.scheme!='https' or p.netloc not in hosts:raise ValueError('Не підтверджено джерело')
    class Redirect(HTTPRedirectHandler):
        def redirect_request(self,req,fp,code,msg,headers,newurl):
            allowed(newurl)
            return super().redirect_request(req,fp,code,msg,headers,newurl)
    allowed(url)
    get=reader or build_opener(Redirect()).open
    with get(Request(url,headers={'User-Agent':'Strider/0.3 (public registry reader)'}),timeout=20) as f:
        allowed(f.geturl())
        data=f.read(limit+1)
    if len(data)>limit:raise ValueError('Сторінка перевищує ліміт')
    return data.decode('utf-8-sig')

ORG_ROOT=BASE+'organizations/org_type=14/filter=598_'
ORG_DETAIL=re.compile(r'/organizations_detail/[0-9]+')
CITY_CSV='https://opendata.city-adm.lviv.ua/dataset/492b6bd2-da62-41a3-9e2b-1c5dd4225775/resource/5c1c4bc6-911f-44be-9c42-c8dac6737430/download/organizations.csv'
CITY_SOURCE='https://data.gov.ua/dataset/structura-lmr/resource/5c1c4bc6-911f-44be-9c42-c8dac6737430'
_CITY_CACHE=None
_MAIL=re.compile(r'[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}',re.I)
_SHARED_MAIL=re.compile(r'(?:office|info|contact|sales|zakupivli|admin|support|reception|secretary|service|post|press|export|marketing|tender|procurement|mail)(?:[._-][a-z0-9]+)?$',re.I)

def _emails(raw,verified_org=False):
    return sorted({m.lower() for m in _MAIL.findall(raw) if verified_org or _SHARED_MAIL.fullmatch(m.split('@',1)[0])})

def _site(value):
    try:p=urlsplit(value)
    except ValueError:return None
    return value if (p.scheme=='https' and p.hostname and '.' in p.hostname and not p.username
                     and not p.password and not p.fragment and len(value)<=600) else None

class OrganizationProfile(HTMLParser):
    def __init__(self):
        super().__init__()
        self.main=False;self.part=None;self.divs=0;self.field=[];self.label='';self.values={}
    def handle_starttag(self,tag,attrs):
        classes=dict(attrs).get('class','').split()
        if tag=='h3':self.main=dict(attrs).get('id')=='description_info'
        if tag!='div' or not self.main:return
        if self.part:
            self.divs+=1
        elif 'object-info_left' in classes or 'object-info_right' in classes:
            self.part='label' if 'object-info_left' in classes else 'value'
            self.divs=1;self.field=[]
    def handle_data(self,s):
        if self.part:self.field.append(s)
    def handle_endtag(self,tag):
        if tag!='div' or not self.part:return
        self.divs-=1
        if self.divs:return
        value=text(' '.join(self.field))
        if self.part=='label':self.label=value
        elif self.label:
            self.values.setdefault(self.label,set()).add(value)
            self.label=''
        self.part=None

class OrganizationLinks(HTMLParser):
    def __init__(self):
        super().__init__();self.urls=set()
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag!='a' or 'opendata__link' not in a.get('class','').split():return
        url=urljoin(BASE,a.get('href',''));p=urlsplit(url)
        if p.scheme=='https' and p.netloc=='e-construction.gov.ua' and ORG_DETAIL.fullmatch(p.path) and p.query=='org_type=14' and not p.fragment:
            self.urls.add(url)

def parse_company_profile(code,html,url):
    p=OrganizationProfile();p.feed(html)
    if p.values.get('Код ЄДРПОУ')!={code} or p.values.get('Правовий статус')!={'Юридична особа'}:
        raise ValueError('Код або статус юрособи не підтверджено')
    def field(label):
        values=p.values.get(label,set())
        return next(iter(values)) if len(values)==1 else ''
    channels=[('phone',v) for v in _business_phones(field('Телефон'))]
    channels.extend(('email',v) for v in _emails(field('Електронна пошта')))
    site=next((v for k in ('Веб-сайт','Офіційний веб-сайт','Сайт') if (v:=_site(field(k)))),None)
    if site:channels.append(('website',site))
    return [(k,v,url,'ЄДЕССБ · профіль юрособи') for k,v in channels]

def registry_company_contacts(code,loader=None):
    if not CODE.fullmatch(code) or code=='00000000':raise ValueError('Невірний код компанії')
    load=loader or (lambda url:open_public(url,{'e-construction.gov.ua'}))
    items=OrganizationLinks();items.feed(load(ORG_ROOT+code))
    if len(items.urls)!=1:return []
    url=next(iter(items.urls))
    return parse_company_profile(code,load(url),url)

def parse_city_companies(raw):
    from csv import DictReader
    from io import StringIO
    rows=DictReader(StringIO(raw.lstrip('\ufeff')))
    required={'id','homepage','contactPointName','contactPointEmail','contactPointTelephone'}
    if not required.issubset(rows.fieldnames or ()):raise ValueError('Міський довідник змінив формат')
    result={}
    for r in rows:
        code=(r['id'] or '').strip()
        if not CODE.fullmatch(code):continue
        point=(r['contactPointName'] or '').casefold()
        # Organizational posts only, not named contacts/individuals.
        shared=bool(re.fullmatch(r'(?:приймальня(?:\s+(?:керівника|директора))?|канцелярія|рецепція|офіс|гаряча лінія|довідкова|адміністрація)',point.strip()))
        contacts=[('phone',v) for v in _business_phones(r['contactPointTelephone'] or '')] if shared else []
        contacts.extend(('email',v) for v in _emails(r['contactPointEmail'] or '',verified_org=shared))
        site=_site((r['homepage'] or '').strip())
        if site:contacts.append(('website',site))
        if code in result:result[code]=[] # ambiguous duplicate
        else:result[code]=[(k,v,CITY_SOURCE,'Довідник Львівської міської ради') for k,v in contacts]
    return result

def city_company_contacts(code):
    import time
    global _CITY_CACHE
    if _CITY_CACHE is None or time.monotonic()>=_CITY_CACHE[0]:
        raw=open_public(CITY_CSV,{'opendata.city-adm.lviv.ua'},limit=1024**2)
        _CITY_CACHE=(time.monotonic()+86400,parse_city_companies(raw))
    return _CITY_CACHE[1].get(code,[])

# An allowlisted, reviewed official contact page per exact legal code.
# Never fetch a manager-supplied URL, registry website or search result here.
REVIEWED_COMPANY_SITES={
 '23269791':'https://areabud.com.ua/contact',
 '40670306':'https://big-kiev.com.ua/contacts/',
 '32461721':'https://oliyar.com.ua/kontakty/',
 '32126676':'https://city-adm.lviv.ua/lmr/utilities/lkp-munitsypalna-druzhyna/',
}
class VerifiedSiteContacts(HTMLParser):
    def __init__(self):
        super().__init__();self.script=None;self.structured=[];self.in_footer=0;self.links=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='footer':self.in_footer+=1
        if tag=='script' and a.get('type','').lower()=='application/ld+json':self.script=[]
        if tag=='a' and self.in_footer:
            v=a.get('href') or ''
            if v.startswith(('tel:','mailto:')):self.links.append(v)
    def handle_data(self,s):
        if self.script is not None:self.script.append(s)
    def handle_endtag(self,tag):
        if tag=='footer' and self.in_footer:self.in_footer-=1
        if tag=='script' and self.script is not None:
            try:self.structured.append(json.loads(''.join(self.script)))
            except (ValueError,RecursionError):pass
            self.script=None

def site_contact_rows(html,url):
    from urllib.parse import unquote
    p=VerifiedSiteContacts();p.feed(html)
    vals=set();nodes=[(x,False) for x in p.structured];remaining=150
    organization={'Organization','LocalBusiness','Corporation','ProfessionalService','GeneralContractor','GovernmentOrganization'}
    # Named Person records never become phone/email for the company.
    while nodes and remaining:
        x,allowed=nodes.pop();remaining-=1
        if isinstance(x,list):
            nodes.extend((v,allowed) for v in x[:50]);continue
        if not isinstance(x,dict):continue
        types=x.get('@type',[])
        types={types} if isinstance(types,str) else {v for v in types[:20] if isinstance(v,str)} if isinstance(types,list) else set()
        corporate=bool(types&organization or allowed and types=={'ContactPoint'})
        if corporate:
            phone=str(x.get('telephone','')).strip()[:120]
            if re.fullmatch(r'[+0-9 ().-]{8,35}',phone):
                digits=re.sub(r'\D','',phone)
                vals.update(('phone',v) for v in _business_phones(digits))
            vals.update(('email',v) for v in _emails(str(x.get('email',''))[:120]))
            if 'contactPoint' in x:nodes.append((x['contactPoint'],True))
        if '@graph' in x:nodes.append((x['@graph'],False))
    for item in p.links[:40]:
        kind,value=item.split(':',1);value=unquote(value.split('?',1)[0])[:160]
        if kind=='mailto':vals.update(('email',v) for v in _emails(value))
        else:
            # The footer can also list individual mobiles. Accept geographic
            # landline prefixes and 0-800 lines, not unknown mobile numbers.
            vals.update(('phone',v) for v in _business_phones(value)
                        if re.match(r'\+380(?:3[1-8]|4[134-8]|5[1-7]|6[12459]|800)',v))
    return [(k,v,url,'Офіційний сайт компанії') for k,v in sorted(vals)]

def reviewed_site_contacts(code,loader=None):
    url=REVIEWED_COMPANY_SITES.get(code)
    if not url:return []
    load=loader or (lambda u:open_public(u,{urlsplit(url).netloc},limit=1024**2))
    return site_contact_rows(load(url),url)


def company_job_summary(c,ids,request=False):
    company_job_schema(c)
    ids=sorted(set(ids))
    if not ids:return {'companies_pending':0,'companies_checked':0}
    slots=','.join('?' for _ in ids)
    stamp=now()
    if request:
        with c:
            count=c.execute("SELECT count(*) FROM public_company_jobs WHERE state IN ('queued','running')").fetchone()[0]
            for cid in ids[:max(0,min(40,100-count))]:
                c.execute("""INSERT INTO public_company_jobs VALUES(?,'queued',?,0)
                   ON CONFLICT(company_id) DO UPDATE SET state='queued',due=excluded.due,attempts=0
                   WHERE public_company_jobs.state IN ('done','error') AND public_company_jobs.due<=?""",(cid,stamp,stamp))
    p,n=c.execute(f"""SELECT count(*) FILTER(WHERE state IN ('queued','running')),
       count(*) FILTER(WHERE state='done') FROM public_company_jobs WHERE company_id IN ({slots})""",ids).fetchone()
    return {'companies_pending':p,'companies_checked':n}

def company_job_schema(c):
    c.execute("""CREATE TABLE IF NOT EXISTS public_company_jobs(
        company_id INTEGER PRIMARY KEY REFERENCES companies(id),
        state TEXT NOT NULL,due TEXT NOT NULL,attempts INTEGER NOT NULL)""")
    c.execute('CREATE INDEX IF NOT EXISTS idx_public_company_due ON public_company_jobs(state,due)')

def public_company_tick(c,registry=None,city=None,website=None):
    from core import norm
    _init(c);company_job_schema(c)
    stamp=now()
    with c:
        c.execute("UPDATE public_company_jobs SET state='queued' WHERE state='running' AND due<=?",(stamp,))
        if c.execute('SELECT 1 FROM regional_lookup_clock WHERE due>?',(stamp,)).fetchone():return False
        job=c.execute("""SELECT j.*,co.code,co.name FROM public_company_jobs j JOIN companies co ON co.id=j.company_id
                WHERE j.state='queued' AND j.due<=? ORDER BY j.due,j.company_id LIMIT 1""",(stamp,)).fetchone()
        if not job:return False
        c.execute("UPDATE public_company_jobs SET state='running',due=?,attempts=attempts+1 WHERE company_id=?",
                  (_after(stamp,120),job['company_id']))
    rows=[];blocked=False;failed=False
    try:rows.extend((registry or registry_company_contacts)(job['code']))
    except (OSError,ValueError) as exc:
        blocked=isinstance(exc,HTTPError) and exc.code in (403,429)
        failed=True
    if 'львів' in norm(job['name']) and ('комунальн' in norm(job['name']) or norm(job['name']).startswith('лкп ')):
        try:rows.extend((city or city_company_contacts)(job['code']))
        except (OSError,ValueError):pass
    if not blocked and (website or registry is None):
        try:rows.extend((website or reviewed_site_contacts)(job['code']))
        except (OSError,ValueError):pass
    stamp=now()
    with c:
        for kind,value,url,source in rows:
            c.execute("""INSERT OR IGNORE INTO contacts(company_id,kind,value,url,checked,state)
                       VALUES(?,?,?,?,?,?)""",(job['company_id'],kind,value,url,stamp,source))
        _pause(c,_after(stamp,3600 if blocked else MIN_SECONDS))
        delay=3600 if blocked or failed and not rows else 7*86400
        c.execute('UPDATE public_company_jobs SET state=?,due=? WHERE company_id=?',
                  ('error' if failed and not rows else 'done',_after(stamp,delay),job['company_id']))
    return True


class LiveList(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows={}; self.link=None; self.name=None; self.parts=[]; self.next=False
    def handle_starttag(self,tag,attrs):
        a=dict(attrs); classes=a.get('class','').split()
        if tag=='a' and 'opendata__link' in classes:
            absolute=urljoin(BASE,a.get('href',''))
            u=urlsplit(absolute)
            self.link=absolute if u.scheme=='https' and u.netloc=='e-construction.gov.ua' and not u.query and LIVE_DETAIL_PATH.fullmatch(u.path) else None
        elif tag=='a' and a.get('aria-label')=='Next' and re.search(r'(?:^|#)page[=-][1-9][0-9]*(?:#|$)',a.get('filter-user','')):
            self.next=True
        elif tag=='h3' and self.link and 'opendata__name' in classes:self.name=[]
    def handle_data(self,s):
        self.parts.append(s)
        if self.name is not None:self.name.append(s)
    def handle_endtag(self,tag):
        if tag=='a':
            self.link=None;self.name=None
        elif tag=='h3' and self.name is not None:
            number=text(''.join(self.name)).upper()
            if PERMIT.fullmatch(number):
                if number in self.rows and self.rows[number]!=self.link:
                    raise ValueError('Два посилання на один номер документа')
                self.rows[number]=self.link
            self.name=None

def parse_live_list(markup):
    p=LiveList();p.feed(markup)
    all_text=text(' '.join(p.parts))
    empty=bool(re.search(r'\b0 записів\b|нічого не знайдено|записів не знайдено|немає записів',all_text,re.I))
    if not p.rows and not empty:raise ValueError('Не вдалося підтвердити список реєстру')
    return list(p.rows.items()),p.next if p.rows else False

class LiveFields(HTMLParser):
    def __init__(self):
        super().__init__()
        self.level=0;self.side=None;self.sides={};self.top={};self.location={}
        self.section=None
    def handle_starttag(self,tag,attrs):
        a=dict(attrs); cls=a.get('class','').split()
        if tag=='h3' and 'object-title' in cls:
            self.section=a.get('id')
        if tag=='div':
            if self.level:
                self.level+=1
                if 'object-info_left' in cls:self.side=('k',self.level)
                if 'object-info_right' in cls:self.side=('v',self.level)
            elif 'object-info-item' in cls:
                self.level=1;self.sides={'k':[],'v':[]}
    def handle_data(self,s):
        if self.side:self.sides[self.side[0]].append(s)
    def handle_endtag(self,tag):
        if tag=='div' and self.level:
            if self.side and self.side[1]==self.level:self.side=None
            if self.level==1:
                want=self.location if self.section=='object_loc' else self.top
                k=text(' '.join(self.sides['k']));v=text(' '.join(self.sides['v']))
                if k and v and k not in want:want[k]=v
            self.level-=1

def parse_live_permit(number,url,markup,first,last):
    from edessb import REGIONS,category,normalize_region
    p=LiveFields();p.feed(markup)
    a=p.top
    # Use exact number from the detail, not the link text alone.
    if a.get('Реєстраційний номер в ЄДЕССБ')!=number:
        raise ValueError('Номер відкритої картки не збігається')
    title=a.get('Назва об’єкта') or a.get("Назва об'єкта")
    kind=a.get('Тип','')
    if not kind and a.get('Тип документу') and a.get('Версія документу') and a.get('Статус реєстрації'):
        raise ValueError('Реєстр показує лише коротку картку без назви, адреси й дати')
    if not any(x in kind.casefold() for x in ('про початок виконання','дозвіл на виконання')):
        if not kind:raise ValueError('Не знайдено тип документа')
        return None
    date_value=a.get('Дата реєстрації в ЄДЕССБ','')
    try:issued=dt.datetime.strptime(date_value,'%d.%m.%Y').date().isoformat()
    except ValueError:raise ValueError('Немає перевіреної дати реєстрації') from None
    if not first<=issued<=last:
        return None
    if not title:raise ValueError('Немає назви об’єкта')
    address=p.location.get('Адреса','')
    house=p.location.get('Номер будинку','')
    if house and address:address+=', '+house
    first_part=normalize_region(address.split(',')[0])
    region=first_part if first_part in REGIONS else ''
    return {'document_id':number,'object_id':'permit:'+number,'number':number,'title':title,
            'issued':issued,'modified':issued,'url':url,'address':address,'region':region,
            'category':category(title,''),'type':kind,'state':a.get('Статус документу',''),
            'consequence':a.get('Клас наслідків',''),'work_type':a.get('Вид будівництва',''),'participants':[]}

def fresh_schema(c):
    c.execute("""CREATE TABLE IF NOT EXISTS fresh_runs(id INTEGER PRIMARY KEY,provider TEXT NOT NULL,
      start TEXT NOT NULL,end TEXT NOT NULL,page INTEGER NOT NULL,offset INTEGER NOT NULL DEFAULT 0,pages INTEGER NOT NULL DEFAULT 0,
      state TEXT NOT NULL, discovered INTEGER NOT NULL DEFAULT 0,skipped INTEGER NOT NULL DEFAULT 0,
      incompatible INTEGER NOT NULL DEFAULT 0,listing TEXT,next_page INTEGER NOT NULL DEFAULT 0,
      stamp TEXT NOT NULL, fingerprint TEXT,error TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS fresh_documents(source TEXT NOT NULL,number TEXT NOT NULL,
      seen TEXT NOT NULL, PRIMARY KEY(source,number))""")

def fresh_status(c,provider):
    fresh_schema(c)
    r=c.execute('SELECT id,provider,start,end,page,pages,state,discovered,skipped,incompatible,stamp,error FROM fresh_runs WHERE provider=? ORDER BY id DESC LIMIT 1',(provider,)).fetchone()
    return dict(r) if r else {}

def fresh_request(c,provider,first='',last='',continuation=False):
    from core import today
    if provider not in ('portal','chernihiv'):raise ValueError('Невідоме джерело')
    if provider=='portal':live_url(first,last)
    else:first=last=today()
    fresh_schema(c)
    c.execute('BEGIN IMMEDIATE')
    old=fresh_status(c,provider)
    page=1
    if continuation:
        if old.get('state') not in ('partial','failed') or old.get('start')!=first or old.get('end')!=last:
            raise ValueError('Немає перевірки, яку можна продовжити для цього періоду')
        page=old['page']
    if old.get('state') not in ('queued','running'):
        c.execute("INSERT INTO fresh_runs(provider,start,end,page,state,stamp) VALUES(?,?,?,?,'queued',?)",(provider,first,last,page,now()))
    c.commit()
    return fresh_status(c,provider)

def fresh_tick(c,loader=None):
    """Process at most one public request; persistent page, position and progress."""
    from core import ingest,validate,digest
    fresh_schema(c)
    run=c.execute("SELECT * FROM fresh_runs WHERE state IN ('queued','running') ORDER BY id LIMIT 1").fetchone()
    if not run:return False
    def write(**fields):
        fields['stamp']=now()
        c.execute('UPDATE fresh_runs SET '+','.join(k+'=?' for k in fields)+' WHERE id=?',(*fields.values(),run['id']))
        c.commit()
    load=loader or (lambda url:open_public(url,{'e-construction.gov.ua','chernigiv-rada.gov.ua'},8*1024**2))
    def add(source,row):
        checked=validate(row)
        r=c.execute('SELECT current_hash FROM documents WHERE source=? AND official_id=?',(source,row['document_id'])).fetchone()
        if r and r['current_hash']==digest(checked):return False
        stats=ingest(c,source,[row],period='Публічна картка' if source=='edessb' else 'Містобудівний сигнал')
        return bool(stats['objects'] or stats['versions'])
    write(state='running')
    try:
        if run['provider']=='chernihiv':
            from edessb import CHERNIHIV_MUO,parse_chernihiv_muo
            rows=parse_chernihiv_muo(load(CHERNIHIV_MUO))
            added=0
            for row in rows:
                added+=add('chernihiv-muo',row)
            write(state='done',discovered=added,skipped=len(rows)-added)
        elif run['listing'] is None:
            listing,nxt=parse_live_list(load(live_url(run['start'],run['end'],run['page'])))
            fp=digest(listing)
            if fp==run['fingerprint']:raise ValueError('Портал повторив ту саму сторінку')
            write(listing=json.dumps(listing),next_page=int(nxt),offset=0,fingerprint=fp,
                  state='running' if listing else 'done')
        else:
            listing=json.loads(run['listing'])
            # Fast-forward known documents without making requests.
            i=run['offset'];skipped=run['skipped']
            while i<len(listing):
                n,url=listing[i]
                if c.execute("SELECT 1 FROM documents WHERE source='edessb' AND official_id=?",(n,)).fetchone():
                    i+=1;skipped+=1
                else:break
            if i>=len(listing):
                pages=run['pages']+1
                write(page=run['page']+1,pages=pages,offset=0,listing=None,skipped=skipped,
                    state=('partial' if pages>=LIVE_PAGE_LIMIT else 'running') if run['next_page'] else 'done')
            else:
                markup=load(url)
                try:
                    row=parse_live_permit(n,url,markup,run['start'],run['end'])
                except ValueError:
                    write(offset=i+1,skipped=skipped,incompatible=run['incompatible']+1)
                    return True
                if not row:write(offset=i+1,skipped=skipped+1)
                else:
                    added=add('edessb',row)
                    c.execute("INSERT OR IGNORE INTO fresh_documents VALUES('edessb',?,?)",(n,now()))
                    write(offset=i+1,skipped=skipped,discovered=run['discovered']+added)
    except (OSError,ValueError) as e:
        c.rollback()
        write(state='failed',error=f'Джерело відповіло HTTP {e.code}' if isinstance(e,HTTPError)
              else str(e)[:160] if isinstance(e,ValueError) else 'Джерело тимчасово недоступне')
    return True

# Regional chronological sweep. Each server date bucket is processed newest first.
# Official UI filter 311 is public oblast text; 306 is public registration date.
REGION_REPEAT_STOP=8

def oblast_url(region,day,page=1):
    from urllib.parse import quote
    if region not in REGIONS:raise ValueError('Невідома область')
    base=live_url(day,day,page)
    return base.replace(f'/filter=306_{day}_{day}',f'/filter=311_{quote(region,safe="")},306_{day}_{day}',1)

def sweep_schema(c):
    c.execute("""CREATE TABLE IF NOT EXISTS live_sweeps(
      id INTEGER PRIMARY KEY, requested TEXT NOT NULL, first TEXT NOT NULL, last TEXT NOT NULL,
      regions TEXT NOT NULL, full INTEGER NOT NULL, exhaustive INTEGER NOT NULL,
      state TEXT NOT NULL, error TEXT, completed TEXT, report_id INTEGER,
      stamped TEXT NOT NULL, retry_after TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS live_sweep_areas(
      sweep INTEGER NOT NULL REFERENCES live_sweeps(id), seq INTEGER NOT NULL, region TEXT NOT NULL,
      day TEXT NOT NULL, page INTEGER NOT NULL DEFAULT 1, offset INTEGER NOT NULL DEFAULT 0,
      listing TEXT, fingerprint TEXT, next_page INTEGER NOT NULL DEFAULT 0,
      repeats INTEGER NOT NULL DEFAULT 0, new INTEGER NOT NULL DEFAULT 0,
      known INTEGER NOT NULL DEFAULT 0, other INTEGER NOT NULL DEFAULT 0,
      unresolved INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'queued',
      PRIMARY KEY(sweep,region))""")
    c.execute("""CREATE TABLE IF NOT EXISTS live_sweep_seen(
      sweep INTEGER NOT NULL,region TEXT NOT NULL,number TEXT NOT NULL,result TEXT NOT NULL,
      PRIMARY KEY(sweep,region,number))""")
    c.execute("CREATE TABLE IF NOT EXISTS live_schedule_anchor(id INTEGER PRIMARY KEY CHECK(id=1), started TEXT NOT NULL)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_sweep_new ON live_sweep_seen(sweep,result,number)")

    area_columns={r[1] for r in c.execute('PRAGMA table_info(live_sweep_areas)')}
    for name,decl in [('finish_state','TEXT'),('retry_due','TEXT'),('list_attempts','INTEGER NOT NULL DEFAULT 0'),('card_failure_kind','TEXT'),('card_failure_streak','INTEGER NOT NULL DEFAULT 0')]:
        if name not in area_columns:c.execute(f'ALTER TABLE live_sweep_areas ADD COLUMN {name} {decl}')
    if 'hold_kind' not in {r[1] for r in c.execute('PRAGMA table_info(live_sweeps)')}:
        c.execute('ALTER TABLE live_sweeps ADD COLUMN hold_kind TEXT')
    c.execute("""CREATE TABLE IF NOT EXISTS live_sweep_issues(
      id INTEGER PRIMARY KEY, sweep INTEGER NOT NULL REFERENCES live_sweeps(id),
      region TEXT NOT NULL,day TEXT NOT NULL,number TEXT NOT NULL,url TEXT NOT NULL,
      error_kind TEXT NOT NULL,error TEXT NOT NULL,state TEXT NOT NULL,
      attempts INTEGER NOT NULL DEFAULT 0,retry_step INTEGER NOT NULL DEFAULT 0,due TEXT,title TEXT,address TEXT,object_id INTEGER REFERENCES objects(id),
      stamped TEXT NOT NULL, UNIQUE(sweep,region,number))""")
    if 'retry_step' not in {r[1] for r in c.execute('PRAGMA table_info(live_sweep_issues)')}:
        c.execute("ALTER TABLE live_sweep_issues ADD COLUMN retry_step INTEGER NOT NULL DEFAULT 0")
    c.execute("CREATE INDEX IF NOT EXISTS idx_sweep_issue_area ON live_sweep_issues(sweep,region,state,id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_sweep_issue_state ON live_sweep_issues(state,id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_sweep_issue_record ON live_sweep_issues(region,number,id)")
    c.execute("CREATE TABLE IF NOT EXISTS live_portal_hold(id INTEGER PRIMARY KEY CHECK(id=1),kind TEXT,until TEXT,label TEXT)")
    if not c.execute("SELECT 1 FROM live_portal_hold WHERE id=1").fetchone():
        c.execute("INSERT OR IGNORE INTO live_portal_hold(id) VALUES(1)")
        c.commit()

def sweep_status(c):
    sweep_schema(c)
    r=c.execute('SELECT * FROM live_sweeps ORDER BY id DESC LIMIT 1').fetchone()
    if r:
        active=dict(r)
        active['regions']=json.loads(r['regions'])
        active['areas']=[dict(a) for a in c.execute(
            '''SELECT a.region,a.state,a.day,a.page,a.repeats,a.new,a.known,a.other,a.unresolved,a.retry_due,
               coalesce(d.count,0) AS deferred FROM live_sweep_areas a LEFT JOIN
               (SELECT region,count(*) AS count FROM live_sweep_issues WHERE sweep=? AND state='deferred' GROUP BY region) d
               ON a.region=d.region WHERE a.sweep=? ORDER BY a.seq''',(r['id'],r['id']))]
        reasons={}
        for problem in c.execute("""SELECT region,error_kind,min(error) AS label,count(*) AS total
             FROM live_sweep_issues WHERE sweep=? AND state IN ('deferred','manual','blocked','retrying')
             GROUP BY region,error_kind ORDER BY region,total DESC,error_kind""",(r['id'],)):
            group=reasons.setdefault(problem['region'],[])
            if len(group)<3:group.append({k:problem[k] for k in ('error_kind','label','total')})
        for area in active['areas']:area['reasons']=reasons.get(area['region'],[])
    else:active=None
    last=c.execute("SELECT id,first,last,completed,report_id FROM live_sweeps WHERE full=1 AND state='done' ORDER BY id DESC LIMIT 1").fetchone()
    anchor=c.execute('SELECT started FROM live_schedule_anchor WHERE id=1').fetchone()
    basis=last['completed'] if last else anchor[0] if anchor else None
    due=(dt.datetime.fromisoformat(basis)+dt.timedelta(days=30)).isoformat() if basis else None
    hold=c.execute('SELECT kind,until,label FROM live_portal_hold WHERE id=1').fetchone()
    active_hold=hold['kind'] and (not hold['until'] or hold['until']>now())
    return {'job':active,'last_full':dict(last) if last else None,'due':due,'today':today(),'portal_hold':dict(hold) if active_hold else None}

def sweep_request(c,regions=(),first=None,last=None,*,exhaustive=False,resume=False):
    import datetime as dt
    if not isinstance(regions,(list,tuple)) or any(r not in REGIONS for r in regions):raise ValueError('Невідома область')
    if not isinstance(exhaustive,bool):raise ValueError('Невідомий режим')
    selection=list(dict.fromkeys(regions)) or list(REGIONS)
    sweep_schema(c)
    c.execute('BEGIN IMMEDIATE')
    current=c.execute("""SELECT * FROM live_sweeps WHERE state IN ('queued','running','report','paused') ORDER BY id LIMIT 1""").fetchone()
    if current:
        if current['state']=='paused' and resume:
            if current['hold_kind']=='rate_limit' and current['retry_after'] and current['retry_after']>now():
                raise ValueError('ЄДЕССБ обмежив запити. Пауза джерела ще триває.')
            c.execute("UPDATE live_sweeps SET state='queued',error=NULL,retry_after=NULL,hold_kind=NULL,stamped=? WHERE id=?",(now(),current['id']))
            c.execute("UPDATE live_sweep_areas SET list_attempts=0,retry_due=NULL WHERE sweep=? AND listing IS NULL",(current['id'],))
            if current['hold_kind']=='access':
                c.execute('UPDATE live_portal_hold SET kind=NULL,until=NULL,label=NULL WHERE id=1')
        c.commit()
        return sweep_status(c)
    dt_last=dt.date.fromisoformat(last or today())
    # A standard live run always covers the previous 30 calendar dates, inclusive.
    # Historical backfill is opt-in via the archive or explicit dates, not a side
    # effect of when a cumulative ZIP was downloaded.
    dt_first=dt.date.fromisoformat(first) if first else dt_last-dt.timedelta(days=29)
    if dt_last<dt_first or dt_last>dt.date.fromisoformat(today()) or dt_first<dt.date(2020,7,6):
        raise ValueError('Виберіть чинний період державного реєстру')
    stamp=now()
    jid=c.execute("""INSERT INTO live_sweeps(requested,first,last,regions,full,exhaustive,state,stamped)
                    VALUES(?,?,?,?,?,?,'queued',?)""",
                 (stamp,dt_first.isoformat(),dt_last.isoformat(),json.dumps(selection,ensure_ascii=False),
                  int(len(selection)==len(REGIONS)),int(exhaustive),stamp)).lastrowid
    c.executemany("INSERT INTO live_sweep_areas(sweep,seq,region,day) VALUES(?,?,?,?)",
                  ((jid,seq,region,dt_last.isoformat()) for seq,region in enumerate(selection)))
    c.commit()
    return sweep_status(c)

SWEEP_RETRY_DELAYS=(5,10,15)
_PUBLIC_INCOMPLETE_PAUSES=tuple(f'Три картки поспіль: {label}. Збережено місце зупинки.' for label in (
    'Реєстр показує лише коротку картку без назви, адреси й дати',
    'У картці немає підтвердженої області',
))



def sweep_failure(error, stamp):
    """Classify only observed errors; server restrictions are not card timeouts."""
    from email.utils import parsedate_to_datetime
    if isinstance(error,HTTPError):
        code=error.code
        if code==403:
            return 'access_denied','Джерело відхилило доступ (HTTP 403)',False,'access',None
        retry_header=error.headers.get('Retry-After') if error.headers else None
        if code==429 or (code==503 and retry_header):
            seconds=900
            if retry_header:
                try:
                    seconds=int(retry_header)
                except ValueError:
                    try:
                        seconds=int((parsedate_to_datetime(retry_header)-dt.datetime.fromisoformat(stamp)).total_seconds())+1
                    except (ValueError,TypeError,OverflowError):pass
            try:retry=_after(stamp,max(seconds,5))
            except OverflowError:retry=dt.datetime.max.replace(tzinfo=dt.timezone.utc).isoformat()
            return 'rate_limit',f'Пауза за відповіддю джерела (HTTP {code})',False,'rate_limit',retry
        if code in (408,504):
            return 'timeout',f'Перевищено час очікування (HTTP {code})',True,None,None
        if code in (404,410):
            return 'not_found',f'Публічна картка недоступна (HTTP {code})',False,None,None
        if 500<=code<=599:
            return 'server',f'Помилка джерела (HTTP {code})',True,None,None
        return 'http',f'Джерело відповіло HTTP {code}',False,None,None
    reason=error.reason if isinstance(error,URLError) else error
    if isinstance(reason,TimeoutError) or getattr(reason,'errno',None) in (60,110,10060):
        return 'timeout','Перевищено час очікування',True,None,None
    if isinstance(error,OSError):
        return 'connection','Не вдалося з’єднатися з ЄДЕССБ',True,None,None
    return 'format','Джерело не повернуло очікуваний формат',False,None,None


def _card_probe(loader,number,url,day,region):
    """One request. Irrelevant documents differ from unidentifiable ones."""
    if not _official_detail_url(url):
        return None,('identity','Не підтверджено адресу картки ЄДЕССБ',False,None,None)
    try:
        markup=loader(url)
    except (OSError,ValueError) as error:
        return None,sweep_failure(error,now())
    try:
        row=parse_live_permit(number,url,markup,day,day)
    except ValueError as error:
        kind='identity' if 'Номер' in str(error) else 'public_summary' if 'коротку картку' in str(error) else 'format'
        return None,(kind,str(error)[:200],False,None,None)
    if row and not row['region']:
        return row,('missing_region','У картці немає підтвердженої області',False,None,None)
    if row and row['region']!=region:
        return row,('region_mismatch','Область картки не збігається з фільтром',False,None,None)
    return row,None


def _official_detail_url(url):
    if not isinstance(url,str):return False
    p=urlsplit(url)
    return p.scheme=='https' and p.netloc=='e-construction.gov.ua' and not p.query and not p.fragment and bool(LIVE_DETAIL_PATH.fullmatch(p.path))


def _store_live_card(c,row):
    from core import ingest
    if not row:return None,False
    n=row['document_id']
    previous=c.execute("SELECT object_id FROM documents WHERE source='edessb' AND official_id=?",(n,)).fetchone()
    if previous:return previous[0],False
    stats=ingest(c,'edessb',[row],period='Публічна картка · область')
    obj=c.execute("SELECT object_id FROM documents WHERE source='edessb' AND official_id=?",(n,)).fetchone()
    c.execute("INSERT OR IGNORE INTO fresh_documents VALUES('edessb',?,?)",(n,now()))
    return obj[0] if obj else None,bool(stats['objects'] or stats['versions'])


def _portal_hold(c,kind,retry,label):
    c.execute("""UPDATE live_portal_hold SET kind=?,until=?,label=? WHERE id=1""",(kind,retry,label))
    c.commit()


def sweep_tick(c,loader=None):
    # Consume cached matches without extra calls; at most one remote call per cycle.
    sweep_schema(c)
    stamp=now()
    hold=c.execute('SELECT * FROM live_portal_hold WHERE id=1').fetchone()
    if hold['kind'] and (not hold['until'] or hold['until']>stamp):return True
    # Resume legacy v0.3.26 pauses caused solely by legitimately incomplete
    # cards. Keep the exact area, cursor and existing deferred items intact.
    stale=c.execute("""SELECT id FROM live_sweeps WHERE state='paused' AND hold_kind IS NULL
                     AND retry_after IS NULL AND error IN (?,?) ORDER BY id LIMIT 1""",
                     _PUBLIC_INCOMPLETE_PAUSES).fetchone()
    if stale:
        c.execute("UPDATE live_sweeps SET state='queued',error=NULL,stamped=? WHERE id=? AND state='paused'",
                  (stamp,stale['id']))
        c.commit()
    load=loader or (lambda url:open_public(url,{'e-construction.gov.ua'}))
    did_fetch=False
    def fetch_once(url):
        nonlocal did_fetch
        did_fetch=True
        return load(url)
    did_work=False
    for _ in range(32):
        progressed=_sweep_step(c,fetch_once)
        did_work=did_work or progressed
        if progressed is None:return True       # Waiting, not an idle network slot.
        if not progressed or did_fetch:break
    if not did_work:
        return _manual_issue_tick(c,fetch_once)
    return did_work


def _sweep_step(c,loader):
    from core import digest
    stamp=now()
    r=c.execute("""SELECT * FROM live_sweeps WHERE state IN ('queued','running')
                  OR (state='paused' AND retry_after<=?) ORDER BY id LIMIT 1""",(stamp,)).fetchone()
    if not r:return False
    area=c.execute("""SELECT * FROM live_sweep_areas WHERE sweep=? AND state IN ('queued','running','tail') ORDER BY seq LIMIT 1""",(r['id'],)).fetchone()
    if not area:
        c.execute("UPDATE live_sweeps SET state='report',stamped=?,error=NULL,retry_after=NULL WHERE id=?",(stamp,r['id']));c.commit()
        return True
    def store(**fields):
        if fields:c.execute('UPDATE live_sweep_areas SET '+','.join(k+'=?' for k in fields)+' WHERE sweep=? AND region=?',
                            (*fields.values(),r['id'],area['region']))
        c.execute("UPDATE live_sweeps SET state='running',stamped=?,error=NULL,retry_after=NULL,hold_kind=NULL WHERE id=?",(now(),r['id']))
        c.commit()
    def pause(label,hold_kind=None,retry=None):
        c.execute("UPDATE live_sweeps SET state='paused',stamped=?,error=?,retry_after=?,hold_kind=? WHERE id=?",
                  (now(),label,retry,hold_kind,r['id']))
        if hold_kind:_portal_hold(c,hold_kind,retry,label)
        else:c.commit()
    def seen(number,result):
        c.execute("""INSERT INTO live_sweep_seen VALUES(?,?,?,?)
                     ON CONFLICT(sweep,region,number) DO UPDATE SET result=excluded.result""",
                  (r['id'],area['region'],number,result))
    def issue_state(issue,state,attempts,problem=None,row=None,due=None,object_id=None,retry_step=None):
        values={'state':state,'attempts':attempts,'due':due,'stamped':now()}
        if object_id is not None:values['object_id']=object_id
        if retry_step is not None:values['retry_step']=retry_step
        if row:values.update(title=row.get('title'),address=row.get('address'))
        if problem:values.update(error_kind=problem[0],error=problem[1])
        c.execute('UPDATE live_sweep_issues SET '+','.join(k+'=?' for k in values)+' WHERE id=?',(*values.values(),issue['id']))
    def defer_or_pause(problem,**fields):
        kind,label,_,_,_=problem
        # A short published card is a valid response, not a source outage.
        # Likewise, an omitted address is item-level, not evidence that the
        # whole regional list failed. Preserve both for the bounded tail.
        systemic=kind in ('format','identity','region_mismatch','timeout','connection','server')
        streak=(area['card_failure_streak']+1 if area['card_failure_kind']==kind else 1) if systemic else 0
        if streak<3:
            store(card_failure_streak=streak,card_failure_kind=kind if systemic else None,**fields)
            return
        store(card_failure_streak=0,card_failure_kind=None,**fields)
        transient=kind in ('timeout','connection','server')
        wait=_after(now(),900) if transient else None
        pause(f'Три картки поспіль: {label}. Збережено місце зупинки.',None,wait)
    def begin_tail(reason,**fields):store(state='tail',finish_state=reason,retry_due=None,**fields)
    def advance():
        if area['next_page']:
            store(page=area['page']+1,listing=None,offset=0,next_page=0,state='running',list_attempts=0)
        else:
            previous=(dt.date.fromisoformat(area['day'])-dt.timedelta(days=1)).isoformat()
            if previous>=r['first']:
                store(day=previous,page=1,listing=None,fingerprint=None,offset=0,next_page=0,state='running',list_attempts=0)
            else:begin_tail('exhausted')
    if area['retry_due'] and area['retry_due']>stamp:return None
    if area['state']=='tail':
        issue=c.execute("""SELECT * FROM live_sweep_issues WHERE sweep=? AND region=? AND state='deferred'
                           ORDER BY id LIMIT 1""",(r['id'],area['region'])).fetchone()
        if not issue:
            store(state=area['finish_state'] or 'exhausted',retry_due=None)
            return True
        existing=c.execute("SELECT object_id FROM documents WHERE source='edessb' AND official_id=?",
                           (issue['number'],)).fetchone()
        if existing:
            # The official archive may have filled this record since the first pass.
            # The document number, not a name/address guess, identifies the same record.
            issue_state(issue,'resolved',issue['attempts'],object_id=existing[0])
            seen(issue['number'],'other')
            store(other=area['other']+1,card_failure_streak=0,card_failure_kind=None)
            return True
        row,problem=_card_probe(loader,issue['number'],issue['url'],issue['day'],area['region'])
        attempts=issue['attempts']+1
        if problem and problem[3]:
            # A portal-wide response is not a completed per-card verification.
            issue_state(issue,'deferred',attempts,problem,row,problem[4])
            pause(problem[1],problem[3],problem[4])
        elif problem:
            issue_state(issue,'manual',attempts,problem,row)
            seen(issue['number'],'unresolved')
            defer_or_pause(problem,unresolved=area['unresolved']+1)
        else:
            oid,new=_store_live_card(c,row)
            issue_state(issue,'resolved',attempts,row=row,object_id=oid)
            seen(issue['number'],'new' if new else 'other')
            store(new=area['new']+int(new),other=area['other']+int(not new),card_failure_streak=0,card_failure_kind=None)
        return True
    if area['listing'] is None:
        try:
            page,nxt=parse_live_list(loader(oblast_url(area['region'],area['day'],area['page'])))
            fp=digest(page)
            if page and fp==area['fingerprint']:raise ValueError('Портал повторив сторінку; повноту не підтверджено')
        except (OSError,ValueError) as error:
            kind,label,retryable,hold,retry=sweep_failure(error,stamp)
            if isinstance(error,ValueError):label=str(error)[:180]
            attempts=area['list_attempts']+1
            if hold:pause(label,hold,retry)
            elif retryable and attempts<=len(SWEEP_RETRY_DELAYS):
                due=_after(now(),SWEEP_RETRY_DELAYS[attempts-1])
                store(list_attempts=attempts,retry_due=due)
                c.execute('UPDATE live_sweeps SET error=? WHERE id=?',('Список області: '+label,r['id']));c.commit()
            else:
                # Never skip a failed page: there may be unknown cards on it.
                pause('Список області: '+label,None,_after(now(),900) if retryable else None)
            return True
        store(listing=json.dumps(page),fingerprint=fp,next_page=int(nxt),offset=0,state='running',retry_due=None,list_attempts=0)
        return True
    page=json.loads(area['listing'])
    if area['offset']>=len(page):
        advance();return True
    number,url=page[area['offset']]
    same=c.execute('SELECT 1 FROM live_sweep_seen WHERE sweep=? AND region=? AND number=?',(r['id'],area['region'],number)).fetchone()
    if same:
        store(offset=area['offset']+1);return True
    local=c.execute("""SELECT o.region,d.issued,(SELECT min(received) FROM versions WHERE document_id=d.id) AS known_since,d.object_id
                       FROM documents d JOIN objects o ON o.id=d.object_id WHERE d.source='edessb' AND d.official_id=?""",(number,)).fetchone()
    issue=c.execute("SELECT * FROM live_sweep_issues WHERE sweep=? AND region=? AND number=?",(r['id'],area['region'],number)).fetchone()
    added=0
    if local:
        outcome=('known' if local['region']==area['region'] and local['issued']==area['day']
                 and local['known_since'] and local['known_since']<r['requested'] else 'other')
        if issue:issue_state(issue,'resolved',issue['attempts'],object_id=local['object_id'])
    else:
        row,problem=_card_probe(loader,number,url,area['day'],area['region'])
        if problem:
            attempts=(issue['attempts'] if issue else 0)+1
            if not issue:
                c.execute("""INSERT INTO live_sweep_issues(sweep,region,day,number,url,error_kind,error,state,stamped)
                             VALUES(?,?,?,?,?,?,?,'retrying',?)""",
                             (r['id'],area['region'],area['day'],number,url,problem[0],problem[1],now()))
                issue=c.execute("SELECT * FROM live_sweep_issues WHERE sweep=? AND region=? AND number=?",(r['id'],area['region'],number)).fetchone()
            if problem[3]:
                issue_state(issue,'blocked',attempts,problem,row,problem[4])
                store(repeats=0,retry_due=None)
                pause(problem[1],problem[3],problem[4])
            elif problem[2] and issue['retry_step']<len(SWEEP_RETRY_DELAYS):
                due=_after(now(),SWEEP_RETRY_DELAYS[issue['retry_step']])
                issue_state(issue,'retrying',attempts,problem,row,due,retry_step=issue['retry_step']+1)
                store(repeats=0,retry_due=due)
            else:
                issue_state(issue,'deferred',attempts,problem,row)
                seen(number,'deferred')
                defer_or_pause(problem,offset=area['offset']+1,repeats=0,retry_due=None)
            return True
        oid,new=_store_live_card(c,row)
        added=int(new);outcome='new' if new else 'other'
        if issue:issue_state(issue,'resolved',issue['attempts']+1,row=row,object_id=oid)
    seen(number,outcome)
    streak=area['repeats']+1 if outcome=='known' else 0
    fields=dict(offset=area['offset']+1,repeats=streak,new=area['new']+added,known=area['known']+int(outcome=='known'),
                other=area['other']+int(outcome=='other'),card_failure_streak=0,card_failure_kind=None)
    if streak>=REGION_REPEAT_STOP and not r['exhaustive']:begin_tail('overlap',**fields)
    else:store(state='running',retry_due=None,**fields)
    return True


def _manual_issue_tick(c,loader):
    issue=c.execute("SELECT * FROM live_sweep_issues WHERE state='manual_queued' ORDER BY id LIMIT 1").fetchone()
    if not issue:return False
    existing=c.execute("SELECT object_id FROM documents WHERE source='edessb' AND official_id=?",(issue['number'],)).fetchone()
    if existing:
        c.execute("UPDATE live_sweep_issues SET state='resolved',object_id=?,stamped=? WHERE id=?",(existing[0],now(),issue['id']))
        c.commit()
        return True
    row,problem=_card_probe(loader,issue['number'],issue['url'],issue['day'],issue['region'])
    if problem:
        kind,label,_,hold,retry=problem
        c.execute("""UPDATE live_sweep_issues SET state='manual',error_kind=?,error=?,attempts=attempts+1,
                     due=NULL,stamped=?,title=coalesce(?,title),address=coalesce(?,address) WHERE id=?""",
                  (kind,label,now(),(row or {}).get('title'),(row or {}).get('address'),issue['id']))
        if hold=='rate_limit':_portal_hold(c,hold,retry,label)
    else:
        oid,_new=_store_live_card(c,row)
        if oid:
            c.execute("UPDATE live_sweep_issues SET state='resolved',object_id=?,attempts=attempts+1,due=NULL,stamped=? WHERE id=?",(oid,now(),issue['id']))
        else:
            c.execute("UPDATE live_sweep_issues SET state='resolved',error_kind='not_applicable',error='Картка не належить до цього оновлення',attempts=attempts+1,due=NULL,stamped=? WHERE id=?",(now(),issue['id']))
    c.commit()
    return True


def reconcile_archived_sweep_issues(c):
    """Use a newly imported official document to resolve earlier public-card gaps."""
    matches=c.execute("""SELECT i.id,i.sweep,i.region,i.number,d.object_id,s.result
        FROM live_sweep_issues i
        JOIN documents d ON d.source='edessb' AND d.official_id=i.number
        LEFT JOIN live_sweep_seen s ON s.sweep=i.sweep AND s.region=i.region AND s.number=i.number
        WHERE i.state IN ('blocked','retrying','deferred','manual','manual_queued')""").fetchall()
    stamp=now()
    for row in matches:
        c.execute("""UPDATE live_sweep_issues SET state='resolved',object_id=?,due=NULL,stamped=?
                     WHERE id=? AND state<>'resolved'""",(row['object_id'],stamp,row['id']))
        if row['result'] in ('deferred','unresolved'):
            c.execute("UPDATE live_sweep_seen SET result='other' WHERE sweep=? AND region=? AND number=?",
                      (row['sweep'],row['region'],row['number']))
            c.execute("""UPDATE live_sweep_areas SET other=other+1,
                         unresolved=max(0,unresolved-?) WHERE sweep=? AND region=?""",
                      (int(row['result']=='unresolved'),row['sweep'],row['region']))
    c.commit()
    return len(matches)


def _issue_payload(row):
    out=dict(row)
    out['can_retry']=out['state']=='manual' and out['error_kind']!='access_denied'
    out['can_assign']=out['state']=='manual'
    return out


def sweep_issue_list(c,after=0):
    rows=c.execute("""SELECT i.* FROM live_sweep_issues i WHERE i.state!='resolved' AND i.id>?
                      AND NOT EXISTS(SELECT 1 FROM live_sweep_issues later WHERE later.region=i.region AND later.number=i.number AND later.id>i.id)
                      ORDER BY i.id LIMIT 101""",(after,)).fetchall()
    return {'items':[_issue_payload(r) for r in rows[:100]],'next':rows[99]['id'] if len(rows)>100 else None}


def sweep_issue_action(c,user,body):
    from core import audit,digest,validate
    c.execute('BEGIN IMMEDIATE')
    ident=body.get('id')
    if type(ident) is not int or ident<1:raise ValueError('Виберіть запис')
    row=c.execute("SELECT * FROM live_sweep_issues WHERE id=?",(ident,)).fetchone()
    if not row:raise LookupError('Запис не знайдено')
    if row['state']!='manual':raise ValueError('Поточний стан не дозволяє ручну дію')
    n=row['number']
    action=body.get('action')
    if action=='retry':
        if row['error_kind']=='access_denied':raise PermissionError('Джерело відхилило доступ; автоматичний повтор вимкнено')
        c.execute("UPDATE live_sweep_issues SET state='manual_queued',stamped=? WHERE id=?",(now(),ident))
    elif action=='assign':
        region=body.get('region')
        if region not in REGIONS:raise ValueError('Виберіть підтверджену область')
        oid=body.get('object_id')
        exists=c.execute("""SELECT d.object_id,o.region,o.owner,o.merged_into FROM documents d JOIN objects o ON o.id=d.object_id
                           WHERE d.source='edessb' AND d.official_id=?""",(n,)).fetchone()
        if exists and oid!=exists['object_id']:
            raise ValueError('Номер вже прив’язаний до картки №'+str(exists['object_id']))
        if oid is not None:
            if type(oid) is not int or oid<1:raise ValueError('Некоректний номер картки')
            target=c.execute('SELECT * FROM objects WHERE id=? AND merged_into IS NULL',(oid,)).fetchone()
            if not target:raise LookupError('Картку не знайдено')
            if user['role']=='manager' and target['owner'] not in (None,user['id']):
                raise PermissionError('Картка іншого менеджера')
            if target['region'] and target['region']!=region:raise ValueError('Область не відповідає картці')
            title=target['title'] or row['title']
            address=target['address'] or row['address']
        else:
            title=str(body.get('title') or '').strip()
            address=str(body.get('address') or '').strip()
            if not title or not address:raise ValueError('Вкажіть звірені назву й адресу об’єкта')
        if not _official_detail_url(row['url']):raise ValueError('Не підтверджено джерело')
        key='permit:'+n
        if not exists:
            alias=c.execute("SELECT object_id FROM object_aliases WHERE source='edessb' AND official_id=?",(key,)).fetchone()
            same=c.execute("SELECT id FROM objects WHERE source='edessb' AND official_id=?",(key,)).fetchone()
            if (alias and alias[0]!=oid) or (same and same[0]!=oid):raise ValueError('Цей номер вже належить іншому об’єкту')
            payload=validate({'object_id':key,'document_id':n,'number':n,'title':title,'address':address,
                      'region':region,'url':row['url'],'type':'Ручна звірка ЄДЕССБ','participants':[]})
            stamp=now()
            if oid is None:
                oid=c.execute("""INSERT INTO objects(source,official_id,title,address,region,created,checked,changed,added_month)
                                 VALUES('edessb',?,?,?,?,?,?,?,?)""",
                              (key,title,address,region,stamp,stamp,stamp,today()[:7])).lastrowid
            else:
                c.execute("INSERT OR IGNORE INTO object_aliases VALUES('edessb',?,?)",(key,oid))
            h=digest(payload)
            doc=c.execute("""INSERT INTO documents(source,official_id,object_id,number,type,url,current_hash)
                            VALUES('edessb',?,?,?,?,?,?)""",(n,oid,n,payload['type'],row['url'],h)).lastrowid
            c.execute("INSERT INTO versions(document_id,hash,payload,received) VALUES(?,?,?,?)",
                      (doc,h,json.dumps(payload,ensure_ascii=False),stamp))
        if oid is not None:
            c.execute('UPDATE objects SET region=?,revision=revision+1 WHERE id=? AND (region IS NULL OR region=\'\')',(region,oid))
            audit(c,oid,user['id'],'manual-live-assignment',{}, {'number':n,'region':region})
            c.execute("INSERT OR IGNORE INTO fresh_documents VALUES('edessb',?,?)",(n,now()))
        c.execute("UPDATE live_sweep_issues SET state='resolved',object_id=?,stamped=? WHERE id=?",(oid,now(),ident))
    else:raise ValueError('Невідома дія')
    c.commit()
    return {'item':_issue_payload(c.execute('SELECT * FROM live_sweep_issues WHERE id=?',(ident,)).fetchone())}


# Proof-of-association and files checks for user-selected public procurements.
import json
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError

_EVIDENCE_TENDER = r'(?:UA-\d{4}-\d{2}-\d{2}-\d{6}-[a-z]|[a-f0-9]{32})'
_EVIDENCE_PROJECT = r'DREAM-UA-\d{6}-[A-Fa-f0-9]{8}'
_EVIDENCE_TYPES = {
    'Секційні ворота': r'секційн\w*\s+вор[оі]т\w*|вор[оі]т\w*\s+секційн\w*',
    'Ворота': r'\bвор(?:от\w*|іт)\b',
    'Перевантажувальні платформи': r'доклевелер\w*|dock[ -]?levell?er\w*|перевантажувальн\w*\s+платформ\w*|вирівнювальн\w*\s+платформ\w*',
    'Герметизатори прорізу': r'докшелтер\w*|dock[ -]?shelter\w*|герметизатор\w*\s+(?:проріз|проєм)\w*',
    'Огорожі': r'\b(?:паркан|огорож|огороджен)\w*\b',
}

def _evidence_load(url):
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    with build_opener(NoRedirect).open(Request(url,headers={'User-Agent':'Strider/1.0 (public construction evidence)'}),timeout=15) as f:
        raw=f.read(3*1024**2+1)
    if len(raw)>3*1024**2:raise ValueError('Публічне джерело завелике')
    return raw.decode('utf-8-sig')

def _evidence_norm(v):
    return re.sub(r'[^\w]+',' ',v.casefold()).strip()

def _evidence_html(raw):
    class Visible(HTMLParser):
        def __init__(self):super().__init__();self.rows=[];self.skip=0
        def handle_starttag(self,tag,attrs):
            if tag in ('script','style','nav','header','footer'):self.skip+=1
        def handle_endtag(self,tag):
            if tag in ('script','style','nav','header','footer') and self.skip:self.skip-=1
        def handle_data(self,s):
            if not self.skip and s.strip():self.rows.append(s.strip())
    p=Visible();p.feed(raw);p.close()
    return p.rows

def _evidence_fields(d, *, dream=False):
    """Document titles and contract specs metadata only; no named contacts."""
    groups=[]
    root_keys={'title','description','name','tenderID','identifier','projectId','publicId','address','location','locality','streetAddress'}
    doc_keys={'title','description'}
    def grab(o,keys):
        return [v for k,v in o.items() if k in keys and isinstance(v,str)] if isinstance(o,dict) else []
    def children(o,k):
        v=o.get(k,[])
        return v if isinstance(v,list) else [v] if isinstance(v,dict) else []
    root=grab(d,root_keys)
    groups.append(('Опис проєкту / закупівлі',root))
    primary=[*root]
    for item in children(d,'items'):
        if not isinstance(item,dict):continue
        texts=grab(item,root_keys)+grab(item.get('deliveryAddress'),root_keys)
        groups.append(('Позиція закупівлі',texts));primary+=texts
    for k in ('deliveryAddress','address','location'):
        primary+=grab(d.get(k),root_keys)
    for doc in children(d,'documents'):
        groups.append(('Назва / опис вкладення',grab(doc,doc_keys)))
    for section,label in (('awards','Рішення про закупівлю'),('contracts','Договір')):
        for node in children(d,section):
            if not isinstance(node,dict):continue
            groups.append((label,grab(node,doc_keys)))
            for doc in children(node,'documents'):
                groups.append((label+' · назва / опис вкладення',grab(doc,doc_keys)))
    return primary,groups

def _evidence_attachment_text(url,kind,loader=None):
    from xml.etree import ElementTree as ET
    from zipfile import ZipFile,BadZipFile
    from io import BytesIO
    p=urlsplit(url)
    if p.scheme!='https' or p.netloc!='public-docs.prozorro.gov.ua' or not re.fullmatch(r'/get/[a-f0-9]{32}',p.path) or p.fragment:
        raise ValueError('Не підтверджено джерело вкладення')
    if loader:raw=loader(url)
    else:
        class DocumentRedirect(HTTPRedirectHandler):
            def redirect_request(self,req,fp,code,msg,headers,newurl):
                from urllib.parse import parse_qsl
                dest=urlsplit(newurl)
                if (req.full_url!=url or dest.scheme!='https' or dest.netloc!='swift-prod.prozorro.gov.ua'
                    or dest.fragment or not re.fullmatch(r'/[a-f0-9]{8}/[a-f0-9]{4}/[a-f0-9]{4}/[a-f0-9]{2}/[a-f0-9]{2}/[a-f0-9]{12}',dest.path)
                    or dest.path.replace('/','')!=p.path.rsplit('/',1)[-1]
                    or sorted(k for k,_ in parse_qsl(dest.query))!=['temp_url_expires','temp_url_sig']):
                    raise ValueError('Вкладення перенаправлено на непідтверджене джерело')
                return super().redirect_request(req,fp,code,msg,headers,newurl)
        with build_opener(DocumentRedirect).open(Request(url,headers={'User-Agent':'Strider (public procurement evidence)'}),timeout=8) as response:
            raw=response.read(3*1024**2+1)
    if not isinstance(raw,bytes) or len(raw)>3*1024**2:raise ValueError('Файл завеликий')
    if kind=='txt':return raw.decode('utf-8-sig')[:500000]
    try:
        with ZipFile(BytesIO(raw)) as z:
            names=['word/document.xml'] if kind=='docx' else [
              x for x in z.namelist() if re.fullmatch(r'xl/(?:sharedStrings.xml|worksheets/sheet[0-9]+.xml)',x)][:12]
            chunks=[];total=0
            for name in names:
                if z.namelist().count(name)!=1:continue
                f=z.getinfo(name);total+=f.file_size
                if total>3*1024**2 or f.flag_bits&1:raise ValueError('Вкладення завелике або зашифроване')
                data=z.read(f)
                if b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():raise ValueError('Непідтримуваний XML')
                xml=ET.fromstring(data,parser=ET.XMLParser(encoding='utf-8'))
                if kind=='docx':
                    for paragraph in xml.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p'):
                        line=''.join(t.text or '' for t in paragraph.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t'))
                        if line:chunks.append(line)
                else:
                    for t in xml.iter():
                        if t.tag.rsplit('}',1)[-1]=='t' and t.text:chunks.append(t.text)
            return '\n'.join(chunks)[:500000]
    except (BadZipFile,ET.ParseError,KeyError) as e:raise ValueError('Не вдалося прочитати вкладення') from e

def _evidence_details(d, groups, result, fetch_files=False, file_loader=None):
    documents={};signed=[]
    awards={x.get('id'):x for x in d.get('awards',[]) if isinstance(x,dict) and x.get('id')}
    for contract in d.get('contracts',[]) or []:
        if not isinstance(contract,dict) or contract.get('status') not in ('active','terminated') or not contract.get('dateSigned'):continue
        suppliers=contract.get('suppliers') or awards.get(contract.get('awardID'),{}).get('suppliers') or []
        for s in suppliers:
            ident=s.get('identifier') or {} if isinstance(s,dict) else {}
            if not isinstance(ident,dict) or ident.get('scheme')!='UA-EDR' or not re.fullmatch(r'[0-9]{8}',str(ident.get('id',''))):continue
            signed.append({'name':str(s.get('name') or ident.get('legalName') or '')[:240],
                           'code':str(ident.get('id')),'date':str(contract['dateSigned'])[:10],
                           'number':str(contract.get('contractNumber') or contract.get('contractID') or '')[:120]})
    result['signed_contracts']=signed[:10]
    result['title']=str(d.get('title',''))[:400]
    result['tender_status']=str(d.get('status',''))[:70]
    entries=list(x for x in d.get('documents',[]) or [] if isinstance(x,dict))
    for contract in d.get('contracts',[]) or []:
        if isinstance(contract,dict):entries.extend(x for x in contract.get('documents',[]) or [] if isinstance(x,dict))
    for item in entries:
        url=item.get('url','');title=str(item.get('title',''))[:180]
        if not isinstance(url,str) or not title:continue
        p=urlsplit(url)
        if p.scheme!='https' or p.netloc!='public-docs.prozorro.gov.ua' or not re.fullmatch(r'/get/[a-f0-9]{32}',p.path) or p.fragment:continue
        if item.get('documentType') not in ('technicalSpecifications','biddingDocuments','contractProforma','contractSigned','contractAnnexe') and not re.search(r'договір|кошторис|відомість|специфікац|технічн',title,re.I):continue
        documents.setdefault(url,{'title':title,'url':url,'format':title.rsplit('.',1)[-1].lower()})
    result['documents']=list(documents.values())[:16]
    if not fetch_files:return
    extracted=0;skipped=0
    for item in result['documents']:
        if item['format'] not in ('docx','xlsx','txt') or extracted>=3:
            skipped+=1;continue
        try:
            document=_evidence_attachment_text(item['url'],item['format'],file_loader)
            if not document.strip():raise ValueError('Файл не має доступного тексту')
            groups.append(('Вміст: '+item['title'],document.splitlines()[:20000]))
            item['read']=True;extracted+=1
        except (OSError,ValueError,UnicodeError,RuntimeError):skipped+=1
    result['limitations']=['Перевірено опис, позиції, договори та метадані вкладень. '+(f'Прочитано файлів: {extracted}. ' if extracted else '')+
                           (f'Не прочитано файлів: {skipped} (зокрема PDF, XLS або скани). Відсутність згадки не означає, що обладнання не потрібне.' if skipped else '')]



def inspect_evidence(url, *, title, address, references=(), loader=None, file_loader=None):
    """Return a match decision and evidence excerpts; never mutate an object."""
    if not isinstance(url,str) or len(url)>350 or re.search(r'[\s\\]',url):raise ValueError('Некоректне посилання')
    p=urlsplit(url)
    if p.scheme!='https' or p.query or p.fragment:raise ValueError('Очікується публічне HTTPS-посилання без параметрів')
    pm=re.fullmatch(rf'/(?:uk/)?tender/({_EVIDENCE_TENDER})/?',p.path,re.I)
    dm=re.fullmatch(rf'/(?:ua/|en/)?(application|pip|project|object)/({_EVIDENCE_PROJECT})/?',p.path,re.I)
    if p.netloc in ('prozorro.gov.ua','www.prozorro.gov.ua') and pm:
        source='Prozorro'; remote='https://prozorro.gov.ua/tender/'+pm[1]
        if re.fullmatch('[a-fA-F0-9]{32}',pm[1]):remote='https://public-api.prozorro.gov.ua/api/2.5/tenders/'+pm[1].lower()
    elif p.netloc in ('dream.gov.ua','www.dream.gov.ua') and dm:
        source='DREAM'; remote='https://dream.gov.ua'+p.path
    else:raise ValueError('Підтримуються лише прямі публічні картки Prozorro та DREAM')
    d=None
    result={'source':source,'url':url,'matched':False,'match_basis':None,'mentions':[],'limitations':[]}
    try:
        raw=(loader or _evidence_load)(remote)
    except (HTTPError,URLError,TimeoutError,OSError,UnicodeError,ValueError) as exc:
        result['limitations']=['Публічне джерело недоступне'+(f' (HTTP {exc.code})' if isinstance(exc,HTTPError) else '')]
        return result
    if not isinstance(raw,str) or len(raw)>3*1024**2:raise ValueError('Некоректна відповідь джерела')
    if '/api/2.5/tenders/' in remote:
        try:
            d=json.loads(raw)['data']
            if not isinstance(d,dict) or str(d.get('id','')).lower()!=pm[1].lower():raise ValueError()
            primary,groups=_evidence_fields(d)
            result['tender_id']=d.get('tenderID')
        except (ValueError,KeyError,TypeError):
            result['limitations']=['Не підтверджено структуру або ID відкритого запису Prozorro'];return result
        result['limitations']=['Перевірено опис, позиції та метадані тендера, договорів і вкладень. Файли ТЗ та кошторису не відкривалися.']
    else:
        primary=_evidence_html(raw);groups=[('Текст публічної сторінки',primary)]
        result['limitations']=['Перевірено лише доступний текст публічної сторінки. Файли та дані, які завантажує JavaScript, не аналізувалися.']
    normalized=_evidence_norm(' '.join(primary))
    for ref in references:
        if isinstance(ref,str) and re.fullmatch(rf'(?:{_EVIDENCE_TENDER}|{_EVIDENCE_PROJECT}|[А-ЯІЇЄҐ]{{2}}\d{{12}})',ref.strip(),re.I):
            r=_evidence_norm(ref)
            if re.search(r'\b'+re.escape(r)+r'\b',normalized):
                result['match_basis']='Точне посилання: '+ref.strip();break
    if not result['match_basis']:
        # Require a street + exact building number plus shared distinctive title terms.
        addr=_evidence_norm(address or '')
        street=re.search(r'\b(?:вул|вулиця|проспект|просп|провулок|пров|бульвар|бул)\s+([а-яіїєґ ]+?)\s+(\d+[а-яіїєґ]?)\b',addr)
        significant={w[:6] for w in _evidence_norm(title or '').split() if len(w)>=6 and not w.startswith(('будівн','реконс','капіт','ремонт','нового','зовніш','геомет'))}
        found={w[:6] for w in normalized.split() if len(w)>=6}
        if street:
            words=street[1].split()
            pattern=r'\b'+r'\s+'.join(re.escape(w[:max(4,len(w)-2)])+r'[а-яіїєґ]*' for w in words)+r'\s+'+re.escape(street[2])+r'\b'
            other=addr[:street.start()]+addr[street.end():]
            place={('льв' if w.startswith(('львів','львов')) else w[:4]) for w in other.split() if len(w)>=4 and not w.startswith(('буд','будин','номер'))}
            if place and re.search(pattern,normalized) and any(('льв' if w.startswith(('львів','львов')) else w[:4]) in place for w in normalized.split()) and len(significant & found)>=2:
                result['match_basis']='Вулиця, номер, населений пункт і ключові слова назви збігаються'
    if not result['match_basis']:
        result['limitations'].append('Зв’язок із цією забудовою не підтверджено. Згадки не зараховано.')
        return result
    result['matched']=True
    if d is not None:_evidence_details(d,groups,result,fetch_files=(loader is None or file_loader is not None),file_loader=file_loader)
    seen=set()
    for label,rows in groups:
        for row in rows:
            for category,regex in _EVIDENCE_TYPES.items():
                match=re.search(regex,row,re.I)
                if not match:continue
                excerpt=re.sub(r'\s+',' ',row[max(0,match.start()-70):match.end()+96]).strip()
                excerpt=_MAIL.sub('[пошта прихована]',excerpt)
                excerpt=re.sub(r'(?<![0-9])(?:\+?38[ -]*)?\(?0[0-9]{2}\)?[ .-]*[0-9]{3}[ .-]*[0-9]{2}[ .-]*[0-9]{2}(?![0-9])','[номер приховано]',excerpt)
                if (category,excerpt) in seen:continue
                seen.add((category,excerpt))
                result['mentions'].append({'category':category,'excerpt':excerpt,'section':label})
                if len(result['mentions'])>=30:return result
    return result
