from core import *
from edessb import REGIONS
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from urllib.parse import urlparse,parse_qs
from http.cookies import SimpleCookie
import argparse,traceback,math,core,ssl,threading,ipaddress,time
ROOT=Path(__file__).resolve().parent
try: BUSINESS_DIRECTORY=json.loads((ROOT/'static'/'business-contacts.json').read_text(encoding='utf-8'))
except (OSError,ValueError): BUSINESS_DIRECTORY={}

def query(c,p,user,raw=False):
 clauses=['o.merged_into IS NULL'];args=[]
 def add(s,*a):clauses.append(s);args.extend(a)
 def vals(k):return p.get(k,[])
 if not raw and not vals('archived'):add('o.archived=0')
 if not raw and not vals('status'):add("o.status!='Нецікавий'")
 for k in ['region','locality','category','work_type','stage','status','consequence','source','owner']:
  expr='coalesce(o.manual_category,o.category)' if k=='category' else 'o.'+k
  v=vals(k)
  if v:
   known=[i for i in v if i!='Невідомо'];parts=[]
   if known:parts.append(f'{expr} IN ('+','.join('?' for i in known)+')');args.extend(known)
   if 'Невідомо' in v:parts.append(f"({expr} IS NULL OR {expr}='' OR {expr}='Невідомо')")
   clauses.append('('+' OR '.join(parts)+')')
  v=vals('exclude_'+k)
  if v:add(f'({expr} IS NULL OR {expr} NOT IN ('+','.join('?' for i in v)+'))',*v)
 if vals('feed')==['portal']:add("EXISTS(SELECT 1 FROM documents fd JOIN fresh_documents ff ON ff.source=fd.source AND ff.number=fd.official_id WHERE fd.object_id=o.id)")
 if vals('priority'):add('o.priority=1')
 months=vals('added_month')
 if months:
  if len(months)>120 or any(not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',m) for m in months):raise ValueError('Невірний місяць додавання')
  first_month=f'''CASE WHEN o.project_key IS NOT NULL AND o.id={PROJECT_ANCHOR}
      THEN (SELECT min(peer.added_month) FROM objects peer WHERE peer.project_key=o.project_key
       AND peer.merged_into IS NULL AND (peer.id=o.id OR (peer.revision=0 AND NOT peer.project_pinned)))
      ELSE o.added_month END'''
  add(f'({first_month}) IN ('+','.join('?' for _ in months)+')',*months)
 if vals('q'):
  q='%'+norm(vals('q')[0])+'%';add("(norm(coalesce(o.title,'')||' '||coalesce(o.address,'')||' '||coalesce(o.locality,'')) LIKE ? OR EXISTS(SELECT 1 FROM documents d WHERE d.object_id=o.id AND norm(d.number) LIKE ?) OR EXISTS(SELECT 1 FROM documents d JOIN participants p ON p.document_id=d.id LEFT JOIN companies co ON co.id=p.company_id WHERE d.object_id=o.id AND norm(p.name||' '||coalesce(co.code,'')) LIKE ?))",q,q,q)
 for k in ['start_date','changed','next_action']:
  for suff,op in [('from','>='),('to','<=')]:
   if vals(k+'_'+suff):add(f'substr(o.{k},1,10){op}?',vals(k+'_'+suff)[0])
 for k in ['issued','type','state']:
  if k=='issued':
   ds=[];da=[]
   for suff,op in [('from','>='),('to','<=')]:
    if vals(k+'_'+suff):ds.append('d.issued'+op+'?');da.append(vals(k+'_'+suff)[0])
   if ds:add('EXISTS(SELECT 1 FROM documents d WHERE d.object_id=o.id AND '+' AND '.join(ds)+')',*da)
  elif vals(k):add(f'EXISTS(SELECT 1 FROM documents d WHERE d.object_id=o.id AND d.{k} IN ('+','.join('?' for i in vals(k))+'))',*vals(k))
 if vals('no_coords'):add('(coalesce(o.manual_lat,o.lat) IS NULL OR coalesce(o.manual_lon,o.lon) IS NULL)')
 if vals('no_contact'):add('NOT EXISTS(SELECT 1 FROM documents d JOIN participants p ON p.document_id=d.id JOIN contacts t ON t.company_id=p.company_id WHERE d.object_id=o.id)')
 if vals('unknown_date'):add('NOT EXISTS(SELECT 1 FROM documents d WHERE d.object_id=o.id AND d.issued IS NOT NULL)')
 if vals('queue'):
  q=vals('queue')[0]
  if q in ('mine','today','late'):add("o.status!='Передано в Bitrix'")
  if q=='priority':add('o.priority=1')
  if q=='new':add("o.status='Новий'")
  if q=='mine':add("((o.owner=? AND o.status IN ('В роботі','Чекаємо')) OR EXISTS(SELECT 1 FROM actions a WHERE a.object_id=o.id AND a.assignee=? AND a.closed IS NULL))",user['id'],user['id'])
  if q=='today':add('o.next_action=?',today())
  if q=='late':add('o.next_action<?',today())
  if q=='changes':add('o.owner=? AND o.changed>=?',user['id'],(dt.date.fromisoformat(today())-dt.timedelta(days=7)).isoformat())
 if vals('bbox'):
  a=list(map(float,vals('bbox')[0].split(',')))
  if len(a)!=4:raise ValueError('Невірні межі карти')
  add('coalesce(o.manual_lat,o.lat) BETWEEN ? AND ? AND coalesce(o.manual_lon,o.lon) BETWEEN ? AND ?',a[0],a[2],a[1],a[3])
 base=' FROM objects o LEFT JOIN users u ON u.id=o.owner WHERE '+(' AND '.join(clauses) or '1=1')
 order={'added':'o.created DESC NULLS LAST','priority':'o.priority DESC,o.created DESC NULLS LAST','issued':'issued DESC NULLS LAST','changed':'o.changed DESC NULLS LAST','next':'o.next_action ASC NULLS LAST','name':'o.title COLLATE NOCASE'}.get((vals('sort') or ['issued'])[0],'issued DESC NULLS LAST')
 select="""SELECT o.*,u.name AS owner_name,
   CASE WHEN o.project_key IS NULL THEN (SELECT max(issued) FROM documents WHERE object_id=o.id)
        ELSE (SELECT max(d.issued) FROM documents d WHERE d.object_id=o.id OR
          (o.id="""+PROJECT_ANCHOR+""" AND d.object_id IN (SELECT peer.id FROM objects peer WHERE peer.project_key=o.project_key
          AND peer.merged_into IS NULL AND peer.revision=0 AND NOT peer.project_pinned))) END AS issued,
   coalesce(o.manual_lat,o.lat) AS map_lat,coalesce(o.manual_lon,o.lon) AS map_lon"""
 return base,args,select,order+',o.id'

def project_query(c,p,user):
 # Match official filters against any permit first. Apply manager/workflow
 # filters to the displayed card, not to its untouched document-only twins.
 workflow={'archived','status','exclude_status','owner','exclude_owner','queue','priority','stage','exclude_stage',
           'start_date_from','start_date_to','next_action_from','next_action_to','no_coords','bbox','sort','added_month'}
 inner={k:v for k,v in p.items() if k not in workflow and k not in ('viewport','cell','after','page','map_view')}
 outer={k:v for k,v in p.items() if k in workflow}
 base,args,sel,order=query(c,outer,user)
 if inner:
  sql,params,_,_=query(c,inner,user,raw=True)
  base+=f' AND o.id IN (SELECT DISTINCT {PROJECT_ID} {sql})';args+=params
 else:
  base+=f' AND (o.project_key IS NULL OR o.revision>0 OR o.project_pinned OR o.id={PROJECT_ANCHOR})'
 return base,args,sel,order

MAP_COLS,MAP_ROWS=24,16
LAT="coalesce(o.manual_lat,o.lat)"
LON="coalesce(o.manual_lon,o.lon)"
def map_contractor_flags(c,items):
 # Only the visible cluster page; summary flags never expose phone values.
 if not items:return
 def key(value):
  value=norm(value)
  return ('contractor' if value in CONTRACTOR_ROLES else 'customer' if value in ('замовник','забудовник') else None)
 for x in items:
  members=project_members(c,x['id'])
  parties=object_parties(c,members)
  codes={r['id'] for r in parties if r.get('id')}
  known=contact_rows(c,codes,phone_only=True)
  public=business_directory_rows(parties,[])
  known.update(r['company_id'] for r in public if r['kind']=='phone')
  for category in ('contractor','customer'):
   roles=[r for r in parties if key(r['role'])==category]
   x[category+'_code']=any(re.fullmatch('[0-9]{8}',r.get('code') or '') for r in roles)
   x[category+'_phone']=any(r['id'] in known for r in roles)
  x['document_cards']=len(members)

CONTRACTOR_ROLES={'підрядник','генпідрядник','генпідрядник за документом','генеральний підрядник','підрядна організація','генпідрядна організація','субпідрядник'}
ORGANIZATION_ROLES={'Замовник','Забудовник','Підрядник','Генпідрядник','Генпідрядник за документом','Субпідрядник','Проєктна організація','Технічна інвентаризація'}

def object_parties(c,members):
 slots=','.join('?' for _ in members)
 groups={}
 canonical_roles={'генпідрядник за документом':'генпідрядник','генеральний підрядник':'генпідрядник'}
 def record(row):
  role=norm(row['role'])
  k=(row.get('code') or norm(row['name']),canonical_roles.get(role,role))
  if k not in groups:groups[k]=row
  elif row.get('role_url') and not groups[k].get('role_url'):groups[k].update(role_url=row['role_url'],document_number=row['document_number'],role=row['role'])
 for r in c.execute(f"""SELECT DISTINCT p.name,p.role,co.code,co.id
   FROM documents d JOIN versions v ON v.document_id=d.id AND v.hash=d.current_hash
   JOIN participants p ON p.document_id=d.id AND p.version_id=v.id LEFT JOIN companies co ON co.id=p.company_id
   WHERE d.object_id IN ({slots})""",members):record(dict(r))
 for r in c.execute(f"""SELECT card.payload,d.number,d.current_hash
   FROM documents d JOIN public_permit_cards card ON card.document_id=d.id
   WHERE d.object_id IN ({slots}) ORDER BY d.issued DESC,d.id DESC""",members):
  try:x=json.loads(r['payload'])
  except (ValueError,TypeError):continue
  if not isinstance(x,dict) or ('_hash' in x and x['_hash']!=r['current_hash']):continue
  for p in x.get('companies',[]):
   if not isinstance(p,dict) or p.get('role') not in ORGANIZATION_ROLES or not re.fullmatch('[0-9]{8}',p.get('code') or ''):continue
   match=c.execute('SELECT id,name FROM companies WHERE code=?',(p['code'],)).fetchone()
   name=p.get('name') or (match['name'] if match else '')
   record({'name':name,'role':p['role'],'code':p['code'],'id':match['id'] if match else None,
           'role_url':x.get('url'),'document_number':r['number']})
 return list(groups.values())

def contact_rows(c,codes,phone_only=False):
 codes=list(codes)
 if not codes:return [] if not phone_only else set()
 cond=" AND kind='phone' AND length(trim(value))>0 AND coalesce(state,'') NOT IN ('Потребує звірки','Не знайдено')" if phone_only else ''
 result=[dict(r) for r in c.execute('SELECT * FROM contacts WHERE company_id IN ('+','.join('?' for _ in codes)+')'+cond,codes)]
 return {r['company_id'] for r in result} if phone_only else result

def business_directory_rows(parties,existing):
 # Reviewed official company pages, keyed by the exact legal identifier.
 # Do not replace a contact already maintained locally.
 out=[];seen={(r['company_id'],r['kind'],r['value']) for r in existing}
 for p in parties:
  if p.get('id') is None:continue
  item=BUSINESS_DIRECTORY.get(p.get('code'),{})
  url=item.get('source')
  if not url:continue
  for kind,value in [('phone',item.get('phone')),('email',item.get('email')),('website',url if not item.get('source_label') else None)]:
   k=(p['id'],kind,value)
   if value and k not in seen:
    out.append({'company_id':p['id'],'kind':kind,'value':value,'url':url,'checked':item['checked'],'state':item.get('source_label','Офіційний сайт компанії')})
    seen.add(k)
 return out

def municipal_contact_candidates(c,o,members):
 # Local official municipal/OVD documents only. Keep the source separate;
 # no auto-merge or ownership/CRM changes for a supplemental candidate.
 slots=','.join('?' for _ in members)
 provenance="d.source IN ('chernihiv-muo','municipal-muo','ovd')"
 rows=c.execute(f"""SELECT DISTINCT d.number,d.issued,d.url,d.source,x.title,x.address,p.name,p.role,co.code
   FROM objects x JOIN documents d ON d.object_id=x.id
   JOIN versions v ON v.document_id=d.id AND v.hash=d.current_hash
   LEFT JOIN participants p ON p.document_id=d.id AND p.version_id=v.id
   LEFT JOIN companies co ON co.id=p.company_id
   WHERE {provenance}
   AND (x.id IN ({slots}) OR
      (x.region=? AND x.merged_into IS NULL AND x.archived=0 AND norm(x.title)=? AND x.address=?))
   ORDER BY d.issued DESC LIMIT 20""",(*members,o['region'],norm(o['title']),o['address'] or ''))
 out=[]
 for r in rows:
  u=urlparse(r['url'] or '')
  if u.scheme!='https' or not u.hostname or not (u.hostname.endswith('.gov.ua') or u.hostname in ('gov.ua','city-adm.lviv.ua','opendata.city-adm.lviv.ua')):continue
  if r['name'] and not r['role']:continue
  out.append(dict(r))
 return out

def contact_search_subject(c,oid):
 o=c.execute('SELECT * FROM objects WHERE id=? AND merged_into IS NULL',(oid,)).fetchone()
 if not o:raise LookupError('Об’єкт не знайдено')
 return o,project_members(c,oid)

def business_crm_search(c,u,oid,code):
 if u['role']!='admin':raise PermissionError('Перевірка контактів у Bitrix доступна адміністратору')
 if not isinstance(code,str) or not re.fullmatch(r'(?!0{8})[0-9]{8}',code):raise ValueError('Невірний ЄДРПОУ')
 o,members=contact_search_subject(c,oid)
 # POST because a separate, explicit user click transmits the code; the
 # gateway methods used below are read-only and never save contacts locally.
 if not any(p['code']==code for p in object_parties(c,members)):raise ValueError('Цієї компанії немає в документах об’єкта')
 gw,slot,origin=crm_gateway(crm_env())
 result=gw.company_by_edrpou(code)
 if result['state']=='found' and origin:
  result['url']=origin+'/crm/company/details/'+str(result['id'])+'/'
  if result.get('assigned'):result['assigned_url']=origin+'/company/personal/user/'+str(result['assigned'])+'/'
 return result

CONTACT_BATCH_LIMIT=12
CONTACT_CASE_LINKS={'ЛВ051260709234':(
    'https://dream.gov.ua/ua/application/DREAM-UA-300925-79B64212',
    'https://prozorro.gov.ua/tender/eeb0ce522b8342d5975b2855e4cce588',
)}

def contact_priority(o,companies,contacts):
 stage=o['stage'] or ''
 recent=False
 try:recent=(dt.date.fromisoformat(today())-dt.date.fromisoformat(o['stage_date'])).days in range(31)
 except (TypeError,ValueError):pass
 early=recent and stage=='Роботи не почались — підтверджено'
 completed=recent and stage=='Завершено/введено'
 active=recent and stage in ('Будується','Підготовчі роботи','Призупинено')
 ordered=[]
 for p in companies:
  role=norm(p.get('role'))
  cid=p.get('id')
  channels=[x for x in contacts if cid is not None and x['company_id']==cid and x['kind'] in ('phone','email','website')
            and x['url'] and x['state'] not in ('Потребує звірки','Не знайдено')]
  if role.startswith('ген') and 'підряд' in role:
   weight,reason=(90,'Генпідрядник координує виконання робіт. Запитайте, хто закуповує ворота й обладнання.')
   if early:weight=72
  elif role in ('замовник','забудовник','замовник за муо'):
   weight,reason=(82,'Замовник може скерувати до відділу закупівель або відповідального за об’єкт.')
   if completed:weight=96;reason='Об’єкт завершено; замовник підкаже, хто відповідає за експлуатацію та заміну обладнання.'
  elif 'проєкт' in role or 'проект' in role:
   weight,reason=(70,'Проєктувальник може уточнити вимоги до воріт і перевантажувального обладнання.')
   if early:weight=96;reason='Роботи ще не почалися. Звірте з проєктувальником, що закладено у специфікації.'
  elif 'субпідряд' in role:
   weight,reason=(42,'Є зв’язок з об’єктом, але відповідальність за закупівлю воріт не підтверджена.')
  elif 'підряд' in role:
   weight,reason=(78,'Підрядник є в документах. Уточніть, чи закупівля обладнання в його обсязі робіт.')
  else:continue
  # An office phone is still a route to the responsible party, not proof
  # that its recipient personally handles procurement.
  score=weight+(5 if any(x['kind']=='phone' for x in channels) else 2 if any(x['kind']=='email' for x in channels) else 0)
  ordered.append((score,{'id':cid,'name':p['name'],'role':p['role'],'reason':reason,'role_url':p.get('role_url'),
                        'phone':any(x['kind']=='phone' for x in channels),'email':any(x['kind']=='email' for x in channels)}))
 out=[];seen=set()
 for _,p in sorted(ordered,key=lambda row:-row[0]):
  key=p['id'] or norm(p['name'])
  if key in seen:continue
  seen.add(key);out.append(p)
 return {'items':out[:3],'stage_verified':bool(early or active or completed)}

def contact_channel_snapshot(c,parties):
 ids={x['id'] for x in parties if x['id']}
 contacts=contact_rows(c,ids)
 return contacts+business_directory_rows(parties,contacts)

def batch_confirmed_contacts(parties,contacts):
 owners={}
 for p in parties:
  if p.get('id') and p['id'] not in owners:owners[p['id']]=p
 result=[]
 for x in contacts:
  cid=x.get('company_id')
  if cid not in owners or x.get('kind') not in ('phone','email','website'):continue
  if not x.get('url') or urlparse(x['url']).scheme!='https' or x.get('state') in ('Потребує звірки','Не знайдено'):continue
  p=owners[cid]
  result.append({'code':p['code'],'role':p['role'],'company':p['name'],
    **{k:x.get(k) for k in ('kind','value','url','state','checked')}})
 return result

def contact_batch(c,u,ids,start=False):
 from edessb_details import object_contact_lookup,company_job_summary,_after
 # Never turn arbitrary selections into a region-wide scan.
 if not isinstance(ids,list) or not 1<=len(ids)<=CONTACT_BATCH_LIMIT:raise ValueError('Виберіть від 1 до 12 об’єктів')
 if any(isinstance(v,bool) or not re.fullmatch(r'[1-9][0-9]{0,17}',str(v)) for v in ids):raise ValueError('Некоректний об’єкт у списку')
 ids=list(dict.fromkeys(map(int,ids)))
 out=[];queued=skipped=0;stamp=now()
 if start:
  with c:c.execute('DELETE FROM contact_batch_baselines WHERE stamp<?',(_after(stamp,-7*86400),))
 for oid in ids:
  try:o,members=contact_search_subject(c,oid)
  except LookupError:
   skipped+=1;continue
  if o['archived']:skipped+=1;continue
  parties=object_parties(c,members)
  cid={x['id'] for x in parties if x['id']}
  current=batch_confirmed_contacts(parties,contact_channel_snapshot(c,parties))
  key=lambda x:digest([x['code'],x['kind'],x['value']])
  row=c.execute('SELECT stamp,baseline FROM contact_batch_baselines WHERE actor=? AND oid=?',(u['id'],oid)).fetchone()
  if start and (not row or row['stamp']<_after(stamp,-1800)):
   with c:
    c.execute('INSERT OR REPLACE INTO contact_batch_baselines VALUES(?,?,?,?)',
      (u['id'],oid,stamp,json.dumps([key(x) for x in current])))
   row=c.execute('SELECT stamp,baseline FROM contact_batch_baselines WHERE actor=? AND oid=?',(u['id'],oid)).fetchone()
  if not row:skipped+=1;continue
  status=object_contact_lookup(c,members,request=start)
  status.update(company_job_summary(c,cid,request=start))
  queued+=int(bool(status['pending'] or status['companies_pending']))
  baseline=set(json.loads(row['baseline']))
  out.append({'id':oid,'title':o['title'] or 'Без назви','pending':status['pending'],
    'companies_pending':status['companies_pending'],'failed':status['failed'],
    'new_contacts':[x for x in current if key(x) not in baseline]})
 return {'objects':len(out),'queued':queued,'skipped':skipped,'items':out}

def contact_evidence_path(c,oid,url=None):
 o,members=contact_search_subject(c,oid)
 slots=','.join('?' for _ in members)
 numbers=[r[0] for r in c.execute(f'SELECT number FROM documents WHERE object_id IN ({slots})',members) if r[0]]
 options=list(dict.fromkeys(link for n in numbers for link in CONTACT_CASE_LINKS.get(n,())))
 if not url:
  return {'options':options,'results':[json.loads(r[0]) for r in c.execute(
    'SELECT payload FROM contact_evidence WHERE oid=? ORDER BY checked DESC,url LIMIT 10',(oid,))]}
 from edessb_details import inspect_evidence
 result=inspect_evidence(url,title=o['title'] or '',address=o['address'] or '',references=numbers)
 if result.get('matched'):
  with c:
   c.execute('INSERT OR REPLACE INTO contact_evidence VALUES(?,?,?,?)',(oid,result['url'],now(),json.dumps(result,ensure_ascii=False)))
   c.execute('DELETE FROM contact_evidence WHERE oid=? AND rowid NOT IN (SELECT rowid FROM contact_evidence WHERE oid=? ORDER BY checked DESC,rowid DESC LIMIT 10)',(oid,oid))
 return result

def map_results(c,p,user):
 try:s,w,n,e=map(float,(p.get('viewport') or [''])[0].split(','))
 except ValueError:raise ValueError('Невірні межі карти')
 if not all(map(math.isfinite,(s,w,n,e))) or not (-90<=s<n<=90 and -180<=w<e<=180) or n-s<1e-7 or e-w<1e-7:
  raise ValueError('Невірні межі карти')
 base,a,_,_=project_query(c,p,user)
 # Inclusive outer boundaries; max-edge points belong to the last cell.
 cte=f"""WITH visible AS (
   SELECT o.id,o.title,o.status,o.priority,o.owner,coalesce(nullif(o.manual_category,''),o.category) AS category,{LAT} AS lat,{LON} AS lon,
    min({MAP_COLS-1},max(0,cast(({LON}-?)*{MAP_COLS}/? AS integer))) AS gx,
    min({MAP_ROWS-1},max(0,cast(({LAT}-?)*{MAP_ROWS}/? AS integer))) AS gy
   {base} AND {LAT} BETWEEN ? AND ? AND {LON} BETWEEN ? AND ?
 ) """
 args=(w,e-w,s,n-s,*a,s,n,w,e)
 if p.get('cell'):
  try:x,y=map(int,p['cell'][0].split(','))
  except ValueError:raise ValueError('Невірна група карти')
  if not (0<=x<MAP_COLS and 0<=y<MAP_ROWS):raise ValueError('Невірна група карти')
  cursor=max(0,int((p.get('after') or ['0'])[0]))
  if cursor>2**63-1:raise ValueError('Невірна сторінка групи')
  rows=[dict(r) for r in c.execute(cte+'SELECT id,title,status,priority,owner,category FROM visible WHERE gx=? AND gy=? AND id>? ORDER BY id LIMIT 51',(*args,x,y,cursor))]
  items=rows[:50];map_contractor_flags(c,items)
  return {'items':items,'next':items[-1]['id'] if len(rows)>50 else None}
 groups=[dict(r) for r in c.execute(cte+'''SELECT gx,gy,count(*) AS size,avg(lat) AS lat,avg(lon) AS lon,
    CASE WHEN count(*)=1 THEN max(id) END AS id,
    CASE WHEN count(*)=1 THEN max(title) END AS title,
    CASE WHEN count(*)=1 THEN max(status) END AS status,
    CASE WHEN count(owner)=count(*) AND min(owner)=max(owner) THEN max(owner) END AS owner,
    (count(DISTINCT owner)+(count(*)>count(owner)))>1 AS mixed_owner, sum(priority) AS priority
    FROM visible GROUP BY gx,gy ORDER BY gy,gx''',args)]
 return {'groups':groups,'mapped':sum(g['size'] for g in groups)}

def obj_detail(c,oid):
 o=c.execute('SELECT o.*,u.name owner_name FROM objects o LEFT JOIN users u ON u.id=o.owner WHERE o.id=?',(oid,)).fetchone()
 if not o:raise LookupError('Об’єкт не знайдено')
 out=dict(o);out['category_effective']=o['manual_category'] or o['category']
 members=project_members(c,oid)
 slots=','.join('?' for _ in members)
 out['documents']=[dict(r) for r in c.execute(f'SELECT * FROM documents WHERE object_id IN ({slots}) ORDER BY issued DESC,id',members)]
 out['versions']=[dict(r) for r in c.execute(f'SELECT v.*,d.number FROM versions v JOIN documents d ON d.id=v.document_id WHERE d.object_id IN ({slots}) ORDER BY v.received DESC,v.id DESC',members)]
 out['related_cards']=members
 out['companies']=object_parties(c,members)
 out['contacts']=contact_channel_snapshot(c,out['companies'])
 out['contact_priority']=contact_priority(o,out['companies'],out['contacts'])
 for k,sql in {'notes':'SELECT n.*,u.name author_name FROM notes n LEFT JOIN users u ON u.id=n.author WHERE object_id=? ORDER BY n.id DESC','actions':'SELECT a.*,u.name assignee_name FROM actions a LEFT JOIN users u ON u.id=a.assignee WHERE object_id=? ORDER BY a.closed IS NOT NULL,a.due,a.id','audit':'SELECT id,at,kind,actor FROM audit WHERE object_id=? ORDER BY id DESC'}.items():
  out[k]=[dict(r) for r in c.execute(sql,(oid,))]
 out['note_versions']=[dict(r) for r in c.execute('SELECT v.* FROM note_versions v JOIN notes n ON n.id=v.note_id WHERE n.object_id=? ORDER BY v.id DESC',(oid,))]
 ids=list({x['id'] for x in out['companies'] if x['id']})
 for k in ('contact_jobs','company_checks'):
  out[k]=[dict(r) for r in c.execute('SELECT * FROM '+k+' WHERE company_id IN ('+','.join('?' for _ in ids)+') ORDER BY checked',ids)] if ids else []
 return out

def update(c,oid,u,b):
 c.execute('BEGIN IMMEDIATE');o=c.execute('SELECT * FROM objects WHERE id=?',(oid,)).fetchone()
 if not o:raise LookupError('Об’єкт не знайдено')
 if o['merged_into']:raise ValueError('Картку об’єднано; відкрийте об’єкт '+str(o['merged_into']))
 fields={};action=b.get('action');nonce=b.get('nonce') if action=='note' else None
 if nonce is not None:
  if not isinstance(nonce,str) or not re.fullmatch(r'[0-9a-f]{32}',nonce) or (b.get('source'),b.get('official_id'))!=(o['source'],o['official_id']):
   raise ValueError('Не збігається ідентифікатор картки або запису')
  prior=c.execute('SELECT source,official_id FROM team_note_receipts WHERE actor=? AND nonce=?',(u['id'],nonce)).fetchone()
  if prior:
   if tuple(prior)!=(o['source'],o['official_id']):raise ValueError('Запис уже належить іншій картці')
   c.rollback();return obj_detail(c,oid)
 if o['status']==CRM_STATUS:raise PermissionError('Подальше опрацювання цього об’єкта ведеться в Bitrix24')
 if nonce is None and o['revision']!=b.get('revision'):raise RuntimeError('Картку змінив колега. Оновіть її перед збереженням.')
 other_card=u['role']=='manager' and o['owner'] not in (None,u['id'])
 if other_card and action not in ('note','edit_note','close','reschedule'):raise PermissionError('Картка іншого менеджера')
 def task():
  row=c.execute('SELECT * FROM actions WHERE id=? AND object_id=? AND closed IS NULL',(b.get('action_id'),oid)).fetchone()
  if not row:raise ValueError('Відкриту дію не знайдено')
  if u['role']=='manager' and (row['assignee'] not in (None,u['id']) or (other_card and row['assignee']!=u['id'])):raise PermissionError('Дія іншого менеджера')
  return row
 def schedule(due,title,assignee):
  due=dt.date.fromisoformat(due).isoformat()
  assignee=int(assignee)
  if not c.execute("SELECT 1 FROM users WHERE id=? AND (role='manager' OR id=?) AND id NOT IN (SELECT user_id FROM team_disabled)",(assignee,u['id'])).fetchone():raise ValueError('Оберіть відповідального менеджера')
  c.execute('INSERT INTO actions(object_id,author,due,title,assignee) VALUES(?,?,?,?,?)',(oid,u['id'],due,title,assignee))
 if action=='priority':
  if not isinstance(b.get('priority'),bool):raise ValueError('Невірний пріоритет')
  fields={'priority':int(b['priority'])}
 elif action=='take':
  if o['archived']:raise ValueError('Спочатку поверніть картку з архіву')
  if o['owner'] is not None:raise RuntimeError('Картка вже має відповідального')
  fields={'owner':u['id']}
  if o['status']=='Новий':fields['status']='В роботі'
 elif action=='release':
  if o['owner'] is None:raise ValueError('Картка не має відповідального')
  fields={'owner':None}

 elif action=='note':
  text=str(b.get('text','')).strip()
  if not text:raise ValueError('Введіть примітку')
  c.execute('INSERT INTO notes(object_id,author,text,created) VALUES(?,?,?,?)',(oid,u['id'],text[:10000],now()))
  if nonce is not None:c.execute('INSERT INTO team_note_receipts VALUES(?,?,?,?)',(u['id'],nonce,o['source'],o['official_id']))
 elif action=='edit_note':
  n=c.execute('SELECT * FROM notes WHERE id=? AND object_id=?',(b['note_id'],oid)).fetchone();text=str(b.get('text','')).strip()[:10000]
  if not n or not text:raise ValueError('Не знайдено примітку або текст порожній')
  if u['role']=='manager' and n['author']!=u['id']:raise PermissionError('Можна редагувати лише власні примітки')
  c.execute('INSERT INTO note_versions(note_id,editor,at,old_text,new_text) VALUES(?,?,?,?,?)',(n['id'],u['id'],now(),n['text'],text));c.execute('UPDATE notes SET text=? WHERE id=?',(text,n['id']))
 elif action=='category':
  if not c.execute("SELECT 1 FROM dictionaries WHERE kind='category' AND value=?",(b.get('category'),)).fetchone() or not str(b.get('reason','')).strip():raise ValueError('Вкажіть тип і причину уточнення')
  fields={'manual_category':b['category'],'manual_category_reason':b['reason']}
 elif action=='contact_request':
  cid=int(b['company_id'])
  if not c.execute('SELECT 1 FROM participants p JOIN documents d ON d.id=p.document_id WHERE d.object_id=? AND p.company_id=?',(oid,cid)).fetchone():raise ValueError('Компанія не належить до об’єкта')
  c.execute("INSERT INTO contact_jobs(company_id,requested,requested_by,status) VALUES(?,?,?,'pending') ON CONFLICT(company_id) DO UPDATE SET requested=excluded.requested,requested_by=excluded.requested_by,status='pending'",(cid,now(),u['id']))
 elif action=='status':
  s=b.get('status');reason=str(b.get('reason','')).strip();due=b.get('next_action')
  if s not in STATES or s==CRM_STATUS:raise ValueError('Невідомий статус')
  if s=='Нецікавий' and not reason:raise ValueError('Вкажіть причину')
  if s=='Чекаємо' and not due:raise ValueError('Вкажіть дату перевірки')
  fields={'status':s,'reason':reason}
  if due:schedule(due,'Перевірити стан об’єкта',o['owner'] or u['id'])
 elif action=='schedule':
  title=str(b.get('title','Наступна дія')).strip()
  if not title or len(title)>200:raise ValueError('Вкажіть назву дії до 200 символів')
  schedule(b['due'],title,b.get('assignee') or o['owner'] or u['id'])
 elif action=='reschedule':
  row=task();due=dt.date.fromisoformat(b['due']).isoformat()
  c.execute('UPDATE actions SET due=? WHERE id=?',(due,row['id']))
 elif action=='close':
  row=task();result=str(b.get('result','')).strip()
  if not result:raise ValueError('Вкажіть результат')
  c.execute('UPDATE actions SET closed=?,result=? WHERE id=?',(now(),result[:10000],row['id']))
 elif action=='stage':
  if b.get('stage') not in STAGES or not str(b.get('note','')).strip():raise ValueError('Вкажіть стадію та підтвердження')
  fields={'stage':b['stage'],'stage_date':dt.date.fromisoformat(b['date']).isoformat(),'stage_note':b['note'],'stage_author':u['id']}
  if b.get('start_date'):fields['start_date']=dt.date.fromisoformat(b['start_date']).isoformat()
 elif action=='point':
  lat,lon=float(b['lat']),float(b['lon']);reason=str(b.get('reason','')).strip()
  if not -90<=lat<=90 or not -180<=lon<=180 or not reason:raise ValueError('Вкажіть коректну точку та причину')
  fields={'manual_lat':lat,'manual_lon':lon,'manual_reason':reason}
 elif action=='assign':
  if u['role']=='manager':raise PermissionError('Потрібні права керівника')
  owner=int(b['owner']) if b.get('owner') else None
  if owner is not None and not c.execute("SELECT 1 FROM users WHERE id=? AND role IN ('admin','manager') AND id NOT IN (SELECT user_id FROM team_disabled)",(owner,)).fetchone():raise ValueError('Оберіть активного відповідального')
  fields={'owner':owner}
 elif action=='archive':fields={'archived':int(bool(b.get('archived')))}
 elif action=='tags':fields={'tags':str(b.get('tags',''))[:1000]}
 else:raise ValueError('Невідома дія')
 if action in ('schedule','reschedule','close') or (action=='status' and b.get('next_action')):
  fields['next_action']=c.execute('SELECT min(due) FROM actions WHERE object_id=? AND closed IS NULL',(oid,)).fetchone()[0]
 if fields:c.execute('UPDATE objects SET '+','.join(k+'=?' for k in fields)+' WHERE id=?',(*fields.values(),oid))
 c.execute('UPDATE objects SET revision=revision+1 WHERE id=?',(oid,));audit(c,oid,u['id'],action,{k:o[k] for k in fields},fields if fields else {'action':action});c.commit();return obj_detail(c,oid)

PHOTO_MAX=2*1024**2
PHOTO_TOTAL=256*1024**2
PHOTO_COUNT=12

def clean_photo(raw):
 """Accept bounded grayscale/RGB JPEG, strip APP/COM and trailing data."""
 if not 4<=len(raw)<=PHOTO_MAX or raw[:2]!=b'\xff\xd8':raise ValueError('Потрібне фото JPEG до 2 МіБ')
 out=bytearray(raw[:2]);i=2;scan=False;frame=False;saw_scan=False
 while i<len(raw):
  if scan:
   begin=i
   while True:
    i=raw.find(b'\xff',i)
    if i<0:raise ValueError('JPEG обірвано')
    if i+1<len(raw) and (raw[i+1]==0 or 0xd0<=raw[i+1]<=0xd7):
     i+=2;continue
    break
   out+=raw[begin:i];scan=False
  if raw[i]!=0xff:raise ValueError('Невірна структура JPEG')
  while i<len(raw) and raw[i]==0xff:i+=1
  if i>=len(raw):break
  k=raw[i];i+=1
  if k==0xd9 and frame and saw_scan and i==len(raw):return bytes(out)+b'\xff\xd9'
  if i+2>len(raw):break
  n=int.from_bytes(raw[i:i+2],'big');end=i+n
  if n<2 or end>len(raw):break
  if k in (0xc0,0xc2):
   if frame or n<8 or raw[i+2]!=8:break
   h=int.from_bytes(raw[i+3:i+5],'big');w=int.from_bytes(raw[i+5:i+7],'big')
   if not (1<=w<=4096 and 1<=h<=4096 and w*h<=12_000_000 and raw[i+7] in (1,3) and n==8+3*raw[i+7]):break
   frame=True
  elif k==0xda:
   if not frame or n<6:break
   scan=True;saw_scan=True
  elif k not in (0xc4,0xdb,0xdd,0xfe) and not 0xe0<=k<=0xef:break
  if not (0xe0<=k<=0xef or k==0xfe):out+=bytes((0xff,k))+raw[i:end]
  i=end
 raise ValueError('JPEG пошкоджено або роздільність завелика')

def object_media_path():
 db=core.DB
 return (db.parent.parent if db.parent.name=='database' else db.parent)/'media.sqlite3'

def keep_media_cards(c):
 # Old photos live in a separate database; index ownership before hiding any
 # clean duplicate. No image bytes or notes are migrated.
 p=object_media_path()
 if not p.exists():return
 from contextlib import closing
 with closing(sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True)) as media:
  if not media.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='photos'").fetchone():return
  c.executemany('UPDATE objects SET project_pinned=1 WHERE id=? AND source=? AND official_id=? AND NOT project_pinned',
                media.execute('SELECT DISTINCT oid,source,official_id FROM photos'))
  c.commit()

def object_photos(c,u,oid):
 o=c.execute('SELECT source,official_id,owner,archived,merged_into,status FROM objects WHERE id=?',(oid,)).fetchone()
 if not o or o['merged_into']:raise LookupError('Об’єкт не знайдено')
 writable=not o['archived'] and o['status']!=CRM_STATUS and (u['role']!='manager' or o['owner'] in (None,u['id']))
 return (oid,o['source'],o['official_id']),writable

def photo_request(handler,c,u,post,oid,photo_id):
 from contextlib import closing
 import base64,binascii
 if os.environ.get('STRIDER_DEMO')=='1':raise PermissionError('Фото недоступні в деморежимі')
 key,writable=object_photos(c,u,oid)
 if getattr(handler.server,'team',False):
  row=c.execute('SELECT archived,status FROM objects WHERE id=?',(oid,)).fetchone();writable=not row['archived'] and row['status']!=CRM_STATUS
 if post and not writable:raise PermissionError('Немає права змінювати фото цієї картки')
 image=None
 if post:
  n=int(handler.headers.get('Content-Length','0'))
  if not 0<n<=((PHOTO_MAX+2)//3)*4+150:
   handler.close_connection=True;raise ValueError('Фото завелике')
  payload=handler.body();action=payload.get('action')
  if photo_id is None and action=='upload':
   try:image=clean_photo(base64.b64decode(payload['image'],validate=True))
   except (binascii.Error,UnicodeError):raise ValueError('Невірне кодування фото')
  elif photo_id is None or action!='delete':raise ValueError('Невідома дія')
 path=object_media_path()
 if not path.exists() and not post:
  if photo_id is not None:raise LookupError('Фото не знайдено')
  return handler.send(200,{'items':[],'writable':writable})
 with closing(sqlite3.connect(path,timeout=10)) as media:
  media.row_factory=sqlite3.Row
  media.execute("PRAGMA secure_delete=ON")
  media.execute('''CREATE TABLE IF NOT EXISTS photos(
    id TEXT PRIMARY KEY,oid INTEGER NOT NULL,source TEXT NOT NULL,official_id TEXT NOT NULL,
    uploader INTEGER NOT NULL,created TEXT NOT NULL,bytes INTEGER NOT NULL,image BLOB NOT NULL)''')
  media.execute('CREATE INDEX IF NOT EXISTS photos_object ON photos(oid,source,official_id)')
  where='oid=? AND source=? AND official_id=?'
  if not post and photo_id is None:
   items=[dict(r) for r in media.execute('SELECT id,created,bytes,uploader FROM photos WHERE '+where+' ORDER BY created DESC',key)]
   for row in items:row['can_delete']=writable and (u['role']!='manager' or row['uploader']==u['id']);row.pop('uploader')
   return handler.send(200,{'items':items,'writable':writable})
  if image is not None:
   media.execute('BEGIN IMMEDIATE')
   if media.execute('SELECT count(*) FROM photos WHERE '+where,key).fetchone()[0]>=PHOTO_COUNT:raise ValueError('До 12 фото на об’єкт')
   if media.execute('SELECT coalesce(sum(bytes),0) FROM photos').fetchone()[0]+len(image)>PHOTO_TOTAL:raise ValueError('Сховище фото заповнено (256 МіБ)')
   fid=secrets.token_hex(16)
   c.execute('UPDATE objects SET project_pinned=1 WHERE id=? AND NOT project_pinned',(oid,));c.commit()
   media.execute('INSERT INTO photos VALUES(?,?,?,?,?,?,?,?)',(fid,*key,u['id'],now(),len(image),image));media.commit()
   return handler.send(201,{'id':fid})
  if post:
   media.execute('BEGIN IMMEDIATE')
   sql='DELETE FROM photos WHERE id=? AND '+where
   args=(photo_id,*key)
   if u['role']=='manager':sql+=' AND uploader=?';args+= (u['id'],)
   if not media.execute(sql,args).rowcount:raise LookupError('Фото не знайдено або немає права видалити')
   media.commit();return handler.send(200,{'ok':True})
  r=media.execute('SELECT image FROM photos WHERE id=? AND '+where,(photo_id,*key)).fetchone()
  if not r:raise LookupError('Фото не знайдено')
  return handler.send(200,r['image'],'image/jpeg',{'Content-Disposition':f'inline; filename="strider-{photo_id}.jpg"'})

PILOT_REGIONS=('Львівська','Вінницька','Київська')

def team_snapshot(c):
    row=c.execute("SELECT regions FROM team_settings WHERE id=1").fetchone()
    return {'regions':json.loads(row['regions']) if row else list(PILOT_REGIONS),
            'users':[dict(x) for x in c.execute("SELECT id,name,role,EXISTS(SELECT 1 FROM team_disabled WHERE user_id=u.id) disabled FROM users u ORDER BY role,name")],
            'manager_limit':5}

def team_change(c,u,b):
    action=b.get('action')
    if action=='regions':
        v=b.get('regions')
        if not isinstance(v,list) or len(v)!=3 or any(not isinstance(a,str) or a not in REGIONS for a in v) or len(set(v))!=3:
            raise ValueError('Виберіть рівно три різні області')
        c.execute('INSERT OR REPLACE INTO team_settings(id,regions) VALUES(1,?)',(json.dumps(v,ensure_ascii=False),))
    elif action in ('create','reset','disable','enable'):
        c.execute('BEGIN IMMEDIATE')
        if action in ('create','enable'):
            n=c.execute("SELECT count(*) FROM users WHERE role='manager' AND id NOT IN (SELECT user_id FROM team_disabled)").fetchone()[0]
            if n>=5:raise ValueError('У пілоті вже є 5 активних менеджерів')
        if action=='create':
            name=str(b.get('name','')).strip()
            if not re.fullmatch(r'[\w.\-]{3,48}',name):raise ValueError('Логін: 3–48 літер, цифр, крапок, дефісів або підкреслень')
        else:
            target=c.execute("SELECT id FROM users WHERE role='manager' AND id=?",(int(b['id']),)).fetchone()
            if not target:raise LookupError('Менеджера не знайдено')
        if action in ('create','reset'):
            pw=b.get('password')
            if not isinstance(pw,str) or not 12<=len(pw)<=128:raise ValueError('Пароль має містити 12–128 символів')
            encrypted=password(pw)
            if action=='create':c.execute("INSERT INTO users(name,password,role) VALUES(?,?,'manager')",(name,encrypted))
            else:
                c.execute('UPDATE users SET password=? WHERE id=?',(encrypted,target['id']))
                c.execute('DELETE FROM sessions WHERE user_id=?',(target['id'],))
        elif action=='disable':
            c.execute('INSERT OR IGNORE INTO team_disabled(user_id) VALUES(?)',(target['id'],))
            c.execute('DELETE FROM sessions WHERE user_id=?',(target['id'],))
        elif action=='enable':
            c.execute('DELETE FROM team_disabled WHERE user_id=?',(target['id'],))
    else:raise ValueError('Невідома команда')
    c.commit()
    return team_snapshot(c)

def pilot_address_allowed(ip):
    return any(ip in ipaddress.IPv4Network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','100.64.0.0/10'))

class TeamServer(ThreadingHTTPServer):
    def __init__(self, address, cert, key):
        ip=ipaddress.IPv4Address(address[0])
        if not pilot_address_allowed(ip):
            raise ValueError('Пілот потребує приватної IPv4-адреси LAN/VPN')
        self.context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.minimum_version=ssl.TLSVersion.TLSv1_2
        self.context.load_cert_chain(cert,key)
        self.team=True
        self.host=f'{ip}:{address[1]}'
        self.failures={}
        self.failure_lock=threading.Lock()
        super().__init__(address,Handler)
        self.host=f'{ip}:{self.server_address[1]}'
    def get_request(self):
        sock,peer=super().get_request()
        sock.settimeout(15)
        return sock,peer
    def process_request_thread(self,sock,peer):
        try:sock=self.context.wrap_socket(sock,server_side=True)
        except (OSError,ssl.SSLError):
            self.shutdown_request(sock);return
        super().process_request_thread(sock,peer)
    def allow_login(self,ip):
        now=time.monotonic()
        with self.failure_lock:
            self.failures={k:(since,n) for k,(since,n) in self.failures.items() if now-since<300}
            since,n=self.failures.get(ip,(now,0))
            if n>=25:return False
            if len(self.failures)>=2048 and ip not in self.failures:return False
            self.failures[ip]=(since,n+1)
            return True

CRM_STATUS='Передано в Bitrix'
CRM_SOURCE='STRIDER'
CRM_TEMPLATE='strider:'

def crm_env():
 from cloud_backup import read_json
 root=os.environ.get('STRIDER_ROOT')
 if root:
  options=read_json(Path(root)/'config'/'crm.json',{})
 else:options={}
 if os.environ.get('STRIDER_CRM_TEST')=='1':options={'mode':'test'}
 mode=options.get('mode','off')
 return options if mode in ('test','live') else {'mode':'off'}

CRM_TEST_GATEWAY=None
CRM_TEST_LOCK=threading.Lock()
def crm_gateway(options):
 global CRM_TEST_GATEWAY
 from credentials import BitrixTransport, FakeBitrixTransport, load_bitrix
 if options['mode']=='test':
  with CRM_TEST_LOCK:
   if CRM_TEST_GATEWAY is None:CRM_TEST_GATEWAY=FakeBitrixTransport()
   return CRM_TEST_GATEWAY,'test',''
 if options['mode']!='live' or not os.environ.get('STRIDER_ROOT'):raise PermissionError('Інтеграцію не підключено')
 secret=load_bitrix(os.environ['STRIDER_ROOT'])
 if not secret:raise PermissionError('Збережіть доступ у лаунчері адміністратора')
 gateway=BitrixTransport(secret,options['key_field'])
 host=urlparse(secret).hostname
 return gateway,'live:'+host,'https://'+host

def crm_ident(c,oid):
 row=c.execute('SELECT source,official_id FROM objects WHERE id=?',(oid,)).fetchone()
 return CRM_TEMPLATE+hashlib.sha256(json.dumps(list(row),ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def crm_receipt(c,oid,slot,base):
 if slot is None:return None
 r=c.execute('SELECT state,lead_id,remote_note,photo_count FROM crm_handoffs WHERE oid=? AND slot=?',(oid,slot)).fetchone()
 if not r:return None
 lead=r['lead_id']
 return {'state':r['state'],'lead_id':lead,'url':f'{base}/crm/lead/details/{lead}/' if lead and base else None,
         'photos':('done' if r['remote_note'] else 'pending') if r['photo_count'] else 'none',
         'message':{'creating':'Передача триває; повторне створення заблоковано',
                    'uncertain':'Результат створення невідомий. Спочатку звірте картку, не створюйте повторно.',
                    'linked':'Картку прив’язано; зведення або фото ще не підтверджені',
                    'attached':'Передачу підтверджено',
                    'attaching':'Матеріали передаються; повтор заблоковано',
                    'attachment_uncertain':'Результат завантаження невідомий. Повтор спершу перевірить запис у CRM.'}.get(r['state'],'')}

def crm_photo_bytes(oid,o,ids):
 from contextlib import closing
 if not isinstance(ids,list) or len(ids)>3 or len(set(str(x) for x in ids))!=len(ids):raise ValueError('Виберіть до трьох фото')
 if not ids:return []
 path=object_media_path()
 if not path.is_file():raise ValueError('Вибрані фото відсутні')
 with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=5)) as media:
  out=[]
  for pid in ids:
   if not isinstance(pid,str) or not re.fullmatch(r'[a-f0-9]{32}',pid):raise ValueError('Невірний ідентифікатор фото')
   row=media.execute('SELECT image FROM photos WHERE id=? AND oid=? AND source=? AND official_id=?',(pid,oid,o['source'],o['official_id'])).fetchone()
   if not row:raise ValueError('Фото видалено або воно належить іншому об’єкту')
   out.append(('strider-'+pid+'.jpg',row[0]))
  if sum(len(x[1]) for x in out)>5*1024**2:raise ValueError('Виберіть фото загалом до 5 МіБ')
  return out

def crm_state(c,oid,slot,state,**fields):
 fields={'state':state,'updated':now(),**fields}
 c.execute('UPDATE crm_handoffs SET '+','.join(k+'=?' for k in fields)+' WHERE oid=? AND slot=?',(*fields.values(),oid,slot))
 c.commit()

def crm_attach(c,u,o,oid,slot,base,gateway):
 from credentials import BitrixFailure
 c.execute('BEGIN IMMEDIATE')
 r=c.execute('SELECT * FROM crm_handoffs WHERE oid=? AND slot=?',(oid,slot)).fetchone()
 if not r or not r['lead_id']:raise ValueError('Немає підтвердженої CRM-картки')
 if r['state']=='attached':c.rollback();return crm_receipt(c,oid,slot,base)
 if r['state']=='attaching':raise RuntimeError('Завантаження вже триває; повтор не запускається')
 prior=r['state'];ids=json.loads(r['photo_ids'])
 files=crm_photo_bytes(oid,o,ids)
 marker=r['marker'];lead=r['lead_id']
 crm_state(c,oid,slot,'attaching')
 try:
  existing=gateway.lookup_receipt(lead,marker)
  if len(existing)>1:raise RuntimeError('У CRM знайдено кілька квитанцій. Потрібна ручна звірка.')
  if not existing and prior=='attachment_uncertain':
   # An empty search immediately after a failed request is not proof of non-delivery.
   crm_state(c,oid,slot,'attachment_uncertain')
   return crm_receipt(c,oid,slot,base)
  saved=existing[0] if existing else gateway.attach(lead,r['summary'],files,marker)
  crm_state(c,oid,slot,'attached',remote_note=saved)
 except BitrixFailure as e:
  crm_state(c,oid,slot,'attachment_uncertain' if e.uncertain or prior=='attachment_uncertain' else 'linked')
 except Exception:
  crm_state(c,oid,slot,'attachment_uncertain')
  raise
 return crm_receipt(c,oid,slot,base)

def crm_action(c,u,oid,options,b=None):
 from credentials import BitrixFailure
 o=c.execute('SELECT * FROM objects WHERE id=?',(oid,)).fetchone()
 if not o or o['merged_into'] or o['archived']:raise LookupError('Діючий об’єкт не знайдено')
 if u['role']=='manager' and o['owner']!=u['id']:raise PermissionError('Спершу візьміть цей об’єкт в роботу')
 mode=options['mode']
 if mode=='off':return {'mode':'off','receipt':None}
 gateway,slot,base=crm_gateway(options)
 if b is None:return {'mode':mode,'receipt':crm_receipt(c,oid,slot,base)}
 action=b.get('action');key=crm_ident(c,oid)
 if action=='reset_test':
  if mode!='test' or u['role']!='admin' or b.get('confirm') is not True:raise PermissionError('Скидання лише для адміністратора в тестовому контурі')
  c.execute("DELETE FROM crm_handoffs WHERE oid=? AND slot='test' AND state NOT IN ('creating','attaching')",(oid,))
  c.execute("DELETE FROM crm_previews WHERE oid=? AND slot='test'",(oid,))
  c.commit();return {'receipt':crm_receipt(c,oid,slot,base)}
 if action=='preview':
  from datetime import timedelta
  if b.get('approved') is not True:raise ValueError('Підтвердьте, що перевірили об’єкт і контакт')
  contact=b.get('contact')
  if not isinstance(contact,dict):raise ValueError('Потрібен контакт')
  nm=str(contact.get('name','')).strip()[:160];p=str(contact.get('phone','')).strip()
  e=str(contact.get('email','')).strip().lower()[:240];company=str(contact.get('company','')).strip()[:180]
  digits=re.sub(r'[ ()\-]','',p)
  if re.fullmatch(r'0\d{9}',digits):digits='+38'+digits
  if not nm or not re.fullmatch(r'\+[1-9]\d{7,14}',digits):raise ValueError('Вкажіть ім’я або назву контакту й перевірений номер у міжнародному форматі')
  if e and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',e):raise ValueError('Перевірте адресу електронної пошти')
  if not (o['title'] or '').strip() or not (o['address'] or '').strip():raise ValueError('Для передачі підтвердьте назву й адресу об’єкта')
  ids=b.get('photo_ids',[]);crm_photo_bytes(oid,o,ids)
  owner=o['owner']
  assignee=options.get('owners',{}).get(str(owner)) if mode=='live' else owner or u['id']
  existing=gateway.find_key(key);matches=gateway.candidates(digits,e or None)
  candidate_ids=list(dict.fromkeys(existing+matches.get('LEAD',[])))[:12]
  candidates=[gateway.lead_summary(i)|{'exact':i in existing} for i in candidate_ids]
  title='Strider · '+str(o['title'])[:170]
  summary=str(b.get('note','')).strip()[:4000]
  body=f"Об’єкт: {str(o['title'])[:300]}\nАдреса: {str(o['address'])[:400]}\nПеревірений контакт: {nm} · {digits}"
  if summary:body+='\nПідсумок: '+summary
  fields={'TITLE':title,'NAME':nm,'PHONE':[{'VALUE':digits,'VALUE_TYPE':'WORK'}],
          'COMMENTS':body}
  fields['ADDRESS']=str(o['address'])[:250]
  if company:fields['COMPANY_TITLE']=company
  if assignee:fields['ASSIGNED_BY_ID']=int(assignee)
  if e:fields['EMAIL']=[{'VALUE':e,'VALUE_TYPE':'WORK'}]
  may_create=not existing and bool(assignee) and len(matches.get('LEAD',[]))<12
  token=secrets.token_urlsafe(28)
  preview={'fields':fields,'rev':o['revision'],'summary':body,'ids':ids,'candidates':candidate_ids,'exact':existing,'may_create':may_create}
  c.execute('DELETE FROM crm_previews WHERE expires<=? OR (actor=? AND oid=? AND slot=?)',(now(),u['id'],oid,slot))
  c.execute('INSERT INTO crm_previews VALUES(?,?,?,?,?,?)',(token,u['id'],oid,slot,(dt.datetime.now(dt.timezone.utc)+timedelta(minutes=15)).isoformat(),json.dumps(preview,ensure_ascii=False)))
  c.commit()
  return {'token':token,'fields':{'title':title,'object_title':o['title'],'address':o['address'],'name':nm,'phone':digits,'email':e,'company':company,'responsible':assignee},'candidates':candidates,'matches':matches,'photo_count':len(ids),'may_create':may_create}
 if mode=='live' and action in ('submit','retry_photos') and (not options.get('write_enabled') or b.get('confirm_live') is not True):raise PermissionError('Живий запис не увімкнено або не підтверджено')
 if action=='retry_photos':return {'receipt':crm_attach(c,u,o,oid,slot,base,gateway)}
 if action=='reconcile':
  current=c.execute('SELECT * FROM crm_handoffs WHERE oid=? AND slot=?',(oid,slot)).fetchone()
  if not current or current['state'] not in ('creating','uncertain'):return {'receipt':crm_receipt(c,oid,slot,base)}
  matches=gateway.find_key(key)
  if len(matches)!=1:return {'receipt':crm_receipt(c,oid,slot,base)}
  crm_state(c,oid,slot,'linked',lead_id=matches[0]);crm_mark(c,u,oid,slot,matches[0])
  return {'receipt':crm_receipt(c,oid,slot,base)}
 if action!='submit':raise ValueError('Невідома дія передачі')
 prev=c.execute('SELECT payload FROM crm_previews WHERE token=? AND actor=? AND oid=? AND slot=? AND expires>?',(str(b.get('token','')),u['id'],oid,slot,now())).fetchone()
 old=crm_receipt(c,oid,slot,base)
 if old:return {'receipt':old}
 if not prev:raise ValueError('Спочатку перегляньте й підтвердьте передачу')
 preview=json.loads(prev['payload'])
 decision=b.get('decision')
 if decision=='create':
  if not preview['may_create']:raise ValueError('Новий лід не дозволено: перевірте відповідального або наявну картку')
  lead=None
 elif decision=='link':
  lead=int(b.get('remote_id',0))
  if lead not in preview['candidates']:raise ValueError('Оберіть CRM-картку з результатів звірки')
  if preview['exact'] and lead not in preview['exact']:raise ValueError('Для об’єкта вже відома інша точна CRM-картка')
 else:raise ValueError('Потрібне рішення щодо передачі')
 crm_photo_bytes(oid,o,preview['ids'])
 c.execute('BEGIN IMMEDIATE')
 if c.execute('SELECT 1 FROM crm_handoffs WHERE oid=? AND slot=?',(oid,slot)).fetchone():
  c.rollback();return {'receipt':crm_receipt(c,oid,slot,base)}
 rev=c.execute('SELECT revision FROM objects WHERE id=?',(oid,)).fetchone()[0]
 if preview['rev']!=rev:raise RuntimeError('Картка змінилась. Оновіть попередній перегляд.')
 marker='STRIDER-TRANSFER-'+secrets.token_hex(16)
 c.execute('INSERT INTO crm_handoffs(oid,slot,state,lead_id,summary,photo_ids,photo_count,marker,updated) VALUES(?,?,?,?,?,?,?,?,?)',(oid,slot,'creating',None,preview['summary'],json.dumps(preview['ids']),len(preview['ids']),marker,now()))
 c.commit()
 if lead is None:
  try:
   exact=gateway.find_key(key)
   if len(exact)>1:raise RuntimeError('Потрібна ручна звірка кількох збігів ключа')
   lead=exact[0] if exact else gateway.create(preview['fields'],key)
  except BitrixFailure as err:
   if err.uncertain:
    crm_state(c,oid,slot,'uncertain')
    return {'receipt':crm_receipt(c,oid,slot,base)}
   c.execute('DELETE FROM crm_handoffs WHERE oid=? AND slot=? AND state=?',(oid,slot,'creating'));c.commit()
   raise
  except Exception:
   crm_state(c,oid,slot,'uncertain');raise
 crm_state(c,oid,slot,'linked',lead_id=lead)
 crm_mark(c,u,oid,slot,lead)
 return {'receipt':crm_attach(c,u,o,oid,slot,base,gateway)}

def crm_mark(c,u,oid,slot,lead):
 if slot=='test':return
 c.execute('UPDATE objects SET status=?,revision=revision+1 WHERE id=? AND status!=?',(CRM_STATUS,oid,CRM_STATUS))
 audit(c,oid,u['id'],'crm_handoff',{}, {'id':lead})
 c.commit()

class Handler(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def send(self,status,data,kind='application/json; charset=utf-8',headers=None):
  raw=data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=False).encode() if kind.startswith('application/json') else data.encode();self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('X-Frame-Options','DENY');self.send_header('Referrer-Policy','no-referrer');self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https://tile.openstreetmap.org; connect-src 'self'; frame-ancestors 'none'")
  for k,v in (headers or {}).items():self.send_header(k,v)
  self.end_headers();self.wfile.write(raw)
 def body(self):
  n=int(self.headers.get('Content-Length','0'))
  if n>140*1024**2:raise ValueError('Запит завеликий')
  return json.loads(self.rfile.read(n))
 def user(self,c):
  ck=SimpleCookie(self.headers.get('Cookie',''));token=ck.get('sid');return c.execute('SELECT u.id,u.name,u.role FROM sessions s JOIN users u ON u.id=s.user_id WHERE token=? AND expires>? AND u.id NOT IN (SELECT user_id FROM team_disabled)',(token.value,now())).fetchone() if token else None
 def do_GET(self):self.handle_request(False)
 def do_POST(self):self.handle_request(True)
 def handle_request(self,post):
  team=getattr(self.server,'team',False)
  if team and self.headers.get('Host')!=self.server.host:return self.send(400,{'error':'Неправильна адреса пілоту'})
  pinned_origin=('https://' if team else 'http://')+str(self.headers.get('Host',''))
  c=connect();p=urlparse(self.path);path=p.path;qs=parse_qs(p.query)
  try:
   if not post and path=='/healthz':return self.send(200,{'status':'ok','instance':os.environ.get('STRIDER_INSTANCE','standalone')})
   static={'/':('index.html','text/html; charset=utf-8'),'/ui.js':('ui.js','application/javascript; charset=utf-8'),'/leaflet.js':('leaflet.js','application/javascript; charset=utf-8'),'/leaflet.css':('leaflet.css','text/css; charset=utf-8'),'/style.css':('style.css','text/css; charset=utf-8'),'/land.json':('land.json','application/json; charset=utf-8'),'/company-logo.webp':('company-logo.webp','image/webp'),'/strider-icon.png':('strider-icon.png','image/png'),'/strider-wordmark.png':('strider-wordmark.png','image/png'),'/strider-icon.svg':('strider-icon.svg','image/svg+xml')}
   if not post and path in static:
    f,mime=static[path];return self.send(200,(ROOT/'static'/f).read_bytes(),mime)
   if post and self.headers.get('Content-Type','').split(';')[0]!='application/json':raise ValueError('Потрібен JSON')
   if post and self.headers.get('Origin') and self.headers['Origin']!=pinned_origin:raise PermissionError('Недозволене джерело запиту')
   if path=='/api/login' and post:
    if team and not self.server.allow_login(self.client_address[0]):return self.send(429,{'error':'Забагато входів. Зачекайте 5 хвилин.'})
    b=self.body();u=c.execute('SELECT * FROM users WHERE name=? AND id NOT IN (SELECT user_id FROM team_disabled)',(b.get('name'),)).fetchone()
    if not u or not check_password(str(b.get('password','')),u['password']):return self.send(401,{'error':'Неправильний логін або пароль'})
    token=secrets.token_urlsafe(32);c.execute('INSERT INTO sessions VALUES(?,?,?)',(token,u['id'],(dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=12)).isoformat()));c.commit();return self.send(200,{'ok':True},headers={'Set-Cookie':f'sid={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=43200'+('; Secure' if team else '')})
   u=self.user(c)
   if not u:return self.send(401,{'error':'Увійдіть у систему'})
   if path=='/api/logout' and post:
    token=SimpleCookie(self.headers.get('Cookie',''))['sid'].value;c.execute('DELETE FROM sessions WHERE token=?',(token,));c.commit();return self.send(200,{'ok':True},headers={'Set-Cookie':'sid=; Max-Age=0; Path=/'})
   if path=='/api/crm/settings' and not post:
    options=crm_env()
    if os.environ.get('STRIDER_DEMO')=='1':options={'mode':'off'}
    return self.send(200,{'mode':options['mode'],'write_enabled':bool(options.get('write_enabled')),'max_photos':3})
   if path=='/api/crm/preflight' and not post:
    if u['role']!='admin':raise PermissionError('Потрібні права адміністратора')
    options=crm_env();gateway,slot,base=crm_gateway(options)
    return self.send(200,{'mode':options['mode'],'check':gateway.preflight()})
   if re.fullmatch(r'/api/crm/object/[1-9][0-9]{0,17}',path):
    if os.environ.get('STRIDER_DEMO')=='1':raise PermissionError('Передача вимкнена в деморежимі')
    options=crm_env()
    if options['mode']=='off' and post:raise PermissionError('Інтеграцію вимкнено')
    from credentials import BitrixFailure
    try:
     if post and int(self.headers.get('Content-Length','0'))>65536:raise ValueError('Запит завеликий')
     return self.send(200,crm_action(c,u,int(path.rsplit('/',1)[1]),options,self.body() if post else None))
    except BitrixFailure as err:return self.send(502,{'error':str(err)})
   if path=='/api/my-actions' and not post:
    rows=c.execute("""SELECT a.id,a.object_id,a.title,a.due,o.title object_title,o.region
                     FROM actions a JOIN objects o ON o.id=a.object_id
                     WHERE a.closed IS NULL AND a.assignee=? AND o.merged_into IS NULL AND o.archived=0 AND o.status!='Передано в Bitrix'
                     ORDER BY a.due,a.id LIMIT 101""",(u['id'],)).fetchall()
    return self.send(200,{'today':today(),'items':[dict(x) for x in rows[:100]],'more':len(rows)>100})
   if path=='/api/team-scope' and not post:return self.send(200,{'regions':team_snapshot(c)['regions']})
   if path=='/api/me':return self.send(200,dict(u)|{'demo':os.environ.get('STRIDER_DEMO')=='1','offline_map':os.environ.get('STRIDER_OFFLINE_MAP')=='1','today':today(),'team':team,'workspace':c.execute('SELECT uuid FROM team_identity WHERE id=1').fetchone()[0]})
   if path in ('/api/sweep-issues','/api/sweep-issues.csv'):
    from edessb_details import sweep_issue_list,sweep_issue_action
    if os.environ.get('STRIDER_DEMO')=='1':
     if post:raise PermissionError('Ручна звірка недоступна в деморежимі')
     return self.send(200,{'items':[],'next':None})
    if path.endswith('.csv') and not post:
     buf=io.StringIO();csvout=csv.writer(buf)
     csvout.writerow(['Номер документа','Область перевірки','Дата пошуку','Тип проблеми','Проблема','Стан','Спроб','Назва','Адреса','Посилання'])
     for row in c.execute("""SELECT number,region,day,error_kind,error,state,attempts,title,address,url
                             FROM live_sweep_issues i WHERE state!='resolved'
                             AND NOT EXISTS(SELECT 1 FROM live_sweep_issues later WHERE later.region=i.region AND later.number=i.number AND later.id>i.id) ORDER BY id"""):
      csvout.writerow([("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v) for v in row])
     return self.send(200,'\ufeff'+buf.getvalue(),'text/csv; charset=utf-8',{'Content-Disposition':'attachment; filename=strider-sweep-issues.csv'})
    if path=='/api/sweep-issues' and post:return self.send(200,sweep_issue_action(c,u,self.body()))
    if path=='/api/sweep-issues':
     cursor=int(qs.get('after',['0'])[0])
     if not 0<=cursor<=2**63-1:raise ValueError('Некоректна сторінка')
     return self.send(200,sweep_issue_list(c,cursor))
   if path=='/api/live-sweep':
    from edessb_details import sweep_request,sweep_status
    if os.environ.get('STRIDER_DEMO')=='1':return self.send(200,{'demo':True})
    if post:
     b=self.body()
     return self.send(202,sweep_request(c,b.get('regions',[]),b.get('first'),b.get('last'),
                exhaustive=b.get('exhaustive',False),resume=b.get('resume') is True))
    return self.send(200,sweep_status(c))
   if path=='/api/fresh':
    from edessb_details import fresh_request,fresh_status
    if os.environ.get('STRIDER_DEMO')=='1':return self.send(200,{'demo':True})
    if post:
     b=self.body()
     return self.send(202,fresh_request(c,b.get('provider'),b.get('start',''),b.get('end',''),b.get('continue') is True))
    return self.send(200,{name:fresh_status(c,name) for name in ('portal','chernihiv')})
   if path=='/api/archive-check' and not post:
    from worker import archive_check
    from urllib.error import URLError, HTTPError
    if os.environ.get('STRIDER_DEMO')=='1':return self.send(200,{'demo':True})
    try:return self.send(200,archive_check(c))
    except HTTPError as e:raise ValueError('Портал відкритих даних відповів HTTP '+str(e.code)) from e
    except (URLError,TimeoutError) as e:raise ValueError('Не вдалося перевірити каталог відкритих даних') from e
   if path=='/api/national':
    from worker import national_status
    state=national_status(c)
    if os.environ.get('STRIDER_DEMO')=='1':return self.send(200,{'demo':True})
    if post:
     b=self.body()
     current_only=b.get('current_only',False)
     if not isinstance(current_only,bool):raise ValueError('Невідомий режим архіву')
     pin=b.get('archive_token')
     if pin is not None and (not current_only or not isinstance(pin,str) or not re.fullmatch('[0-9a-f]{64}',pin)):
      raise ValueError('Спочатку перевірте офіційний архів')
     c.execute('BEGIN IMMEDIATE')
     pending=c.execute("SELECT id FROM registry_runs WHERE kind='archive' AND regions='[]' AND state IN ('queued','running') ORDER BY id DESC LIMIT 1").fetchone()
     if not pending:
      c.execute("INSERT INTO registry_runs(regions,state,requested,updated,auto,stats) VALUES('[]','queued',?,?,?,?)",(now(),now(),2 if current_only else 0,json.dumps({'requested_archive_token':pin}) if pin else None))
     c.commit()
    job=c.execute("SELECT * FROM registry_runs WHERE kind='archive' AND regions='[]' ORDER BY id DESC LIMIT 1").fetchone()
    state['job']=dict(job)|{'stats':json.loads(job['stats'] or '{}')} if job else None
    rows=c.execute('SELECT n.run_id,n.month,n.filename,n.count,n.completed,r.kind,r.regions FROM national_reports n JOIN registry_runs r ON r.id=n.run_id ORDER BY completed DESC,run_id DESC')
    state['reports']=[dict(r) for r in rows]
    return self.send(200,state)
   if path.startswith('/api/national-report/') and not post:
    from worker import reports_dir
    raw_id=path.rsplit('/',1)[-1]
    if not re.fullmatch(r'[0-9]{1,10}',raw_id):raise ValueError('Невірний звіт')
    r=c.execute('SELECT filename FROM national_reports WHERE run_id=?',(int(raw_id),)).fetchone()
    if not r or not re.fullmatch(r'strider-ukraine-[0-9]{4}-[0-9]{2}-[0-9]+\.jsonl\.gz',r[0]):
     return self.send(404,{'error':'Звіт не знайдено'})
    file=reports_dir()/r[0]
    if not file.is_file() or file.is_symlink():return self.send(404,{'error':'Файл звіту відсутній у reports'})
    from shutil import copyfileobj
    with file.open('rb') as fp:
     self.send_response(200)
     self.send_header('Content-Type','application/gzip')
     self.send_header('Content-Length',str(os.fstat(fp.fileno()).st_size))
     self.send_header('Content-Disposition','attachment; filename="'+r[0]+'"')
     self.send_header('Cache-Control','no-store')
     self.send_header('X-Content-Type-Options','nosniff')
     self.end_headers();copyfileobj(fp,self.wfile)
    return
   if path=='/api/object-contact-batch':
    if os.environ.get('STRIDER_DEMO')=='1':raise PermissionError('Пакетний пошук доступний у робочому режимі')
    ids=self.body().get('ids') if post else qs.get('id',[])
    return self.send(202 if post else 200,contact_batch(c,u,ids,start=post))
   evidence=re.fullmatch(r'/api/object-contact-evidence/([1-9][0-9]{0,17})',path)
   if evidence:
    if os.environ.get('STRIDER_DEMO')=='1':raise PermissionError('Пошук документів доступний у робочому режимі')
    url=self.body().get('url') if post else None
    if post and (not isinstance(url,str) or not 0<len(url)<=500):raise ValueError('Вставте публічне посилання Prozorro або DREAM')
    try:return self.send(200,contact_evidence_path(c,int(evidence[1]),url))
    except OSError:return self.send(502,{'error':'Публічне джерело тимчасово не відповідає'})
   contact_path=re.fullmatch(r'/api/object-contact-search/([1-9][0-9]{0,17})(/bitrix)?',path)
   if contact_path:
    if os.environ.get('STRIDER_DEMO')=='1':raise PermissionError('Пошук контактів доступний у робочому режимі')
    oid=int(contact_path[1]);o,members=contact_search_subject(c,oid)
    if contact_path[2]:
     if not post:return self.send(405,{'error':'Запустіть перевірку з картки'})
     from credentials import BitrixFailure
     try:return self.send(200,business_crm_search(c,u,oid,self.body().get('code')))
     except BitrixFailure as e:return self.send(502,{'error':str(e)})
    if post:
     self.body()
     if o['archived']:raise ValueError('Картка в архіві. Спочатку поверніть її в роботу.')
    from edessb_details import object_contact_lookup,company_job_summary
    result=object_contact_lookup(c,members,request=post)
    parties=object_parties(c,members)
    result.update(company_job_summary(c,{x['id'] for x in parties if x['id']},request=post))
    result['municipal']=municipal_contact_candidates(c,o,members)
    result['bitrix']=u['role']=='admin' and crm_env()['mode'] in ('test','live')
    return self.send(202 if post else 200,result)
   if path=='/api/regional-contacts':
    from edessb_details import enqueue_regions,regional_status
    if os.environ.get('STRIDER_DEMO')=='1':return self.send(200,{'demo':True})
    regions=self.body().get('regions') if post else qs.get('region',[])
    return self.send(200,enqueue_regions(c,regions) if post else regional_status(c,regions))
   if path=='/api/registry':
    if os.environ.get('STRIDER_DEMO')=='1':return self.send(200,{'demo':True})
    if post:
     b=self.body();regions=b.get('regions')
     if not isinstance(regions,list) or len(regions)>len(REGIONS) or any(not isinstance(r,str) or r not in REGIONS for r in regions):raise ValueError('Виберіть області зі списку')
     scope=json.dumps(sorted(set(regions)),ensure_ascii=False)
     c.execute('BEGIN IMMEDIATE')
     r=c.execute("SELECT id FROM registry_runs WHERE kind='archive' AND regions=? AND state IN ('queued','running') ORDER BY id DESC LIMIT 1",(scope,)).fetchone()
     if not r:r={'id':c.execute("INSERT INTO registry_runs(regions,state,requested,updated) VALUES(?,'queued',?,?)",(scope,now(),now())).lastrowid}
     c.commit()
     return self.send(202,dict(r))
    ident=qs.get('id',[None])[0]
    r=c.execute("SELECT * FROM registry_runs WHERE kind='archive' AND id=?",(ident,)).fetchone() if ident else c.execute("SELECT * FROM registry_runs WHERE kind='archive' ORDER BY id DESC LIMIT 1").fetchone()
    return self.send(200,dict(r)|{'stats':json.loads(r['stats'] or '{}')} if r else {})
   if path=='/api/map' and not post:return self.send(200,map_results(c,qs,u))
   if path in ('/api/objects','/api/export') and not post:
    base,a,sel,order=project_query(c,qs,u)
    if path.endswith('export'):
     f=io.StringIO();w=csv.writer(f);w.writerow(['ID','Назва','Адреса','Регіон','Опрацювання','Стадія','Дата дозволу','Наступна дія']);
     for r in c.execute(sel+base+' ORDER BY '+order,a):w.writerow([(' '+str(r[k]) if str(r[k] or '').startswith(('=','+','-','@')) else r[k]) for k in ('id','title','address','region','status','stage','issued','next_action')])
     return self.send(200,'\ufeff'+f.getvalue(),'text/csv; charset=utf-8',{'Content-Disposition':'attachment; filename=strider.csv'})
    total,missing=c.execute('SELECT count(*),count(*) FILTER (WHERE '+LAT+' IS NULL OR '+LON+' IS NULL)'+base,a).fetchone()
    page=max(1,int(qs.get('page',['1'])[0]))
    items=[dict(r) for r in c.execute(sel+base+' ORDER BY '+order+' LIMIT 30 OFFSET ?',(*a,(page-1)*30))]
    return self.send(200,{'items':items,'total':total,'missing':missing,'page':page,'months':[r[0] for r in c.execute('SELECT DISTINCT added_month FROM objects WHERE added_month IS NOT NULL ORDER BY added_month DESC')]})
   if path=='/api/options':
    out={k:[r[0] for r in c.execute(f'SELECT DISTINCT {k} FROM objects WHERE {k} IS NOT NULL ORDER BY {k}')] for k in ('region','locality','category','work_type','consequence','source')};out['category']=sorted(set(out['category']+[r[0] for r in c.execute("SELECT value FROM dictionaries WHERE kind='category'")]));out['type']=[r[0] for r in c.execute('SELECT DISTINCT type FROM documents WHERE type IS NOT NULL ORDER BY type')];out['state']=[r[0] for r in c.execute('SELECT DISTINCT state FROM documents WHERE state IS NOT NULL ORDER BY state')];out['users']=[dict(r) for r in c.execute('SELECT id,name,role FROM users WHERE id NOT IN (SELECT user_id FROM team_disabled)')];out['region']=sorted(set(out['region'])|set(REGIONS));out['registryRegions']=REGIONS;out['added_month']=[r[0] for r in c.execute('SELECT DISTINCT added_month FROM objects WHERE added_month IS NOT NULL ORDER BY added_month DESC')];out['stage']=STAGES;out['status']=STATES;return self.send(200,out)
   if path.startswith('/api/permit-card/'):
    ident=int(path.rsplit('/',1)[1])
    d=c.execute("SELECT * FROM documents WHERE id=? AND source='edessb'",(ident,)).fetchone()
    if not d:return self.send(404,{'error':'Документ ЄДЕССБ не знайдено'})
    from edessb_details import search_url, fetch as fetch_card, store_permit_result
    h=c.execute('SELECT * FROM public_permit_cards WHERE document_id=?',(ident,)).fetchone()
    cached=json.loads(h['payload']) if h else {}
    if h and cached.get('_format')==2 and cached.get('_hash')==d['current_hash'] and (not post or (dt.datetime.now(dt.timezone.utc)-dt.datetime.fromisoformat(h['checked'])).total_seconds()<86400):
     return self.send(200,cached|{'checked':h['checked']})
    if not post:return self.send(200,{'search':search_url(d['number'])})
    ps=[dict(x) for x in c.execute('SELECT DISTINCT p.name,p.role,co.code FROM participants p JOIN companies co ON co.id=p.company_id JOIN versions v ON v.id=p.version_id WHERE p.document_id=? AND v.hash=?',(ident,d['current_hash']))]
    try:
     x=fetch_card(d['number'],ps);t=now()
     with c:store_permit_result(c,d,x,ps,t)
    except (OSError,ValueError) as e:return self.send(502,{'error':str(e) if isinstance(e,ValueError) else 'Портал ЄДЕССБ тимчасово не відповідає'})
    cached=c.execute('SELECT payload,checked FROM public_permit_cards WHERE document_id=?',(ident,)).fetchone()
    if not cached:return self.send(409,{'error':'Документ оновився. Повторіть перевірку.'})
    return self.send(200,json.loads(cached['payload'])|{'checked':cached['checked']})
   photo_path=re.fullmatch(r'/api/object-photos/([1-9][0-9]{0,17})(?:/([a-f0-9]{32}))?',path)
   if photo_path:
    return photo_request(self,c,u,post,int(photo_path[1]),photo_path[2])
   if re.fullmatch(r'/api/object-revision/[1-9][0-9]{0,18}',path) and not post:
    row=c.execute('SELECT revision,merged_into FROM objects WHERE id=?',(int(path.rsplit('/',1)[1]),)).fetchone()
    if not row:raise LookupError('Об’єкт не знайдено')
    return self.send(200,dict(row))
   if path.startswith('/api/object/'):
    oid=int(path.rsplit('/',1)[1]);return self.send(200,update(c,oid,u,self.body()) if post else obj_detail(c,oid))
   if path=='/api/filters':
    if post:
     b=self.body();c.execute('INSERT INTO filters(user_id,name,query) VALUES(?,?,?)',(u['id'],str(b['name'])[:100],str(b['query'])[:4000]));c.commit()
    return self.send(200,[dict(r) for r in c.execute('SELECT * FROM filters WHERE user_id=?',(u['id'],))])
   if path.startswith('/api/admin/'):
    if u['role']!='admin':raise PermissionError('Потрібні права адміністратора')
    if path=='/api/admin/team':return self.send(200,team_change(c,u,self.body()) if post else team_snapshot(c))
    if path=='/api/admin/sources':return self.send(200,[dict(r) for r in c.execute('SELECT * FROM sources ORDER BY name')])
    if path=='/api/admin/quarantine':return self.send(200,[dict(r) for r in c.execute('SELECT * FROM quarantine ORDER BY id DESC LIMIT 100')])
    if path=='/api/admin/contact-jobs':return self.send(200,[dict(r) for r in c.execute('SELECT j.*,co.name,co.code FROM contact_jobs j JOIN companies co ON co.id=j.company_id ORDER BY j.requested DESC')])
    if path=='/api/admin/contact-check' and post:
     b=self.body();cid=int(b['company_id']);state=b.get('state');url=str(b.get('url','')).strip();legal=str(b.get('legal_name','')).strip()
     if state not in ('Підтверджено','Потребує звірки','Не знайдено'):raise ValueError('Некоректний стан')
     if not c.execute('SELECT 1 FROM companies WHERE id=?',(cid,)).fetchone():raise LookupError('Компанія не знайдена')
     if state=='Підтверджено' and (not legal or urlparse(url).scheme!='https' or not urlparse(url).hostname):raise ValueError('Для підтвердження потрібна юридична назва та HTTPS-джерело')
     c.execute('INSERT INTO company_checks(company_id,actor,legal_name,url,checked,state) VALUES(?,?,?,?,?,?)',(cid,u['id'],legal,url,now(),state))
     for kind in ('website','phone','email','owner_phone'):
      value=str(b.get(kind,'')).strip()
      if value:
       if not urlparse(url).scheme in ('http','https'):raise ValueError('Контакт потребує джерела')
       if kind=='owner_phone' and (state!='Підтверджено' or b.get('public_owner_evidence') is not True):
        raise ValueError('Підтвердіть, що джерело прямо публікує робочий номер власника')
       if kind in ('phone','owner_phone'):
        from edessb_details import _business_phones
        phones=_business_phones(value)
        if len(phones)!=1:raise ValueError('Вкажіть один коректний український робочий номер')
        value=phones[0]
       if kind=='email' and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',value):raise ValueError('Некоректний email')
       if kind=='website':
        from edessb_details import _site
        if not _site(value):raise ValueError('Вкажіть коректну HTTPS-адресу сайту компанії')
       c.execute('INSERT INTO contacts(company_id,kind,value,url,checked,state) VALUES(?,?,?,?,?,?) ON CONFLICT(company_id,kind,value) DO UPDATE SET url=excluded.url,checked=excluded.checked,state=excluded.state',(cid,kind,value[:300],url[:1000],now(),state))
     c.execute("INSERT INTO contact_jobs(company_id,requested,status,checked) VALUES(?,?,'reviewed',?) ON CONFLICT(company_id) DO UPDATE SET status='reviewed',checked=excluded.checked",(cid,now(),now()));c.commit();return self.send(200,{'ok':True})
    if path=='/api/admin/dictionary' and post:
     b=self.body();value=str(b['value']).strip()[:100]
     if not value:raise ValueError('Порожнє значення')
     c.execute("INSERT OR IGNORE INTO dictionaries VALUES('category',?)",(value,));c.commit();return self.send(200,{'ok':True})
    if path=='/api/admin/merges':return self.send(200,[dict(r) for r in c.execute('SELECT id,source_id,target_id,actor,at,undone FROM merges ORDER BY id DESC')])
    if path in ('/api/admin/merge-preview','/api/admin/merge','/api/admin/merge-undo') and post:
     from merge_ops import preview_merge,merge,undo
     b=self.body()
     if path.endswith('merge-preview'):return self.send(200,preview_merge(c,int(b['source']),int(b['target'])))
     if path.endswith('merge-undo'):return self.send(200,undo(c,u,int(b['merge_id'])))
     return self.send(200,merge(c,u,int(b['source']),int(b['target']),b.get('choices',{}),b['preview_hash']))
    if path=='/api/admin/conflict-resolve' and post:
     b=self.body();r=c.execute('SELECT * FROM conflicts WHERE id=? AND resolved=0',(int(b['id']),)).fetchone()
     if not r or not str(b.get('reason','')).strip():raise ValueError('Конфлікт не знайдено або немає причини')
     c.execute('UPDATE conflicts SET resolved=1 WHERE id=?',(r['id'],));audit(c,r['object_id'],u['id'],'conflict_resolve',dict(r),{'reason':b['reason'],'resolution':'keep_separate_or_current'});c.commit();return self.send(200,{'ok':True})
    if path=='/api/admin/logs':return self.send(200,[dict(r) for r in c.execute('SELECT * FROM imports ORDER BY id DESC LIMIT 100')])
    if path=='/api/admin/conflicts':return self.send(200,[dict(r) for r in c.execute('SELECT * FROM conflicts WHERE resolved=0 ORDER BY id DESC LIMIT 100')])
    if path in ('/api/admin/preview','/api/admin/import') and post:
     import base64
     b=self.body();raw=base64.b64decode(b['file'],validate=True);rows=parse_file(raw,b['name']);mapping=b.get('mapping') or {}
     if mapping:rows=[{dest:r.get(src) for dest,src in mapping.items()} if isinstance(r,dict) else r for r in rows]
     if path.endswith('preview'):
      good,bad=preview(rows);token=secrets.token_urlsafe(24);fingerprint=digest({'sha':hashlib.sha256(raw).hexdigest(),'mapping':mapping,'source':b.get('source','edessb'),'period':b.get('period','')});c.execute('CREATE TABLE IF NOT EXISTS import_previews(token TEXT PRIMARY KEY,user_id INTEGER,fingerprint TEXT,expires TEXT)');c.execute('DELETE FROM import_previews WHERE expires<?',(now(),));c.execute('INSERT INTO import_previews VALUES(?,?,?,?)',(token,u['id'],fingerprint,(dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=30)).isoformat()));c.commit();return self.send(200,{'token':token,'total':len(rows),'valid':len(good),'rejected':len(bad),'keys':list(rows[0]) if rows and isinstance(rows[0],dict) else [],'sample':good[:3],'errors':[x[0] for x in bad[:5]]})
     fingerprint=digest({'sha':hashlib.sha256(raw).hexdigest(),'mapping':mapping,'source':b.get('source','edessb'),'period':b.get('period','')});p=c.execute('SELECT 1 FROM import_previews WHERE token=? AND user_id=? AND fingerprint=? AND expires>?',(b.get('token'),u['id'],fingerprint,now())).fetchone()
     if not p or b.get('checksum')!=hashlib.sha256(raw).hexdigest():raise ValueError('Спочатку підтвердьте попередній перегляд')
     from worker import lock
     source=str(b.get('source','edessb'))[:100]
     if not preview(rows)[0]:raise ValueError('Жодного валідного рядка')
     with lock(source):
      c.execute("UPDATE imports SET status='interrupted',finished=? WHERE source=? AND status='running'",(now(),source));c.commit()
      return self.send(200,ingest(c,source,rows,hashlib.sha256(raw).hexdigest(),str(b.get('period',''))[:100]))
   return self.send(404,{'error':'Сторінку не знайдено'})
  except PermissionError as e:c.rollback();self.send(403,{'error':str(e)})
  except LookupError as e:c.rollback();self.send(404,{'error':str(e)})
  except RuntimeError as e:c.rollback();self.send(409,{'error':str(e)})
  except (ValueError,KeyError,TypeError,sqlite3.IntegrityError,zipfile.BadZipFile) as e:c.rollback();self.send(400,{'error':str(e)})
  except Exception:c.rollback();self.send(500,{'error':'Внутрішня помилка сервера'})
  finally:c.close()

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8765);parser.add_argument('--demo',action='store_true');parser.add_argument('--init-user',nargs=2,metavar=('NAME','ROLE'));parser.add_argument('--team-ip');parser.add_argument('--team-port',type=int,default=8766);parser.add_argument('--team-cert');parser.add_argument('--team-key');a=parser.parse_args()
 if a.demo:os.environ['STRIDER_DEMO']='1';core.DB=Path(os.environ.get('STRIDER_DEMO_DB','data/demo.sqlite3'));os.environ['STRIDER_DB']=str(core.DB)
 c=connect();init(c);keep_media_cards(c)
 c.execute("UPDATE objects SET project_pinned=1 WHERE id IN (SELECT oid FROM crm_handoffs) AND NOT project_pinned");c.commit()
 if a.init_user:
  import getpass
  name,role=a.init_user
  if role not in ('admin','manager','leader'):raise SystemExit('role: admin/manager/leader')
  pw=getpass.getpass('Пароль (мінімум 12 символів): ')
  if len(pw)<12:raise SystemExit('Закороткий пароль')
  c.execute('INSERT INTO users(name,password,role) VALUES(?,?,?)',(name,password(pw),role));c.commit();return
 if a.demo:
  from demo import seed
  seed(c)
 c.close()
 local=ThreadingHTTPServer(('127.0.0.1',a.port),Handler)
 if any((a.team_ip,a.team_cert,a.team_key)):
  if a.demo or not all((a.team_ip,a.team_cert,a.team_key)):parser.error('Для командного режиму потрібні IP, сертифікат і ключ; деморежим лише локальний')
  team=TeamServer((a.team_ip,a.team_port),a.team_cert,a.team_key)
  threading.Thread(target=team.serve_forever,daemon=True).start()
  print(f'Strider Pilot (LAN/VPN only): https://{team.host}/',flush=True)
 print(f'Strider: http://127.0.0.1:{a.port}',flush=True);local.serve_forever()
if __name__=='__main__':
 import core
 main()

