"""Look up an exact permit and parse only its public participant tables."""
import re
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

def extract(number,markup,participants):
    p=Tables();p.feed(markup)
    if number not in {text(h) for h in p.h}:raise ValueError('Портал повернув картку іншого документа')
    def key(s):return text(s).casefold().translate(str.maketrans('«»“”','""""'))
    by_name={key(x['name']):x for x in participants if x['role']=='Замовник' and x['code']}
    rows=[];people=[]
    for row in p.tables['applicants_info']:
        if len(row)<2 or not row[0] or row[0]=='Назва':continue
        name,contact=row[:2];m=by_name.get(key(name))
        # Portal exposes phones for legal entities; never use private individual rows.
        if not m:continue
        phones=[]
        for phone in re.findall(r'(?:\+?38[\s.-]*)?\(?0[0-9]{2}\)?[\s.-]*[0-9]{3}[\s.-]*[0-9]{2}[\s.-]*[0-9]{2}',contact):
            d=re.sub(r'\D','',phone)
            if len(d)==10:d='38'+d
            if len(d)==12:phones.append('+'+d)
        mails=re.findall(r'[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}',contact,flags=re.I)
        rows.append({'name':name,'code':m['code'],'role':'Замовник','phones':list(dict.fromkeys(phones)),'emails':list(dict.fromkeys(mails))})
    for row in p.tables['general_contractor']:
        if len(row)<3:continue
        m=re.fullmatch(r'(.+?)\s*\(([0-9]{8})\)',row[2])
        if m:rows.append({'name':m[1],'code':m[2],'role':'Генпідрядник','phones':[],'emails':[]})
    for row in p.tables['responsible_for_work']:
        if len(row)>=2 and row[0] and row[1] and row[0]!='Посада' and 'персональн' not in row[1].lower():
            people.append({'name':row[1],'role':row[0]})
    return {'companies':rows,'people':people}

def fetch(number,participants):
    class Redirect(HTTPRedirectHandler):
        def redirect_request(self,req,fp,code,msg,headers,newurl):
            p=urlsplit(newurl)
            if p.scheme!='https' or p.netloc!='e-construction.gov.ua':raise ValueError('Неочікуване перенаправлення реєстру')
            return super().redirect_request(req,fp,code,msg,headers,newurl)
    opener=build_opener(Redirect)
    def page(url):
        with opener.open(Request(url,headers={'User-Agent':'Strider/0.3.4 (public permit lookup)'}),timeout=20) as r:
            raw=r.read(3*1024**2+1)
            if len(raw)>3*1024**2:raise ValueError('Відповідь порталу завелика')
            return raw.decode('utf-8')
    url=search_url(number)
    x=Links(number);x.feed(page(url))
    if not x.single:raise ValueError('Портал не повернув однозначну публічну картку')
    return extract(number,page(x.single),participants)|{'url':x.single}


# Persistent, rate-limited business contact discovery.
import datetime as dt
from urllib.error import HTTPError
from core import now
from edessb import REGIONS

ROLES = ('Замовник', 'Забудовник', 'Підрядник', 'Генпідрядник', 'Генпідрядник за документом')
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
             AND EXISTS(SELECT 1 FROM participants p JOIN versions v ON v.id=p.version_id
                WHERE p.document_id=d.id AND v.hash=d.current_hash AND p.company_id IS NOT NULL
                AND p.role IN ('Замовник','Забудовник','Підрядник','Генпідрядник','Генпідрядник за документом'))
             ON CONFLICT(number) DO UPDATE SET document_id=excluded.document_id,version=excluded.version,
                state='queued',due=excluded.due,attempts=0,phones=0,error=NULL
             WHERE regional_lookups.version<>excluded.version AND regional_lookups.state<>'running'
                   AND regional_lookups.document_id=excluded.document_id""",(now(),*regions))
    c.commit()
    return regional_status(c,regions)


def _pause(c, stamp):
    c.execute('INSERT INTO regional_lookup_clock VALUES(1,?) ON CONFLICT(id) DO UPDATE SET due=max(due,excluded.due)',(stamp,))


def regional_tick(c):
    """Call serially under the worker lock; processes at most one permit."""
    _init(c)
    stamp=now()
    with c:
        c.execute("UPDATE regional_lookups SET state='queued' WHERE state='running' AND due<=?",(stamp,))
        if c.execute('SELECT 1 FROM regional_lookup_clock WHERE due>?',(stamp,)).fetchone():
            return False
        job=c.execute("""SELECT j.* FROM regional_lookups j JOIN documents d ON d.id=j.document_id
            JOIN objects o ON o.id=d.object_id WHERE j.state='queued' AND j.due<=?
            AND o.merged_into IS NULL AND o.archived=0 ORDER BY o.priority DESC,j.due,j.number LIMIT 1""",(stamp,)).fetchone()
        if not job:return False
        c.execute("UPDATE regional_lookups SET state='running',due=?,attempts=attempts+1 WHERE number=?",(_after(stamp,120),job['number']))
    current="""SELECT DISTINCT p.name,p.role,co.code,co.id FROM participants p JOIN companies co ON co.id=p.company_id
              JOIN versions v ON v.id=p.version_id JOIN documents d ON d.id=p.document_id
              WHERE p.document_id=? AND v.hash=d.current_hash"""
    parties=[dict(r) for r in c.execute(current,(job['document_id'],)) if r['role'] in ROLES and CODE.fullmatch(r['code'] or '')]
    if not parties:
        with c:
            c.execute("UPDATE regional_lookups SET state='no_phone',due=?,error=NULL WHERE number=?",(stamp,job['number']))
        return True
    known={p['code']:p['id'] for p in parties}
    state,error,delay,phones='no_phone',None,MIN_SECONDS,set()
    try:
        result=fetch(job['number'],parties)
        url=urlsplit(result['url'])
        if url.scheme!='https' or url.netloc!='e-construction.gov.ua' or not DETAIL.fullmatch(url.path) or url.query:
            raise ValueError('Не підтверджено адресу картки')
        for company in result['companies']:
            company_id=known.get(company.get('code'))
            if company_id is not None and company.get('role') in ROLES:
                for phone in company.get('phones',()):
                    if PHONE.fullmatch(phone):phones.add((company_id,phone))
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
        for company_id,phone in sorted(phones):
            c.execute("""INSERT OR IGNORE INTO contacts(company_id,kind,value,url,checked,state)
                       VALUES(?,'phone',?,?,?,'Публічний контакт з картки ЄДЕССБ')""",
                      (company_id,phone,result['url'],finished))
        _pause(c,_after(finished,delay))
        c.execute('UPDATE regional_lookups SET state=?,due=?,phones=?,error=? WHERE number=?',
                  (state,_after(finished,delay if state=='queued' else 0),len(phones),error,job['number']))
    return True


def requeue_requested(c):
    _init(c)
    regions=[r[0] for r in c.execute("SELECT region FROM regional_requested")]
    enqueue_regions(c,regions)
