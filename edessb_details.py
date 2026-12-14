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
from core import now,today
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

def sweep_status(c):
    sweep_schema(c)
    r=c.execute('SELECT * FROM live_sweeps ORDER BY id DESC LIMIT 1').fetchone()
    if r:
        active=dict(r)
        active['regions']=json.loads(r['regions'])
        active['areas']=[dict(a) for a in c.execute(
            'SELECT region,state,day,page,repeats,new,known,other,unresolved FROM live_sweep_areas WHERE sweep=? ORDER BY seq',(r['id'],))]
    else:active=None
    last=c.execute("SELECT id,first,last,completed,report_id FROM live_sweeps WHERE full=1 AND state='done' ORDER BY id DESC LIMIT 1").fetchone()
    anchor=c.execute('SELECT started FROM live_schedule_anchor WHERE id=1').fetchone()
    basis=last['completed'] if last else anchor[0] if anchor else None
    due=(dt.datetime.fromisoformat(basis)+dt.timedelta(days=30)).isoformat() if basis else None
    return {'job':active,'last_full':dict(last) if last else None,'due':due,'today':today()}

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
            c.execute("UPDATE live_sweeps SET state='queued',error=NULL,retry_after=NULL,stamped=? WHERE id=?",(now(),current['id']))
        c.commit()
        return sweep_status(c)
    dt_last=dt.date.fromisoformat(last or today())
    if first:
        dt_first=dt.date.fromisoformat(first)
    else:
        # A later automatic catch-up does not silently discard days when the PC was off.
        prior=c.execute("SELECT last FROM live_sweeps WHERE full=1 AND state='done' ORDER BY id DESC LIMIT 1").fetchone()
        dt_first=dt_last-dt.timedelta(days=29)
        if prior:dt_first=min(dt_first,dt.date.fromisoformat(prior['last']))
        else:
            archive=c.execute("SELECT n.period FROM national_reports n JOIN registry_runs r ON r.id=n.run_id WHERE r.kind='archive' ORDER BY n.completed DESC LIMIT 1").fetchone()
            if archive and archive['period']:
                period=json.loads(archive['period'])
                if isinstance(period,dict) and period.get('to'):
                    dt_first=min(dt_first,dt.date.fromisoformat(period['to'])+dt.timedelta(days=1))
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

def sweep_tick(c,loader=None):
    # Consume cached matches, day transitions and completed regions without delay.
    # At most one network request per worker cycle, even when many items match.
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
        if not progressed or did_fetch:break
    return did_work

def _sweep_step(c,loader):
    from core import ingest,digest
    sweep_schema(c)
    r=c.execute("""SELECT * FROM live_sweeps WHERE state IN ('queued','running')
                  OR (state='paused' AND retry_after<=?) ORDER BY id LIMIT 1""",(now(),)).fetchone()
    if not r:return False
    area=c.execute("""SELECT * FROM live_sweep_areas WHERE sweep=? AND state IN ('queued','running') ORDER BY seq LIMIT 1""",(r['id'],)).fetchone()
    if not area:
        c.execute("UPDATE live_sweeps SET state='report',stamped=?,error=NULL,retry_after=NULL WHERE id=?",(now(),r['id']));c.commit()
        return True
    def store(**fields):
        if fields:c.execute('UPDATE live_sweep_areas SET '+','.join(k+'=?' for k in fields)+' WHERE sweep=? AND region=?',
                            (*fields.values(),r['id'],area['region']))
        c.execute("UPDATE live_sweeps SET state='running',stamped=?,error=NULL,retry_after=NULL WHERE id=?",(now(),r['id']))
        c.commit()
    load=loader or (lambda url:open_public(url,{'e-construction.gov.ua'}))
    def advance():
        if area['next_page']:
            store(page=area['page']+1,listing=None,offset=0,next_page=0,state='running')
        else:
            previous=(dt.date.fromisoformat(area['day'])-dt.timedelta(days=1)).isoformat()
            store(day=previous if previous>=r['first'] else area['day'],page=1,listing=None,fingerprint=None,
                  offset=0,next_page=0,state='running' if previous>=r['first'] else 'exhausted')
    try:
        if area['listing'] is None:
            page,nxt=parse_live_list(load(oblast_url(area['region'],area['day'],area['page'])))
            fp=digest(page)
            if page and fp==area['fingerprint']:raise ValueError('Портал повторив сторінку; повноту не підтверджено')
            store(listing=json.dumps(page),fingerprint=fp,next_page=int(nxt),offset=0,state='running')
            return True
        page=json.loads(area['listing'])
        if area['offset']>=len(page):
            advance();return True
        number,url=page[area['offset']]
        same=c.execute('SELECT 1 FROM live_sweep_seen WHERE sweep=? AND region=? AND number=?',(r['id'],area['region'],number)).fetchone()
        if same:
            # A listing pagination repeat is not a second known document.
            store(offset=area['offset']+1);return True
        local=c.execute("""SELECT o.region,d.issued,(SELECT min(received) FROM versions WHERE document_id=d.id) AS known_since FROM documents d JOIN objects o ON o.id=d.object_id
                           WHERE d.source='edessb' AND d.official_id=?""",(number,)).fetchone()
        added=0
        if local:
            # Only same-area, same-day records already present before this sweep count.
            outcome=('known' if local['region']==area['region'] and local['issued']==area['day']
                     and local['known_since'] and local['known_since']<r['requested'] else 'other')
        else:
            # A nonmatching or unparseable detail must break the streak.
            markup=load(url)
            try:row=parse_live_permit(number,url,markup,area['day'],area['day'])
            except ValueError:row=None;outcome='unresolved'
            else:outcome='other'
            if row and not row['region']:outcome='unresolved'
            elif row and row['region']==area['region']:
                stats=ingest(c,'edessb',[row],period='Публічна картка · область')
                if stats['objects'] or stats['versions']:
                    added=1;outcome='new'
                c.execute("INSERT OR IGNORE INTO fresh_documents VALUES('edessb',?,?)",(number,now()))
        c.execute('INSERT INTO live_sweep_seen VALUES(?,?,?,?)',(r['id'],area['region'],number,outcome))
        streak=area['repeats']+1 if outcome=='known' else 0
        stop=(streak>=REGION_REPEAT_STOP and not r['exhaustive'])
        store(offset=area['offset']+1,repeats=streak,new=area['new']+added,known=area['known']+int(outcome=='known'),
              other=area['other']+int(outcome=='other'),unresolved=area['unresolved']+int(outcome=='unresolved'),
              state='overlap' if stop else 'running')
    except (OSError,ValueError) as e:
        c.rollback()
        stamp=now()
        delay=3600 if isinstance(e,HTTPError) and e.code in (403,429,503) else 900
        # A blocked/changed source is not evidence of coverage.
        retry=_after(stamp,delay) if isinstance(e,OSError) else None
        c.execute("UPDATE live_sweeps SET state='paused',stamped=?,error=?,retry_after=? WHERE id=?",
          (stamp,f'ЄДЕССБ: HTTP {e.code}' if isinstance(e,HTTPError) else str(e)[:180],retry,r['id']))
        c.commit()
    return True
