"""Windows DPAPI credential storage. No plaintext credentials in config, argv or logs."""
import ctypes
import json
import os
import tempfile
from pathlib import Path


def _transform(data: bytes, decrypt: bool) -> bytes:
    if os.name != 'nt':
        raise RuntimeError('Захищене сховище DPAPI доступне лише у Windows.')
    from ctypes import wintypes
    class DATA_BLOB(ctypes.Structure):
        _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_ubyte))]
    buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    src = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))
    dst = DATA_BLOB()
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    if decrypt:
        fn = crypt.CryptUnprotectData
        fn.argtypes = [ctypes.POINTER(DATA_BLOB), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
        fn.restype = wintypes.BOOL
        ok = fn(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst))
    else:
        fn = crypt.CryptProtectData
        fn.argtypes = [ctypes.POINTER(DATA_BLOB), wintypes.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DATA_BLOB)]
        fn.restype = wintypes.BOOL
        ok = fn(ctypes.byref(src), 'Strider R2', None, None, None, 1, ctypes.byref(dst))
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(dst.pbData, dst.cbData)
    finally:
        kernel.LocalFree(ctypes.cast(dst.pbData, ctypes.c_void_p))
        ctypes.memset(buf, 0, len(data))


def credential_path(root):
    return Path(root) / 'config' / 'r2.credentials.dpapi'


def save(root, access_key, secret_key):
    if not access_key or not secret_key:
        raise ValueError('Обидва ключі R2 обов’язкові.')
    raw = json.dumps({'access_key': access_key, 'secret_key': secret_key}).encode('utf-8')
    encrypted = _transform(raw, False)
    path = credential_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.r2-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(encrypted)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def load(root):
    path = credential_path(root)
    if not path.exists():
        return None
    values = json.loads(_transform(path.read_bytes(), True))
    return values['access_key'], values['secret_key']


def save_github(root, token):
    path=Path(root)/'config'/'github.credentials.dpapi'
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.gh-')
    try:
        with os.fdopen(fd,'wb') as f: f.write(_transform(token.encode(),False))
        os.replace(tmp,path)
    finally: Path(tmp).unlink(missing_ok=True)

def load_github(root):
    path=Path(root)/'config'/'github.credentials.dpapi'
    return _transform(path.read_bytes(),True).decode() if path.exists() else None


class BitrixFailure(RuntimeError):
    """Sanitized integration failure. Never str/repr underlying URL exceptions."""
    def __init__(self, message, *, uncertain=False):
        super().__init__(message)
        self.uncertain = uncertain


class BitrixTransport:
    """Minimal HTTPS webhook transport; caller owns confirmation and write reconciliation."""
    MAX_FILES = 3
    MAX_FILE = 2 * 1024**2
    MAX_PAGES = 20
    TIMEOUT = 20
    _HOSTS = ('bitrix24.com', 'bitrix24.eu', 'bitrix24.ua', 'bitrix24.de', 'bitrix24.pl', 'bitrix24.fr',
              'bitrix24.es', 'bitrix24.it', 'bitrix24.com.br', 'bitrix24.mx', 'bitrix24.in', 'bitrix24.uk')
    _METHODS = {'crm.lead.fields','crm.lead.get','crm.lead.list','crm.lead.add','crm.duplicate.findbycomm',
                'crm.timeline.comment.add','crm.timeline.comment.list','crm.requisite.list','crm.company.get'}
    _WRITE = {'crm.lead.add','crm.timeline.comment.add'}

    def __init__(self, webhook, key_field, *, opener=None):
        import re
        from urllib.parse import urlsplit
        from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler

        class NoRedirect(HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None

        try:
            url=urlsplit(webhook)
            valid_host=any(re.fullmatch(r'[a-z0-9][a-z0-9-]{0,62}\.'+re.escape(suffix),url.netloc) for suffix in self._HOSTS)
            valid_path=re.fullmatch(r'/rest/[1-9][0-9]{0,17}/[A-Za-z0-9_-]{8,128}/?',url.path)
            if not (url.scheme=='https' and valid_host and valid_path and not url.query and not url.fragment):
                raise ValueError()
        except (ValueError,TypeError,AttributeError):
            raise ValueError('Потрібна HTTPS-адреса вхідного вебхука хмарного Bitrix24.') from None
        if not isinstance(key_field,str) or not re.fullmatch(r'UF_CRM_[A-Z0-9_]{1,55}',key_field):
            raise ValueError('Потрібен код окремого поля ліда UF_CRM_…')
        self._webhook='https://'+url.netloc+url.path.rstrip('/')+'/'
        self.key_field=key_field
        self._opener=opener or build_opener(ProxyHandler({}),NoRedirect())

    @classmethod
    def caps(cls):
        return {'max_files':cls.MAX_FILES,'max_file_bytes':cls.MAX_FILE,'max_total_file_bytes':cls.MAX_FILES*cls.MAX_FILE,
                'timeout_seconds':cls.TIMEOUT,'max_pages':cls.MAX_PAGES,'duplicate_limit_per_value':20}

    @staticmethod
    def _id(value):
        import re
        if isinstance(value,bool) or not re.fullmatch(r'[1-9][0-9]{0,17}',str(value)):
            raise ValueError('Некоректний ID Bitrix24.')
        return int(value)

    @staticmethod
    def _key(value):
        import re
        if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}',value):
            raise ValueError('Некоректний зовнішній ключ.')
        return value

    def _request(self, method, params):
        from urllib.request import Request
        from urllib.error import HTTPError
        if method not in self._METHODS:
            raise ValueError('Непідтримувана операція Bitrix24.')
        write=method in self._WRITE
        url=self._webhook+method+'.json'
        req=Request(url,data=json.dumps(params,ensure_ascii=False).encode(),headers={
            'Content-Type':'application/json','Accept':'application/json','User-Agent':'Strider/CRM'},method='POST')
        try:
            with self._opener.open(req,timeout=self.TIMEOUT) as response:
                raw=response.read(8*1024**2+1)
            if len(raw)>8*1024**2:raise ValueError()
            data=json.loads(raw)
        except HTTPError as e:
            code=e.code
            e.close()
            # Do not follow redirects or leak upstream response messages, URL or token.
            safe={401:'Bitrix24 не прийняв облікові дані.',403:'Немає доступу до методу Bitrix24.',
                  429:'Bitrix24 обмежив частоту запитів.'}.get(code,'Запит Bitrix24 не підтверджено.')
            raise BitrixFailure(safe,uncertain=write and code not in (401,403,429)) from None
        except (OSError,ValueError,UnicodeError,TypeError):
            raise BitrixFailure('Відповідь Bitrix24 не підтверджено.',uncertain=write) from None
        if not isinstance(data,dict) or 'result' not in data or data.get('error'):
            raise BitrixFailure('Bitrix24 не підтвердив операцію.',uncertain=write)
        return data

    def _pages(self,method,params):
        starts={0}
        start=0
        for _ in range(self.MAX_PAGES):
            data=self._request(method,dict(params,start=start))
            if not isinstance(data['result'],list):
                raise BitrixFailure('Неповна відповідь списку Bitrix24.')
            yield from data['result']
            cursor=data.get('next')
            if cursor is None:return
            try:start=self._id(cursor)
            except ValueError:raise BitrixFailure('Невірне продовження списку Bitrix24.') from None
            if start in starts:break
            starts.add(start)
        raise BitrixFailure('Bitrix24 не повернув повний список; потрібна ручна звірка.')

    def company_by_edrpou(self, code):
        import re
        if not isinstance(code,str) or not re.fullmatch(r'(?!0{8})[0-9]{8}',code):
            raise ValueError('Некоректний ЄДРПОУ.')
        raw=self._request('crm.requisite.list',{'filter':{'=ENTITY_TYPE_ID':4,'=RQ_EDRPOU':code},
            'select':['ENTITY_TYPE_ID','ENTITY_ID','RQ_EDRPOU']})
        rows=raw['result']
        if not isinstance(rows,list):
            raise BitrixFailure('Bitrix24 не підтвердив пошук за ЄДРПОУ.')
        ids=set()
        for r in rows:
            if not isinstance(r,dict) or str(r.get('RQ_EDRPOU','')).strip()!=code or str(r.get('ENTITY_TYPE_ID'))!='4':
                raise BitrixFailure('Bitrix24 повернув неперевірений результат.')
            ids.add(self._id(r.get('ENTITY_ID')))
        if (raw.get('next') is not None or len(ids)>1):return {'state':'ambiguous'}
        if not ids:return {'state':'missing'}
        company=ids.pop()
        row=self._request('crm.company.get',{'id':company})['result']
        if not isinstance(row,dict) or self._id(row.get('ID'))!=company:
            raise BitrixFailure('Bitrix24 не підтвердив компанію.')
        channels={}
        for k in ('PHONE','EMAIL'):
            values=[]
            for r in (row.get(k) or [])[:30]:
                if not isinstance(r,dict) or r.get('VALUE_TYPE')!='WORK':continue
                v=str(r.get('VALUE','')).strip()
                valid=re.fullmatch(r'[+0-9() .-]{7,28}',v) if k=='PHONE' else re.fullmatch(r'[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+',v)
                if valid and v not in values:values.append(v[:160])
            channels[k.lower()]=values[:5]
        responsible=str(row.get('ASSIGNED_BY_ID',''))
        return {'state':'found','id':company,'name':str(row.get('TITLE',''))[:240],
                'assigned':int(responsible) if re.fullmatch(r'[1-9][0-9]{0,17}',responsible) else None,**channels}

    def preflight(self):
        schema=self._request('crm.lead.fields',{})['result']
        field=schema.get(self.key_field) if isinstance(schema,dict) else None
        if not isinstance(field,dict) or field.get('type')!='string' or field.get('isReadOnly') is not False or field.get('isMultiple') is not False:
            raise BitrixFailure('Поле ключа недоступне або не є одиночним текстовим полем для запису.')
        self.find_key('strider:connection-probe')
        return {'key_field':self.key_field,'lead_read':True,'visibility':'configured_user_only','write_verified':False,'caps':self.caps()}

    def find_key(self,key):
        key=self._key(key)
        matches=[]
        for row in self._pages('crm.lead.list',{'filter':{'='+self.key_field:key},'select':['ID',self.key_field]}):
            if not isinstance(row,dict) or self.key_field not in row or 'ID' not in row:
                raise BitrixFailure('Bitrix24 не показує поле зовнішнього ключа.')
            if row[self.key_field]==key:matches.append(self._id(row['ID']))
            else:raise BitrixFailure('Bitrix24 не підтвердив точну відповідність ключа.')
        return sorted(set(matches))

    def lead_summary(self, lead_id):
        lead_id=self._id(lead_id)
        row=self._request('crm.lead.get',{'id':lead_id})['result']
        if not isinstance(row,dict) or self._id(row.get('ID'))!=lead_id:
            raise BitrixFailure('Картку ліда не підтверджено.')
        return {'id':lead_id,'title':str(row.get('TITLE') or '')[:300]}

    def candidates(self,phone=None,email=None):
        import re
        vals={}
        if phone:
            normalized=re.sub(r'[\s().-]','',phone)
            if not re.fullmatch(r'\+?[0-9]{7,15}',normalized):raise ValueError('Некоректний номер телефону.')
            vals['PHONE']=normalized
        if email:
            email=email.strip()
            if len(email)>254 or not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',email):raise ValueError('Некоректний email.')
            vals['EMAIL']=email
        output={k:set() for k in ('LEAD','CONTACT','COMPANY')}
        for kind,value in vals.items():
            result=self._request('crm.duplicate.findbycomm',{'type':kind,'values':[value]})['result']
            if result==[]:result={}
            if not isinstance(result,dict) or any(k not in output for k in result):
                raise BitrixFailure('Bitrix24 не підтвердив пошук дублікатів.')
            if any(not isinstance(v,list) for v in result.values()) or sum(map(len,result.values()))>=20:
                raise BitrixFailure('Забагато збігів у Bitrix24; потрібна ручна звірка.')
            for k,rows in result.items():output[k].update(self._id(x) for x in rows)
        return {k:sorted(v) for k,v in output.items()}

    def _write_id(self,method,params):
        result=self._request(method,params)['result']
        try:return self._id(result)
        except ValueError:raise BitrixFailure('Bitrix24 не повернув ID; перевірте результат перед повтором.',uncertain=True) from None

    def create(self,fields,key):
        if not isinstance(fields,dict) or not str(fields.get('TITLE','')).strip() or self.key_field in fields:
            raise ValueError('Потрібен заголовок ліда; зовнішній ключ задає Strider.')
        allowed={'TITLE','NAME','LAST_NAME','COMPANY_TITLE','COMMENTS','ADDRESS','ADDRESS_CITY','ADDRESS_REGION',
                 'ADDRESS_COUNTRY','PHONE','EMAIL','OPENED','SOURCE_ID','ASSIGNED_BY_ID','STATUS_ID'}
        if set(fields)-allowed:raise ValueError('Непідтримувані поля ліда.')
        return self._write_id('crm.lead.add',{'fields':dict(fields,**{self.key_field:self._key(key)})})

    def attach(self,lead_id,text,files,receipt_marker):
        import re,base64
        marker=self._key(receipt_marker)
        if not isinstance(text,str) or len(text)>10000 or marker in text.splitlines():
            raise ValueError('Невірний текст примітки.')
        files=list(files)
        if len(files)>self.MAX_FILES:raise ValueError('До трьох вибраних фото.')
        encoded=[]
        for name,blob in files:
            if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}\.(?:jpg|jpeg)',name,re.I):
                raise ValueError('Потрібна безпечна назва JPEG.')
            if not isinstance(blob,bytes) or not (4<=len(blob)<=self.MAX_FILE and blob[:2]==b'\xff\xd8' and blob[-2:]==b'\xff\xd9'):
                raise ValueError('Потрібне фото JPEG до 2 МіБ.')
            encoded.append([name,base64.b64encode(blob).decode('ascii')])
        fields={'ENTITY_ID':self._id(lead_id),'ENTITY_TYPE':'lead','COMMENT':text+'\n\n'+marker}
        if encoded:fields['FILES']=encoded
        return self._write_id('crm.timeline.comment.add',{'fields':fields})

    def lookup_receipt(self,lead_id,marker):
        lead_id=self._id(lead_id)
        marker=self._key(marker)
        matches=[]
        for row in self._pages('crm.timeline.comment.list',{
            'filter':{'ENTITY_ID':lead_id,'ENTITY_TYPE':'lead'},'select':['ID','ENTITY_ID','ENTITY_TYPE','COMMENT']}):
            if not isinstance(row,dict) or self._id(row.get('ENTITY_ID'))!=lead_id or row.get('ENTITY_TYPE')!='lead' or not isinstance(row.get('COMMENT'),str):
                raise BitrixFailure('Bitrix24 не показує повний журнал ліда.')
            if marker in row['COMMENT'].splitlines():matches.append(self._id(row['ID']))
        return sorted(set(matches))


def save_bitrix(root, endpoint, key_field):
    # Validate URL without making any network request.
    BitrixTransport(endpoint,key_field)
    path=Path(root)/'config'/'bitrix.credentials.dpapi'
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.bitrix-')
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(_transform(endpoint.encode(),False));f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def load_bitrix(root):
    path=Path(root)/'config'/'bitrix.credentials.dpapi'
    return _transform(path.read_bytes(),True).decode() if path.is_file() else None


class FakeBitrixTransport:
    """In-process rehearsal only; never opens a connection."""
    def __init__(self):
        import threading
        self.lock=threading.RLock()
        self.leads={}
        self.notes={}
        self.create_calls=0
        self.attach_calls=0

    def company_by_edrpou(self, code):
        return {'state':'missing'}

    def preflight(self):return {'lead_read':True,'write_verified':False,'fixture':True,'caps':BitrixTransport.caps()}

    def find_key(self,key):
        with self.lock:return [i for i,row in self.leads.items() if row[0]==key]

    def candidates(self,phone=None,email=None):
        with self.lock:
            ids=[i for i,(_,f) in self.leads.items() if any(x['VALUE']==phone for x in f.get('PHONE',[])) or any(x['VALUE']==email for x in f.get('EMAIL',[]))]
            return {'LEAD':ids,'CONTACT':[],'COMPANY':[]}

    def lead_summary(self,i):
        with self.lock:
            if i not in self.leads:raise BitrixFailure('Тестову картку не знайдено')
            return {'id':i,'title':self.leads[i][1]['TITLE']}

    def create(self,fields,key):
        with self.lock:
            self.create_calls+=1
            i=self.create_calls
            self.leads[i]=(key,fields.copy())
            return i

    def lookup_receipt(self,lead,marker):
        with self.lock:return [i for i,(by,code,_,_) in self.notes.items() if by==lead and code==marker]

    def attach(self,lead,text,files,receipt_marker):
        with self.lock:
            if lead not in self.leads:raise BitrixFailure('Тестову картку не знайдено')
            self.attach_calls+=1
            i=self.attach_calls
            self.notes[i]=(lead,receipt_marker,text,list(files))
            return i
