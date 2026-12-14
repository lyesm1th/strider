"""Explicit, reversible object merges. No address-based automatic linking."""
from core import *
GROUPS={
 'workflow':['status','owner','reason'],
 'stage':['stage','stage_date','stage_note','stage_author','start_date'],
 'point':['manual_lat','manual_lon','manual_reason'],
 'category':['manual_category','manual_category_reason'],
 'tags':['tags'],
 'next_action':['next_action'],
}
OFFICIAL=('title','address','region','locality','category','work_type','consequence','lat','lon')
def get(c,oid):
 r=c.execute('SELECT * FROM objects WHERE id=?',(oid,)).fetchone()
 if not r:raise LookupError('Об’єкт не знайдено')
 return dict(r)
def rows(c,sql,args):return [dict(r) for r in c.execute(sql,args)]
def related(c,a,b):
 return {'objects':[get(c,a),get(c,b)],**{t:rows(c,f'SELECT * FROM {t} WHERE object_id IN (?,?) ORDER BY id',(a,b)) for t in ('documents','notes','actions','audit')},'facts':rows(c,'SELECT * FROM object_fact_state WHERE object_id IN (?,?) ORDER BY object_id,field',(a,b)), 'aliases':rows(c,'SELECT * FROM object_aliases WHERE object_id IN (?,?) ORDER BY source,official_id',(a,b))}
def conflicts(a,b):
 out={}
 for group,keys in GROUPS.items():
  left={k:a[k] for k in keys};right={k:b[k] for k in keys}
  if left!=right:out[group]={'source':left,'target':right}
 return out
def preview_merge(c,source,target):
 if source==target:raise ValueError('Оберіть два різні об’єкти')
 data=related(c,source,target);a,b=data['objects']
 if a['merged_into'] or b['merged_into']:raise ValueError('Один об’єкт уже об’єднано')
 if any(r['merged_into'] in (source,target) for r in rows(c,'SELECT merged_into FROM objects WHERE merged_into IN (?,?)',(source,target))):raise ValueError('Спочатку потрібно скасувати попереднє злиття дочірнього об’єкта')
 return {'source':a,'target':b,'manual_conflicts':conflicts(a,b),'documents':data['documents'],'notes':data['notes'],'actions':data['actions'],'audit_count':len(data['audit']),'preview_hash':digest(data)}
def restore_object(c,o):
 keys=[k for k in o if k!='id'];c.execute('UPDATE objects SET '+','.join(k+'=?' for k in keys)+' WHERE id=?',(*[o[k] for k in keys],o['id']))
def merge(c,u,source,target,choices,preview_hash):
 if c.execute("SELECT 1 FROM crm_handoffs WHERE slot LIKE 'live:%' AND oid IN (?,?) LIMIT 1",(source,target)).fetchone():
  raise ValueError('Об’єкт із передачею до Bitrix24 не можна об’єднувати без ручної звірки CRM')
 c.execute('BEGIN IMMEDIATE');p=preview_merge(c,source,target)
 if p['preview_hash']!=preview_hash:raise RuntimeError('Дані змінилися після попереднього перегляду')
 if set(choices)!=set(p['manual_conflicts']) or any(v not in ('source','target') for v in choices.values()):raise ValueError('Явно вирішіть кожен конфлікт ручних полів')
 data=related(c,source,target);a,b=data['objects'];fields={}
 for group,side in choices.items():fields.update({k:(a if side=='source' else b)[k] for k in GROUPS[group]})
 if fields.get('status',b['status'])=='Чекаємо' and not fields.get('next_action',b['next_action']):raise ValueError('Для статусу «Чекаємо» потрібна дата')
 if fields.get('status',b['status'])=='Нецікавий' and not fields.get('reason',b['reason']):raise ValueError('Для статусу «Нецікавий» потрібна причина')
 for k in OFFICIAL:
  fa=next((f for f in data['facts'] if f['object_id']==source and f['field']==k),None);fb=next((f for f in data['facts'] if f['object_id']==target and f['field']==k),None)
  if fa and (not fb or (fa['observed'] and fb['observed'] and fa['observed']>fb['observed'])):
   fields[k]=json.loads(fa['value']);c.execute('INSERT INTO object_fact_state VALUES(?,?,?,?,?) ON CONFLICT(object_id,field) DO UPDATE SET version_id=excluded.version_id,observed=excluded.observed,value=excluded.value',(target,k,fa['version_id'],fa['observed'],fa['value']))
  elif not b[k] and a[k] is not None:fields[k]=a[k]
  elif fa and fb and fa['value']!=fb['value'] and (not fa['observed'] or not fb['observed'] or fa['observed']==fb['observed']):
   # Both raw facts remain in their document versions. Keep target's projection.
   pass
 for table in ('documents','notes','actions','audit'):c.execute(f'UPDATE {table} SET object_id=? WHERE object_id=?',(target,source))
 earliest=c.execute('SELECT min(due) FROM actions WHERE object_id=? AND closed IS NULL',(target,)).fetchone()[0]
 if earliest:fields['next_action']=earliest
 c.execute('UPDATE object_aliases SET object_id=? WHERE object_id=?',(target,source));c.execute('INSERT INTO object_aliases(source,official_id,object_id) VALUES(?,?,?) ON CONFLICT(source,official_id) DO UPDATE SET object_id=excluded.object_id',(a['source'],a['official_id'],target))
 fields.update(revision=b['revision']+1,checked=max(a['checked'] or '',b['checked'] or ''),changed=max(a['changed'] or '',b['changed'] or ''))
 c.execute('UPDATE objects SET '+','.join(k+'=?' for k in fields)+' WHERE id=?',(*fields.values(),target));c.execute('UPDATE objects SET merged_into=?,archived=1,revision=revision+1 WHERE id=?',(target,source));audit(c,target,u['id'],'merge',{'source_id':source,'target_id':target},{'choices':choices});data['post_hash']=digest(related(c,source,target));mid=c.execute('INSERT INTO merges(source_id,target_id,actor,at,snapshot) VALUES(?,?,?,?,?)',(source,target,u['id'],now(),json.dumps(data,ensure_ascii=False))).lastrowid;c.commit();return {'merge_id':mid,'target_id':target}
def undo(c,u,mid):
 c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT * FROM merges WHERE id=? AND undone IS NULL',(mid,)).fetchone()
 if not r:raise LookupError('Активне злиття не знайдено')
 a,b=r['source_id'],r['target_id'];data=json.loads(r['snapshot'])
 if digest(related(c,a,b))!=data['post_hash']:raise RuntimeError('Після злиття є нові зміни. Автоматичне скасування небезпечне; потрібне ручне узгодження.')
 for o in data['objects']:restore_object(c,o);c.execute('UPDATE objects SET revision=revision+2 WHERE id=?',(o['id'],))
 for t in ('documents','notes','actions','audit'):
  for item in data[t]:c.execute(f'UPDATE {t} SET object_id=? WHERE id=?',(item['object_id'],item['id']))
 c.execute('DELETE FROM object_aliases WHERE object_id IN (?,?)',(a,b));c.executemany('INSERT INTO object_aliases VALUES(?,?,?)',[(x['source'],x['official_id'],x['object_id']) for x in data['aliases']]);c.execute('DELETE FROM object_fact_state WHERE object_id IN (?,?)',(a,b));c.executemany('INSERT INTO object_fact_state VALUES(?,?,?,?,?)',[(x['object_id'],x['field'],x['version_id'],x['observed'],x['value']) for x in data['facts']]);c.execute('UPDATE merges SET undone=? WHERE id=?',(now(),mid));audit(c,b,u['id'],'undo_merge',{'merge_id':mid},{'source_restored':a});c.commit();return {'restored':a,'target':b}
