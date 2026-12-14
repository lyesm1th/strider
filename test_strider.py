import unittest,tempfile
from core import *
from app import update,query
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.c=connect(Path(self.tmp.name)/'test.sqlite');init(self.c);self.c.execute("INSERT INTO users VALUES(1,'manager','x','manager')");self.c.execute("INSERT INTO users VALUES(2,'other','x','manager')");self.c.commit();self.u={'id':1,'role':'manager'};self.r=dict(document_id='d1',object_id='o1',title='Склад',address='Львів, тест',issued='2025-01-01',modified='2025-01-01',state='active',lat=49.8,lon=24.0)
 def tearDown(self):self.c.close();self.tmp.cleanup()
 def counts(self):return tuple(self.c.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ['objects','documents','versions'])
 def test_repeat(self):
  ingest(self.c,'s',[self.r]);self.assertEqual(self.counts(),(1,1,1));ingest(self.c,'s',[self.r]);self.assertEqual(self.counts(),(1,1,1))
 def test_link(self):
  ingest(self.c,'s',[self.r,self.r|{'document_id':'d2'},self.r|{'document_id':'d3','object_id':'o2'}]);self.assertEqual(self.counts(),(2,3,3))
 def test_history_and_manual(self):
  ingest(self.c,'s',[self.r]);update(self.c,1,self.u,{'revision':0,'action':'take'});update(self.c,1,self.u,{'revision':1,'action':'note','text':'Перевірити'});update(self.c,1,self.u,{'revision':2,'action':'point','lat':49.9,'lon':24.1,'reason':'Перевірено'});update(self.c,1,self.u,{'revision':3,'action':'schedule','due':'2027-01-01'});ingest(self.c,'s',[self.r|{'modified':'2025-02-01','state':'revoked'}]);ingest(self.c,'s',[self.r]);o=self.c.execute('SELECT * FROM objects').fetchone();self.assertEqual((o['owner'],o['status'],o['manual_lat'],o['next_action']),(1,'В роботі',49.9,'2027-01-01'));self.assertEqual(self.c.execute('SELECT state FROM documents').fetchone()[0],'revoked');self.assertEqual(self.counts(),(1,1,2));self.assertEqual(self.c.execute('SELECT count(*) FROM notes').fetchone()[0],1)
 def test_partial_failure(self):
  ingest(self.c,'s',[self.r]);self.assertEqual(ingest(self.c,'s',[{}])['status'],'partial');self.assertEqual(self.counts(),(1,1,1));self.assertRaises(RuntimeError,ingest,self.c,'s',[self.r|{'document_id':'d2'}],fail=True);self.assertEqual(self.counts(),(1,1,1));ingest(self.c,'s',[self.r|{'document_id':'d2'}]);self.assertEqual(self.counts(),(1,2,2));self.assertEqual(self.c.execute("SELECT count(*) FROM imports WHERE status='failed'").fetchone()[0],1)
 def test_concurrency_backup(self):
  ingest(self.c,'s',[self.r]);update(self.c,1,self.u,{'revision':0,'action':'take'});self.assertRaises(RuntimeError,update,self.c,1,self.u,{'revision':0,'action':'note','text':'old'});self.c.rollback();self.assertRaises(PermissionError,update,self.c,1,{'id':2,'role':'manager'},{'revision':1,'action':'status','status':'Опрацьований'});self.c.rollback();update(self.c,1,self.u,{'revision':1,'action':'note','text':'test'});update(self.c,1,self.u,{'revision':2,'action':'schedule','due':'2027-01-01'});dest=Path(self.tmp.name)/'backup.sqlite';backup(self.c,dest);b=connect(dest)
  for t in ('objects','documents','versions','notes','actions'):self.assertEqual([tuple(r) for r in self.c.execute('SELECT * FROM '+t)],[tuple(r) for r in b.execute('SELECT * FROM '+t)])
  self.assertEqual(b.execute('PRAGMA integrity_check').fetchone()[0],'ok');b.close()
 def test_personal_tasks_and_collaboration(self):
  ingest(self.c,'s',[self.r]);other={'id':2,'role':'manager'}
  def change(u,action,**fields):
   rev=self.c.execute('SELECT revision FROM objects WHERE id=1').fetchone()[0]
   try:return update(self.c,1,u,dict(revision=rev,action=action,**fields))
   except Exception:self.c.rollback();raise
  change(self.u,'take')
  note=change(other,'note',text='Comment')['notes'][0]
  with self.assertRaises(PermissionError):change(self.u,'edit_note',note_id=note['id'],text='No')
  change(other,'edit_note',note_id=note['id'],text='Updated comment')
  with self.assertRaises(PermissionError):change(other,'status',status='Опрацьований')
  first=change(self.u,'schedule',title='Огляд',due='2027-01-01',assignee=2)['actions'][0]
  info=change(self.u,'schedule',title='Дзвінок',due='2027-01-03')
  self.assertEqual(info['next_action'],'2027-01-01')
  self.assertEqual(info['actions'][0]['assignee_name'],'other')
  base,a,_,_=query(self.c,{'queue':['mine']},other)
  self.assertEqual(self.c.execute('SELECT count(*)'+base,a).fetchone()[0],1)
  with self.assertRaises(PermissionError):change(self.u,'close',action_id=first['id'],result='No')
  with self.assertRaises(PermissionError):change(other,'close',action_id=info['actions'][1]['id'],result='No')
  info=change(other,'close',action_id=first['id'],result='Огляд виконано')
  self.assertEqual(info['next_action'],'2027-01-03')
  self.assertEqual(info['actions'][1]['result'],'Огляд виконано')
  base,a,_,_=query(self.c,{'queue':['mine']},other)
  self.assertEqual(self.c.execute('SELECT count(*)'+base,a).fetchone()[0],0)
 def test_first_claim_then_release_or_assign(self):
  from app import map_results
  ingest(self.c,'s',[self.r])
  admin={'id':1,'role':'admin'};other={'id':2,'role':'manager'}
  first=update(self.c,1,self.u,{'revision':0,'action':'take'})
  self.assertEqual((first['owner'],first['status']),(1,'В роботі'))
  for actor,rev,exc in ((other,0,RuntimeError),(other,1,PermissionError),(admin,1,RuntimeError)):
   with self.assertRaises(exc):update(self.c,1,actor,{'revision':rev,'action':'take'})
   self.c.rollback()
  with self.assertRaises(PermissionError):update(self.c,1,other,{'revision':1,'action':'release'})
  self.c.rollback()
  assigned=update(self.c,1,admin,{'revision':1,'action':'assign','owner':2})
  self.assertEqual(assigned['owner'],2)
  def mapped(owner,status='В роботі'):
   return map_results(self.c,{'viewport':['49,23,51,25'],'owner':[owner],'status':[status]},admin)
  self.assertEqual(mapped('2')['groups'][0]['owner'],2)
  self.assertEqual(mapped('1')['mapped'],0)
  self.assertEqual(mapped('2','Новий')['mapped'],0)
  released=update(self.c,1,other,{'revision':2,'action':'release'})
  self.assertEqual((released['owner'],released['status']),(None,'В роботі'))
  self.assertEqual(mapped('Невідомо')['mapped'],1)
  self.c.execute('INSERT INTO team_disabled VALUES(?)',(2,));self.c.commit()
  with self.assertRaises(ValueError):update(self.c,1,admin,{'revision':3,'action':'assign','owner':2})
  self.c.rollback()
 def test_filters(self):
  ingest(self.c,'s',[self.r,self.r|{'document_id':'d2','object_id':'o2','title':'Інше'}]);update(self.c,1,self.u,{'revision':0,'action':'status','status':'Нецікавий','reason':'test'});base,a,sel,order=query(self.c,{},self.u);self.assertEqual(self.c.execute('SELECT count(*)'+base,a).fetchone()[0],1);base,a,sel,order=query(self.c,{'status':['Нецікавий']},self.u);self.assertEqual(self.c.execute('SELECT count(*)'+base,a).fetchone()[0],1)
 def test_merge_and_undo(self):
  from merge_ops import preview_merge,merge,undo
  ingest(self.c,'s',[self.r,self.r|{'document_id':'d2','object_id':'o2','title':'Корпус 2'}]);update(self.c,1,self.u,{'revision':0,'action':'note','text':'Збережена примітка'});p=preview_merge(self.c,1,2);m=merge(self.c,{'id':1,'role':'admin'},1,2,{k:'target' for k in p['manual_conflicts']},p['preview_hash']);self.assertEqual(self.c.execute('SELECT count(*) FROM documents WHERE object_id=2').fetchone()[0],2);self.assertEqual(self.c.execute('SELECT count(*) FROM notes WHERE object_id=2').fetchone()[0],1);undo(self.c,{'id':1,'role':'admin'},m['merge_id']);self.assertEqual(self.c.execute('SELECT count(*) FROM documents WHERE object_id=1').fetchone()[0],1);self.assertEqual(self.c.execute('SELECT count(*) FROM notes WHERE object_id=1').fetchone()[0],1)
 def test_merge_alias_and_safe_undo(self):
  from merge_ops import preview_merge,merge,undo
  ingest(self.c,'s',[self.r,self.r|{'document_id':'d2','object_id':'o2'}]);p=preview_merge(self.c,1,2);m=merge(self.c,{'id':1,'role':'admin'},1,2,{k:'target' for k in p['manual_conflicts']},p['preview_hash']);ingest(self.c,'s',[self.r|{'document_id':'d3','modified':'2025-03-01'}]);self.assertEqual(self.c.execute('SELECT object_id FROM documents WHERE official_id=\'d3\'').fetchone()[0],2);self.assertRaises(RuntimeError,undo,self.c,{'id':1,'role':'admin'},m['merge_id']);self.c.rollback()
 def test_note_edit_category_and_fact(self):
  ingest(self.c,'s',[self.r]);o=update(self.c,1,self.u,{'revision':0,'action':'note','text':'Стара'});o=update(self.c,1,self.u,{'revision':o['revision'],'action':'edit_note','note_id':o['notes'][0]['id'],'text':'Нова'});self.assertEqual(o['note_versions'][0]['old_text'],'Стара');o=update(self.c,1,self.u,{'revision':o['revision'],'action':'category','category':'Промисловість','reason':'Уточнено'});ingest(self.c,'s',[self.r|{'modified':'2025-03-01','title':'Склад нова назва','category':'Комерція'}]);o=self.c.execute('SELECT * FROM objects WHERE id=1').fetchone();self.assertEqual((o['title'],o['category'],o['manual_category']),('Склад нова назва','Комерція','Промисловість'))
 def test_worker_pointer(self):
  import worker
  from unittest.mock import patch
  self.c.execute("INSERT INTO sources(name,url,enabled) VALUES('s','https://data.gov.ua/test.json',1)");self.c.commit();cfg={'url':'https://data.gov.ua/test.json','canonical':True}
  def fake(rows):return (json.dumps(rows).encode(),{},cfg['url'])
  with patch.object(worker,'DB',Path(self.tmp.name)/'test.sqlite'),patch.object(worker,'fetch',return_value=fake([self.r])):worker.run_source(self.c,'s',cfg)
  pointer=self.c.execute('SELECT last_checksum FROM sources WHERE name=\'s\'').fetchone()[0];self.assertTrue(pointer)
  with patch.object(worker,'DB',Path(self.tmp.name)/'test.sqlite'),patch.object(worker,'fetch',return_value=fake([self.r,{}])):worker.run_source(self.c,'s',cfg)
  self.assertEqual(self.c.execute('SELECT last_checksum FROM sources WHERE name=\'s\'').fetchone()[0],pointer)
  with patch.object(worker,'DB',Path(self.tmp.name)/'test.sqlite'),patch.object(worker,'fetch',side_effect=OSError('недоступно')):worker.run_source(self.c,'s',cfg)
  self.assertEqual(self.counts(),(1,1,1));self.assertEqual(self.c.execute('SELECT status FROM imports ORDER BY id DESC LIMIT 1').fetchone()[0],'failed')
if __name__=='__main__':unittest.main(verbosity=2)
