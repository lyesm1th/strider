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
