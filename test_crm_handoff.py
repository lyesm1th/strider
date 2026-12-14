import os,re,tempfile,unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import app,core
from credentials import BitrixFailure,FakeBitrixTransport
from test_object_photos import JPEG

class HandoffTests(unittest.TestCase):
 def setUp(self):
  self.work=tempfile.TemporaryDirectory();self.addCleanup(self.work.cleanup)
  self.root=Path(self.work.name);self.c=core.connect(self.root/'real.sqlite3');self.addCleanup(self.c.close);core.init(self.c)
  self.c.execute("INSERT INTO users(id,name,password,role) VALUES(1,'admin','','admin'),(2,'manager','','manager'),(3,'colleague','','manager')")
  self.c.execute("INSERT INTO objects(id,source,official_id,title,address,owner,status) VALUES(1,'test','one','Демо склад','Умовна вул. 1',2,'В роботі'),(2,'test','two','Другий склад','Умовна вул. 2',2,'В роботі')")
  self.c.commit()
  self.u={'id':2,'role':'manager'};self.cfg={'mode':'test'}
  self.gateway=FakeBitrixTransport();self.mock=patch.object(app,'crm_gateway',return_value=(self.gateway,'test',''));self.mock.start();self.addCleanup(self.mock.stop)
  self.file='abc123'*5+'12'
  with closing(core.sqlite3.connect(self.root/'media.sqlite3')) as m:
   m.execute('CREATE TABLE photos(id,oid,source,official_id,image)')
   m.execute("INSERT INTO photos VALUES(?,1,'test','one',?)",(self.file,JPEG));m.commit()
  self.media=patch.object(app,'object_media_path',return_value=self.root/'media.sqlite3');self.media.start();self.addCleanup(self.media.stop)
 def call(self,b=None,i=1):
  return app.crm_action(self.c,self.u,i,self.cfg,b)
 def preview(self,i=1,photos=True):
  return self.call({'action':'preview','approved':True,'contact':{'name':'Демо','phone':'0500000000'},'photo_ids':[self.file] if photos else [],'note':'Порадити промислові ворота'},i)
 def test_preview_then_manual_single_lead_and_photo(self):
  p=self.preview()
  self.assertEqual(p['fields']['phone'],'+380500000000')
  self.assertEqual(self.gateway.create_calls,0)
  work={'action':'submit','token':p['token'],'decision':'create'}
  first=self.call(work)['receipt']
  second=self.call(work)['receipt']
  self.assertEqual(first,second)
  self.assertEqual((first['state'],first['photos'],self.gateway.create_calls,self.gateway.attach_calls),('attached','done',1,1))
  self.assertEqual(next(iter(self.gateway.notes.values()))[3][0][1],JPEG)
  self.assertEqual(self.c.execute('select status from objects where id=1').fetchone()[0],'В роботі')
  candidate=self.preview(2,False)
  self.assertEqual(candidate['matches']['LEAD'],[1]);self.assertFalse(candidate['candidates'][0]['exact'])
  self.assertTrue(candidate['may_create'])
  self.assertEqual(self.call({'action':'submit','token':candidate['token'],'decision':'link','remote_id':1},2)['receipt']['lead_id'],1)
  self.assertEqual(self.gateway.create_calls,1)
 def test_one_manager_cannot_send_someone_elses_card(self):
  self.u={'id':3,'role':'manager'}
  with self.assertRaises(PermissionError):self.preview()
 def test_timeout_after_creation_requires_exact_key_reconciliation(self):
  p=self.preview()
  actual=self.gateway.create
  def request(*args):
   actual(*args)
   raise BitrixFailure('Невідомий результат',uncertain=True)
  data={'action':'submit','token':p['token'],'decision':'create'}
  with patch.object(self.gateway,'create',side_effect=request):
   self.assertEqual(self.call(data)['receipt']['state'],'uncertain')
   self.assertEqual(self.call(data)['receipt']['state'],'uncertain')
  self.assertEqual(self.gateway.create_calls,1)
  self.assertEqual(self.call({'action':'reconcile'})['receipt']['state'],'linked')
  self.assertEqual(self.call({'action':'retry_photos'})['receipt']['state'],'attached')
  self.assertEqual((self.gateway.create_calls,self.gateway.attach_calls),(1,1))
 def test_photo_definite_failure_retries_without_new_lead(self):
  p=self.preview()
  with patch.object(self.gateway,'attach',side_effect=BitrixFailure('Файли відхилено')):
   self.assertEqual(self.call({'action':'submit','token':p['token'],'decision':'create'})['receipt']['state'],'linked')
  self.assertEqual(self.call({'action':'retry_photos'})['receipt']['state'],'attached')
  self.assertEqual((self.gateway.create_calls,self.gateway.attach_calls),(1,1))
 def test_live_preview_does_not_allow_write(self):
  self.cfg={'mode':'live','owners':{'2':42},'write_enabled':False}
  with patch.object(app,'crm_gateway',return_value=(self.gateway,'live:example.bitrix24.ua','https://example.bitrix24.ua')):
   p=self.preview()
   self.assertEqual(p['fields']['responsible'],42)
   with self.assertRaises(PermissionError):self.call({'action':'submit','token':p['token'],'decision':'create','confirm_live':True})
   self.assertEqual(self.gateway.create_calls,0)
   self.cfg['write_enabled']=True
   with self.assertRaises(PermissionError):self.call({'action':'submit','token':p['token'],'decision':'create'})
   r=self.call({'action':'submit','token':p['token'],'decision':'create','confirm_live':True})['receipt']
   self.assertEqual(r['state'],'attached')
   self.assertEqual(self.c.execute('select status from objects where id=1').fetchone()[0],'Передано в Bitrix')
 def test_attachment_uncertain_never_reposted(self):
  p=self.preview()
  original=self.gateway.attach
  def one(*args):
   original(*args)
   raise BitrixFailure('Фото могло бути прийнято',uncertain=True)
  with patch.object(self.gateway,'attach',side_effect=one):
   self.assertEqual(self.call({'action':'submit','token':p['token'],'decision':'create'})['receipt']['state'],'attachment_uncertain')
   self.assertEqual(self.call({'action':'retry_photos'})['receipt']['state'],'attached')
  self.assertEqual((self.gateway.create_calls,self.gateway.attach_calls),(1,1))
